from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from ...kernel import approvals
from ...kernel.context import check_scope, check_version
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.plugin import registry
from ...kernel.services import audit, emit, next_number
from ..master.contracts import product_labels, product_snapshot, round_qty
from .engine import evaluate, validate_standard
from .models import Disposition, Inspection, Standard

ZERO = Decimal('0')


def standard_doc(ctx, ident, perm='quality.read', lock=False):
    row = ctx.get(Standard, ident, lock=lock)
    check_scope(row, ctx.user, perm)
    return row


def standard_out(row):
    return {key: deepcopy(getattr(row, key)) for key in ('id', 'code', 'name', 'checks', 'status', 'version', 'reason')}


def create_standard(ctx, body):
    checks = [item.model_dump(mode='json') for item in body.checks]
    validate_standard(checks)
    row = Standard(code=body.code.strip(), name=body.name.strip(), checks=checks,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'standard.create', row.code, entity='quality.standard', entity_id=row.id)
    return standard_out(row)


def publish_standard(ctx, ident, body):
    row = standard_doc(ctx, ident, 'quality.approve', lock=True)
    if row.status != 'draft':
        raise InvalidState('Only draft inspection standards can be published')
    check_version(row, body.version)
    validate_standard(row.checks)
    row.status, row.reason = 'published', body.reason.strip()
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'standard.publish', row.code, entity='quality.standard', entity_id=row.id, detail={'reason': body.reason})
    return standard_out(row)


def inspection_doc(ctx, ident, perm='quality.read', lock=False):
    row = ctx.get(Inspection, ident)
    check_scope(row, ctx.user, perm)
    if lock:
        if row.source_move_id:
            from ..stock.contracts import inspection_source, lock_stock
            inspection_source(ctx, row.source_move_id, lock=True)
            lock_stock(ctx.db, [row.product_id])
        row = ctx.db.execute(select(Inspection).where(Inspection.id == ident).with_for_update()
            .execution_options(populate_existing=True)).scalar_one()
        check_scope(row, ctx.user, perm)
    return row


def remaining(ctx, row, include_drafts=False, exclude=None):
    stmt = select(func.coalesce(func.sum(Disposition.qty), 0)).where(Disposition.inspection_id == row.id,
        Disposition.status.in_(('draft', 'pending', 'approved') if include_drafts else ('approved',)))
    if exclude is not None:
        stmt = stmt.where(Disposition.id != exclude)
    return row.qty - Decimal(ctx.db.execute(stmt).scalar_one())


def inspection_out(ctx, row):
    data = {key: deepcopy(getattr(row, key)) for key in ('id', 'number', 'standard_id', 'standard', 'source_move_id',
        'source', 'product_id', 'location_id', 'lot_id', 'qty', 'checks', 'result', 'status', 'reason', 'review_reason',
        'version', 'owner_id', 'department_id')}
    data['remaining_qty'] = remaining(ctx, row)
    data['product'] = product_labels(ctx.db, [row.product_id])[row.product_id]
    return data


def inspection_preflight(ctx, body):
    standard_doc(ctx, body.standard_id)
    if body.source_move_id is not None:
        if not registry.get('STOCK'):
            raise DomainError('quality_stock_unavailable', 'Inventory integration is not installed')
        from ..stock.contracts import inspection_source
        inspection_source(ctx, body.source_move_id)


def create_inspection(ctx, body):
    standard = standard_doc(ctx, body.standard_id)
    if standard.status != 'published':
        raise InvalidState('Inspections require a published standard')
    source = None
    if body.source_move_id is not None:
        if not registry.get('STOCK'):
            raise DomainError('quality_stock_unavailable', 'Inventory integration is not installed')
        from ..stock.contracts import inspection_source, lock_stock
        source = inspection_source(ctx, body.source_move_id, lock=True)
        lock_stock(ctx.db, [source['product_id']])
        source = inspection_source(ctx, body.source_move_id)
        used = Decimal(ctx.db.execute(select(func.coalesce(func.sum(Inspection.qty), 0))
            .where(Inspection.source_move_id == body.source_move_id)).scalar_one())
        if used + body.qty > source['qty']:
            raise Conflict('quality_source_overclaimed', 'Inspection quantities exceed the quarantine movement')
        product_id = source['product_id']
    else:
        if body.product_id is None:
            raise DomainError('quality_product_required', 'Manual inspections require a product')
        product_id = body.product_id
    snapshot = product_snapshot(ctx.db, product_id)
    if round_qty(body.qty, snapshot['uom_decimals']) != body.qty:
        raise DomainError('qty_precision', 'Inspection quantity must respect the product unit precision')
    result = evaluate(standard.checks, [item.model_dump(mode='json') for item in body.samples])
    safe_source = {key: value for key, value in source.items() if key not in ('unit_cost', 'value')} if source else {}
    row = Inspection(number=next_number(ctx, 'quality.inspection', 'QI'), standard_id=standard.id,
        standard=standard_out(standard), source_move_id=body.source_move_id, source=jsonable_encoder(safe_source),
        product_id=product_id, location_id=source['to_location_id'] if source else None,
        lot_id=source['lot_id'] if source else None, qty=body.qty, checks=result['checks'], result=result['result'],
        reason=body.reason.strip(), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'inspection.create', row.number, entity='quality.inspection', entity_id=row.id)
    return inspection_out(ctx, row)


