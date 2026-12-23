from decimal import Decimal

from sqlalchemy import select

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit, get_setting, next_number
from ..master.contracts import product_labels, product_snapshot
from . import engine
from .models import Count, CountLine, Location, Lot, Move, Quant, Transfer, TransferLine

KINDS = {'opening': ('adjustment', 'internal'), 'internal': ('internal', 'internal'),
         'scrap': ('internal', 'scrap'), 'quality': ('internal', 'quality'), 'release': ('quality', 'internal')}


def transfer_out(ctx: Ctx, doc: Transfer) -> dict:
    rows = ctx.db.execute(select(TransferLine).where(TransferLine.transfer_id == doc.id).order_by(TransferLine.id)).scalars().all()
    labels = product_labels(ctx.db, [r.product_id for r in rows])
    lines = [mask({'id': r.id, 'product_id': r.product_id, **labels.get(r.product_id, {}), 'qty': r.qty,
                   'lot_code': r.lot_code, 'unit_cost': r.unit_cost, 'note': r.note}, ctx.user, {'unit_cost': 'field.cost'}) for r in rows]
    return {'id': doc.id, 'number': doc.number, 'kind': doc.kind, 'from_location_id': doc.from_location_id,
            'to_location_id': doc.to_location_id, 'status': doc.status, 'planned_date': doc.planned_date, 'done_at': doc.done_at,
            'note': doc.note, 'owner_id': doc.owner_id, 'department_id': doc.department_id, 'version': doc.version, 'lines': lines}


def transfer_doc(ctx: Ctx, ident: int, perm: str, lock=False) -> Transfer:
    doc = ctx.get(Transfer, ident, lock=lock, entity='stock_transfer')
    check_scope(doc, ctx.user, perm)
    return doc