def submit_inspection(ctx, ident, body):
    row = inspection_doc(ctx, ident, 'quality.write', lock=True)
    if row.status != 'draft':
        raise InvalidState('Only draft inspections can be submitted')
    check_version(row, body.version)
    row.status = 'pending'
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'inspection.submit', row.number, entity='quality.inspection', entity_id=row.id)
    return inspection_out(ctx, row)


def approve_inspection(ctx, ident, body):
    row = inspection_doc(ctx, ident, 'quality.approve', lock=True)
    if row.status != 'pending':
        raise InvalidState('Only pending inspections can be approved')
    check_version(row, body.version)
    row.status, row.review_reason = 'approved', body.reason.strip()
    ctx.db.flush()
    if row.result == 'pass' and row.source_move_id:
        decision = Disposition(number=next_number(ctx, 'quality.disposition', 'QD'), inspection_id=row.id,
            kind='release', qty=row.qty, reason=body.reason.strip(), status='pending', owner_id=row.owner_id,
            department_id=row.department_id)
        decision.to_location_id = destination(ctx, row, decision)
        ctx.db.add(decision)
        ctx.db.flush()
        approve_disposition(ctx, decision.id)
    audit(ctx, 'QUALITY', 'inspection.approve', row.number, entity='quality.inspection', entity_id=row.id,
        detail={'reason': body.reason, 'result': row.result})
    return inspection_out(ctx, row)


def reject_inspection(ctx, ident, body):
    row = inspection_doc(ctx, ident, 'quality.approve', lock=True)
    if row.status != 'pending':
        raise InvalidState('Only pending inspections can be rejected')
    check_version(row, body.version)
    row.status, row.review_reason = 'rejected', body.reason.strip()
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'inspection.reject', row.number, entity='quality.inspection', entity_id=row.id,
        detail={'reason': body.reason})
    return inspection_out(ctx, row)


def disposition_doc(ctx, ident, perm='quality.read', lock=False):
    row = ctx.get(Disposition, ident)
    inspection_doc(ctx, row.inspection_id, perm, lock=lock)
    if lock:
        row = ctx.db.execute(select(Disposition).where(Disposition.id == ident).with_for_update()
            .execution_options(populate_existing=True)).scalar_one()
    check_scope(row, ctx.user, perm)
    return row


def disposition_out(row):
    return {key: getattr(row, key) for key in ('id', 'number', 'inspection_id', 'kind', 'qty', 'reason', 'status',
        'reject_reason', 'move_id', 'to_location_id', 'version', 'owner_id', 'department_id')}


def create_disposition(ctx, ident, body):
    if body.kind == 'concession':
        ctx.require('quality.concession')
    row = inspection_doc(ctx, ident, 'quality.write', lock=True)
    if body.kind == 'concession':
        check_scope(row, ctx.user, 'quality.concession')
    if row.status != 'approved' or not row.source_move_id:
        raise InvalidState('Only approved stock inspections can have inventory dispositions')
    if body.kind == 'release' and row.result != 'pass':
        raise DomainError('quality_failed_release', 'Failed evidence requires an explicit concession, return or scrap')
    if body.qty > remaining(ctx, row, include_drafts=True):
        raise Conflict('quality_disposition_overclaimed', 'Disposition quantity exceeds the unallocated inspection quantity')
    snapshot = product_snapshot(ctx.db, row.product_id)
    if round_qty(body.qty, snapshot['uom_decimals']) != body.qty:
        raise DomainError('qty_precision', 'Disposition quantity must respect the product unit precision')
    decision = Disposition(number=next_number(ctx, 'quality.disposition', 'QD'), inspection_id=ident,
        kind=body.kind, qty=body.qty, reason=body.reason.strip(), to_location_id=body.to_location_id,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(decision)
    ctx.db.flush()
    decision.to_location_id = destination(ctx, row, decision)
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'disposition.create', decision.number, entity='quality.disposition', entity_id=decision.id)
    return disposition_out(decision)