def save_transfer(ctx: Ctx, body, doc: Transfer | None = None) -> dict:
    src, dst = engine.location(ctx.db, body.from_location_id), engine.location(ctx.db, body.to_location_id)
    if (src.kind, dst.kind) != KINDS[body.kind] or src.id == dst.id:
        raise DomainError('invalid_transfer_locations', 'Locations do not match this operation', field='to_location_id')
    if not src.active or not dst.active:
        raise DomainError('location_inactive', 'Source and destination must be active')
    if body.kind == 'opening':
        ctx.require('stock.approve', 'field.cost')
        if not (body.note or '').strip():
            raise DomainError('reason_required', 'Opening balances require a reason', field='note')
    if body.kind == 'scrap' and not (body.note or '').strip():
        raise DomainError('reason_required', 'Scrapping requires a reason', field='note')
    for line in body.lines:
        snapshot = product_snapshot(ctx.db, line.product_id)
        if snapshot['is_service']:
            raise DomainError('service_not_stocked', 'Services cannot be moved through stock', field='product_id')
        engine._check_qty(snapshot, line.qty)
        if snapshot['tracking'] == 'lot' and not (line.lot_code or '').strip():
            raise DomainError('lot_required', f'{snapshot["code"]} requires a lot number', field='lot_code')
        if body.kind == 'opening' and line.unit_cost is None:
            raise DomainError('cost_required', 'Opening balances require a unit cost', field='unit_cost')
        if line.unit_cost is not None:
            ctx.require('field.cost')
            if body.kind != 'opening':
                raise DomainError('cost_computed', 'The system calculates costs for this operation', field='unit_cost')
    if doc is None:
        doc = Transfer(number=next_number(ctx, 'stock.transfer', 'ST'), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(doc)
    else:
        if doc.status != 'draft':
            raise InvalidState('Only draft transfers can be edited')
        check_version(doc, body.version)
        ctx.db.execute(TransferLine.__table__.delete().where(TransferLine.transfer_id == doc.id))
    for field in ('kind', 'from_location_id', 'to_location_id', 'planned_date', 'note'):
        setattr(doc, field, getattr(body, field))
    ctx.db.flush()
    for line in body.lines:
        ctx.db.add(TransferLine(transfer_id=doc.id, **line.model_dump()))
    ctx.db.flush()
    audit(ctx, 'STOCK', 'transfer.save', doc.number, entity='stock.transfer', entity_id=doc.id)
    return transfer_out(ctx, doc)


def post_transfer(ctx: Ctx, ident: int, version: int) -> dict:
    doc = transfer_doc(ctx, ident, 'stock.write', lock=True)
    if doc.status != 'draft':
        raise InvalidState('Only draft transfers can be posted')
    if doc.kind in ('opening', 'scrap'):
        ctx.require('stock.approve')
    if doc.kind == 'opening':
        ctx.require('field.cost')
    check_version(doc, version)
    rows = ctx.db.execute(select(TransferLine).where(TransferLine.transfer_id == ident).order_by(TransferLine.id)).scalars().all()
    engine.lock_products(ctx.db, [r.product_id for r in rows])
    for row in rows:
        lot_id = None
        if row.lot_code:
            lot_id = engine.ensure_lot(ctx.db, row.product_id, row.lot_code) if doc.kind == 'opening' else engine.find_lot(ctx.db, row.product_id, row.lot_code)
        engine.post_move(ctx, product_id=row.product_id, qty=row.qty, lot_id=lot_id, from_location_id=doc.from_location_id,
                         to_location_id=doc.to_location_id, unit_cost=row.unit_cost, origin_module='STOCK', origin_type='stock.transfer',
                         origin_id=doc.id, origin_line_id=row.id, reference=doc.number, note=doc.note)
    doc.status, doc.done_at = 'done', clock.now()
    audit(ctx, 'STOCK', 'transfer.post', doc.number, entity='stock.transfer', entity_id=doc.id)
    emit(ctx, 'STOCK', 'stock.changed', {'origin_type': 'stock.transfer', 'origin_id': doc.id}, dedupe_key=f'stock.transfer:{doc.id}:post')
    return transfer_out(ctx, doc)


def reverse_transfer(ctx: Ctx, ident: int, version: int, reason: str) -> dict:
    doc = transfer_doc(ctx, ident, 'stock.approve', lock=True)
    if doc.status != 'done':
        raise InvalidState('Only posted transfers can be reversed')
    check_version(doc, version)
    moves = ctx.db.execute(select(Move).where(Move.origin_type == 'stock.transfer', Move.origin_id == ident,
                                             Move.reversal_of_id.is_(None)).order_by(Move.id.desc())).scalars().all()
    engine.lock_products(ctx.db, [m.product_id for m in moves])
    for move in moves:
        engine.reverse_move(ctx, move.id, reason=reason)
    doc.status = 'reversed'
    audit(ctx, 'STOCK', 'transfer.reverse', doc.number, entity='stock.transfer', entity_id=doc.id, detail={'reason': reason})
    emit(ctx, 'STOCK', 'stock.changed', {'origin_type': 'stock.transfer', 'origin_id': doc.id}, dedupe_key=f'stock.transfer:{doc.id}:reverse')
    return transfer_out(ctx, doc)


def count_out(ctx: Ctx, doc: Count) -> dict:
    rows = ctx.db.execute(select(CountLine).where(CountLine.count_id == doc.id).order_by(CountLine.id)).scalars().all()
    labels = product_labels(ctx.db, [r.product_id for r in rows])
    return {'id': doc.id, 'number': doc.number, 'location_id': doc.location_id, 'status': doc.status, 'note': doc.note,
            'reject_reason': doc.reject_reason, 'posted_at': doc.posted_at, 'owner_id': doc.owner_id, 'department_id': doc.department_id,
            'version': doc.version, 'lines': [{'id': r.id, 'product_id': r.product_id, **labels.get(r.product_id, {}), 'lot_id': r.lot_id,
                'lot_code': ctx.db.get(Lot, r.lot_id).code if r.lot_id else None, 'system_qty': r.system_qty, 'counted_qty': r.counted_qty,
                'difference': r.counted_qty - r.system_qty if r.counted_qty is not None else None} for r in rows]}


def count_doc(ctx: Ctx, ident: int, perm: str, lock=False) -> Count:
    doc = ctx.get(Count, ident, lock=lock, entity='stock_count')
    check_scope(doc, ctx.user, perm)
    return doc


def create_count(ctx: Ctx, body) -> dict:
    loc = engine.location(ctx.db, body.location_id)
    if loc.kind not in ('internal', 'quality') or not loc.active:
        raise DomainError('invalid_count_location', 'Counts need an active internal or quality location', field='location_id')
    stmt = select(Quant).where(Quant.location_id == loc.id)
    if body.product_ids:
        stmt = stmt.where(Quant.product_id.in_(body.product_ids))
    quants = ctx.db.execute(stmt.order_by(Quant.product_id, Quant.lot_key)).scalars().all()
    ids = sorted(set(body.product_ids or [q.product_id for q in quants]))
    if not ids:
        raise DomainError('count_empty', 'No products to count')
    engine.lock_products(ctx.db, ids)
    quants = ctx.db.execute(stmt.execution_options(populate_existing=True)).scalars().all()
    for product_id in ids:
        snap = product_snapshot(ctx.db, product_id)
        if snap['is_service']:
            raise DomainError('service_not_stocked', 'Services cannot be counted', field='product_ids')
    doc = Count(number=next_number(ctx, 'stock.count', 'IC'), location_id=loc.id, note=body.note,
                owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    for quant in quants:
        ctx.db.add(CountLine(count_id=doc.id, product_id=quant.product_id, lot_id=quant.lot_id, lot_key=quant.lot_key, system_qty=quant.qty))
    present = {q.product_id for q in quants}
    for ident in set(ids) - present:
        if product_snapshot(ctx.db, ident)['tracking'] == 'lot':
            raise DomainError('count_lot_missing', 'Receive the lot before counting it', field='product_ids')
        ctx.db.add(CountLine(count_id=doc.id, product_id=ident, lot_key=0, system_qty=0))
    ctx.db.flush()
    audit(ctx, 'STOCK', 'count.create', doc.number, entity='stock.count', entity_id=doc.id)
    return count_out(ctx, doc)


def update_count(ctx: Ctx, ident: int, body) -> dict:
    doc = count_doc(ctx, ident, 'stock.write', lock=True)
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected counts can be edited')
    check_version(doc, body.version)
    rows = {r.id: r for r in ctx.db.execute(select(CountLine).where(CountLine.count_id == doc.id)).scalars()}
    if len(body.lines) != len({r.id for r in body.lines}) or any(r.id not in rows for r in body.lines):
        raise DomainError('invalid_count_lines', 'Count lines must belong to this document and be unique', field='lines')
    for line in body.lines:
        row = rows[line.id]
        if line.counted_qty:
            engine._check_qty(product_snapshot(ctx.db, row.product_id), line.counted_qty)
        row.counted_qty = line.counted_qty
    doc.note, doc.status, doc.reject_reason = body.note, 'draft', None
    audit(ctx, 'STOCK', 'count.update', doc.number, entity='stock.count', entity_id=doc.id)
    return count_out(ctx, doc)


def validate_count(ctx: Ctx, doc: Count):
    rows = ctx.db.execute(select(CountLine).where(CountLine.count_id == doc.id).order_by(CountLine.product_id, CountLine.lot_key)).scalars().all()
    vals = engine.lock_products(ctx.db, [r.product_id for r in rows])
    amount = Decimal('0')
    for row in rows:
        if row.counted_qty is None:
            raise DomainError('count_incomplete', 'Enter a physical quantity for every count line', field='counted_qty')
        current = ctx.db.execute(select(Quant.qty).where(Quant.product_id == row.product_id, Quant.location_id == doc.location_id,
                                                        Quant.lot_key == row.lot_key)).scalar() or Decimal('0')
        if current != row.system_qty:
            raise Conflict('count_stale', 'Stock changed since this count was opened; cancel and create a new count',
                           details={'product_id': row.product_id, 'snapshot': row.system_qty, 'current': current})
        cost = vals[row.product_id].avg_cost or product_snapshot(ctx.db, row.product_id)['standard_cost'] or Decimal('0')
        amount += abs(row.counted_qty - row.system_qty) * cost
    if any(r.counted_qty != r.system_qty for r in rows) and not (doc.note or '').strip():
        raise DomainError('reason_required', 'Inventory differences require a reason', field='note')
    return rows, amount


def submit_count(ctx: Ctx, ident: int, version: int) -> dict:
    doc = count_doc(ctx, ident, 'stock.write', lock=True)
    if doc.status != 'draft':
        raise InvalidState('Only draft counts can be submitted')
    check_version(doc, version)
    _, amount = validate_count(ctx, doc)
    doc.status = 'pending'
    approvals.submit(ctx, 'stock.count', doc.id, doc.number, 'Inventory count', amount,
                     get_setting(ctx, 'company.base_currency'), doc.department_id)
    return count_out(ctx, doc)


def approve_count(ctx: Ctx, ident: int) -> None:
    doc = ctx.get(Count, ident, lock=True, entity='stock_count')
    if doc.status != 'pending':
        raise InvalidState('Inventory count is not awaiting approval')
    rows, _ = validate_count(ctx, doc)
    adjust = engine.location_by_kind(ctx.db, 'adjustment')
    for row in rows:
        diff = row.counted_qty - row.system_qty
        if diff:
            engine.post_move(ctx, product_id=row.product_id, qty=abs(diff), lot_id=row.lot_id,
                 from_location_id=adjust if diff > 0 else doc.location_id, to_location_id=doc.location_id if diff > 0 else adjust,
                 origin_module='STOCK', origin_type='stock.count', origin_id=doc.id, origin_line_id=row.id, reference=doc.number, note=doc.note)
    doc.status, doc.posted_at = 'done', clock.now()
    doc.version += 1
    audit(ctx, 'STOCK', 'count.post', doc.number, entity='stock.count', entity_id=doc.id)
    emit(ctx, 'STOCK', 'stock.changed', {'origin_type': 'stock.count', 'origin_id': doc.id}, dedupe_key=f'stock.count:{doc.id}:post')


def reject_count(ctx: Ctx, ident: int, reason: str) -> None:
    doc = ctx.get(Count, ident, lock=True, entity='stock_count')
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def attachment_owner(ctx: Ctx, ident: int, write: bool, kind: str) -> None:
    perm = 'stock.write' if write else 'stock.read'
    ctx.require(perm)
    doc = transfer_doc(ctx, ident, perm) if kind == 'transfer' else count_doc(ctx, ident, perm)
    if write and doc.status not in ('draft', 'rejected'):
        raise InvalidState('Attachments of posted or pending documents cannot be changed')