def destination(ctx, inspection, decision):
    from ..stock.contracts import location_snapshot, stock_location, virtual_location
    if decision.kind in ('release', 'concession'):
        target = decision.to_location_id or stock_location(ctx.db)
        loc = location_snapshot(ctx.db, target)
        if loc['kind'] != 'internal' or not loc['usable'] or not loc['active']:
            raise DomainError('quality_release_location', 'Release requires an active usable internal location')
    elif decision.kind == 'return':
        target = inspection.source['from_location_id']
        if location_snapshot(ctx.db, target)['kind'] != 'supplier':
            raise DomainError('quality_return_source', 'Supplier returns require an original supplier receipt')
    elif decision.kind == 'scrap':
        target = virtual_location(ctx.db, 'scrap')
    else:
        if not decision.to_location_id:
            raise DomainError('quality_rework_location', 'Rework requires a separate quarantine location')
        target = decision.to_location_id
        loc = location_snapshot(ctx.db, target)
        if loc['kind'] != 'quality' or loc['usable'] or not loc['active'] or target == inspection.location_id:
            raise DomainError('quality_rework_location', 'Rework must remain in a separate active quarantine location')
    return target


def submit_disposition(ctx, ident, body):
    decision = disposition_doc(ctx, ident, 'quality.write', lock=True)
    if decision.kind == 'concession':
        ctx.require('quality.concession')
        check_scope(decision, ctx.user, 'quality.concession')
    if decision.status != 'draft':
        raise InvalidState('Only draft dispositions can be submitted')
    check_version(decision, body.version)
    decision.status = 'pending'
    ctx.db.flush()
    approvals.submit(ctx, 'quality.disposition', ident, decision.number, decision.reason, ZERO, None, decision.department_id)
    return disposition_out(decision)


def approve_disposition(ctx, ident):
    ctx.require('quality.approve')
    decision = disposition_doc(ctx, ident, 'quality.approve', lock=True)
    if decision.kind == 'concession':
        ctx.require('quality.concession')
        check_scope(decision, ctx.user, 'quality.concession')
    row = inspection_doc(ctx, decision.inspection_id, 'quality.approve')
    if decision.status != 'pending' or row.status != 'approved' or not row.source_move_id:
        raise InvalidState('Disposition must be pending against approved stock evidence')
    if decision.qty > remaining(ctx, row, exclude=decision.id):
        raise Conflict('quality_disposition_overclaimed', 'Approved dispositions exceed inspected quantity')
    target = destination(ctx, row, decision)
    decision.to_location_id = target
    ctx.db.flush()
    if decision.kind == 'return':
        from ..purchase.contracts import quality_return
        returned = quality_return(ctx, receipt_id=row.source['origin_id'], move_id=row.source_move_id,
            qty=decision.qty, disposition_id=decision.id, reason=decision.reason)
        move_id = returned['move_id']
    else:
        from ..stock.contracts import disposition_stock
        move = disposition_stock(ctx, source_move_id=row.source_move_id, qty=decision.qty, to_location_id=target,
            disposition_id=decision.id, reference=decision.number, note=decision.reason)
        move_id = move['id']
    decision.move_id, decision.status = move_id, 'approved'
    decision.version += 1
    ctx.db.flush()
    audit(ctx, 'QUALITY', 'disposition.approve', decision.number, entity='quality.disposition', entity_id=decision.id,
        detail={'reason': decision.reason, 'kind': decision.kind, 'move_id': decision.move_id})
    emit(ctx, 'QUALITY', 'stock.changed', {'origin_type': 'quality.disposition', 'origin_id': decision.id},
        dedupe_key=f'quality.disposition:{decision.id}:approved')


def reject_disposition(ctx, ident, reason):
    decision = disposition_doc(ctx, ident, 'quality.approve', lock=True)
    if decision.status != 'pending':
        raise InvalidState('Only pending dispositions can be rejected')
    decision.status, decision.reject_reason = 'rejected', reason
    decision.version += 1
    audit(ctx, 'QUALITY', 'disposition.reject', decision.number, entity='quality.disposition', entity_id=decision.id,
        detail={'reason': reason})


def attachment_owner(ctx, ident, write, disposition=False):
    perm = 'quality.write' if write else 'quality.read'
    ctx.require(perm)
    row = disposition_doc(ctx, ident, perm) if disposition else inspection_doc(ctx, ident, perm)
    if write and row.status != 'draft':
        raise InvalidState('Only draft quality records allow attachment changes')
