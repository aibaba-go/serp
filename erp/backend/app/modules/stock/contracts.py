from decimal import Decimal

from sqlalchemy import select

from ...kernel.context import Ctx
from ...kernel.errors import DomainError, NotFound
from ..master.contracts import product_snapshot
from . import engine
from .models import Move


def lock_stock(db, product_ids) -> None:
    engine.lock_products(db, product_ids)


def stock_location(db, warehouse_id: int | None = None) -> int:
    return engine.default_location(db, warehouse_id)


def virtual_location(db, kind: str) -> int:
    return engine.location_by_kind(db, kind)


def location_snapshot(db, ident: int) -> dict:
    row = engine.location(db, ident)
    return {'id': row.id, 'code': row.code, 'name': row.name, 'kind': row.kind, 'usable': row.usable, 'active': row.active}


def subcontract_location(ctx: Ctx, task_id: int, partner_id: int) -> int:
    ctx.require('stock.write')
    from sqlalchemy.dialects.postgresql import insert
    from .models import Location
    code = f'SUB-{task_id}-{partner_id}'
    ctx.db.execute(insert(Location).values(code=code, name=f'Subcontract {task_id} / supplier {partner_id}',
        warehouse_id=engine.location(ctx.db, stock_location(ctx.db)).warehouse_id,
        kind='transit', usable=False, is_default=False, active=True).on_conflict_do_nothing(index_elements=['code']))
    row = ctx.db.execute(select(Location).where(Location.code == code).with_for_update()).scalar_one()
    if row.kind != 'transit' or row.usable or not row.active or row.is_default:
        raise DomainError('subcon_custody_location', 'Subcontract custody requires an active non-usable transit location')
    return row.id


def availability(db, product_id: int, location_id: int) -> dict:
    qty, reserved = engine.on_hand(db, product_id, location_id), engine.reserved(db, product_id, location_id)
    loc = engine.location(db, location_id)
    return {'on_hand': qty, 'reserved': reserved, 'available': max(qty - reserved, Decimal('0')) if loc.active and loc.usable else Decimal('0')}


def planning_stock(db, product_id: int, location_id: int, origins: dict[str, tuple]) -> dict:
    from .models import Reservation
    result = availability(db, product_id, location_id)
    rows = db.execute(select(Reservation).where(Reservation.product_id == product_id, Reservation.location_id == location_id,
                                               Reservation.status == 'active', Reservation.qty > 0)).scalars()
    paired = {origin: key for key, origin in origins.items()}
    dedicated = {}
    for row in rows:
        key = paired.get((row.origin_module, row.origin_type, row.origin_id, row.origin_line_id))
        if key:
            dedicated[key] = dedicated.get(key, Decimal(0)) + row.qty
    return {**result, 'dedicated': dedicated}


def move_out(row: Move) -> dict:
    return {k: getattr(row, k) for k in ('id', 'product_id', 'qty', 'unit_cost', 'value', 'lot_id', 'from_location_id', 'to_location_id',
                                        'valuation', 'origin_module', 'origin_type', 'origin_id', 'origin_line_id', 'reference')}


def movement(db, ident: int) -> dict:
    row = db.get(Move, ident)
    if row is None:
        raise NotFound('stock_move', ident)
    return move_out(row)


def inspection_source(ctx: Ctx, ident: int, *, lock=False) -> dict:
    ctx.require('stock.read')
    row = ctx.get(Move, ident)
    source_qty = row.qty
    if row.origin_module == 'STOCK' and row.origin_type == 'stock.transfer':
        from .service import transfer_doc
        transfer_doc(ctx, row.origin_id, 'stock.read', lock=lock)
    elif row.origin_module == 'PURCHASE' and row.origin_type == 'purchase.receipt':
        from ..purchase.contracts import quality_receipt
        source_qty = quality_receipt(ctx, row.origin_id, row.id, lock=lock)['qty']
    elif row.origin_module == 'MFG' and row.origin_type == 'mfg.receipt':
        from ..mfg.contracts import quality_receipt
        source_qty = quality_receipt(ctx, row.origin_id, row.id, lock=lock)['qty']
    elif row.origin_module == 'SUBCON' and row.origin_type == 'subcon.receipt':
        from ..subcon.contracts import quality_receipt
        source_qty = quality_receipt(ctx, row.origin_id, row.id, lock=lock)['qty']
    elif row.origin_module == 'QUALITY' and row.origin_type == 'quality.disposition':
        from ..quality.contracts import reinspection_source
        source_qty = reinspection_source(ctx, row.origin_id, row.id, lock=lock)
    else:
        raise DomainError('quality_source_unsupported', 'Inspect a scoped quarantine transfer, purchase or manufacturing receipt, or rework')
    if row.reversal_of_id or ctx.db.execute(select(Move.id).where(Move.reversal_of_id == row.id)).first():
        raise DomainError('quality_source_reversed', 'Reversed movements cannot be inspected')
    if location_snapshot(ctx.db, row.to_location_id)['kind'] != 'quality':
        raise DomainError('quality_source_location', 'Stock inspections require a quarantine destination')
    return {**move_out(row), 'qty': source_qty}


def post_stock(ctx: Ctx, *, product_id: int, qty, from_location_id: int, to_location_id: int, origin_module: str, origin_type: str,
               origin_id: int, origin_line_id: int | None = None, lot_code: str | None = None, unit_cost: Decimal | None = None,
               reference: str | None = None, note: str | None = None, stock_value: Decimal | None = None) -> dict:
    if stock_value is not None:
        if not stock_value.is_finite() or stock_value < 0 or engine.location(ctx.db, from_location_id).kind != 'production':
            raise DomainError('stock_value_invalid', 'Exact incoming value requires a non-negative production value')
    lot_id = None
    if lot_code:
        source = engine.location(ctx.db, from_location_id)
        if source.kind not in ('internal', 'quality', 'transit'):
            lot_id = engine.ensure_lot(ctx.db, product_id, lot_code)
        else:
            lot_id = engine.find_lot(ctx.db, product_id, lot_code)
    return move_out(engine.post_move(ctx, product_id=product_id, qty=qty, from_location_id=from_location_id, to_location_id=to_location_id,
                    origin_module=origin_module, origin_type=origin_type, origin_id=origin_id, origin_line_id=origin_line_id,
                    lot_id=lot_id, unit_cost=unit_cost, reference=reference, note=note, reversal_value=stock_value))


def return_stock(ctx: Ctx, *, move_id: int, qty, origin_module: str, origin_type: str, origin_id: int,
                 origin_line_id: int | None = None, reference: str | None = None, note: str | None = None, value: Decimal | None = None) -> dict:
    original = movement(ctx.db, move_id)
    if value is not None and (not value.is_finite() or value < 0 or value > original['value']):
        raise DomainError('return_value_invalid', 'Return value must be within the original movement value')
    return move_out(engine.post_move(ctx, product_id=original['product_id'], qty=qty, lot_id=original['lot_id'],
          from_location_id=original['to_location_id'], to_location_id=original['from_location_id'], unit_cost=original['unit_cost'],
          origin_module=origin_module, origin_type=origin_type, origin_id=origin_id, origin_line_id=origin_line_id, reference=reference, note=note, reversal_value=value))


def disposition_stock(ctx: Ctx, *, source_move_id: int, qty, to_location_id: int, disposition_id: int,
                      reference: str, note: str) -> dict:
    source = movement(ctx.db, source_move_id)
    return move_out(engine.post_move(ctx, product_id=source['product_id'], qty=qty, lot_id=source['lot_id'],
        from_location_id=source['to_location_id'], to_location_id=to_location_id, origin_module='QUALITY',
        origin_type='quality.disposition', origin_id=disposition_id, reference=reference, note=note))


def reserve_stock(ctx: Ctx, *, product_id: int, location_id: int, qty, origin_module: str, origin_type: str, origin_id: int,
                  origin_line_id: int | None = None, reference: str | None = None, partial: bool = False) -> Decimal:
    return engine.reserve(ctx, product_id=product_id, location_id=location_id, qty=qty, origin_module=origin_module, origin_type=origin_type,
                          origin_id=origin_id, origin_line_id=origin_line_id, reference=reference, partial=partial)


def release_stock(ctx: Ctx, origin_module: str, origin_type: str, origin_id: int, origin_line_id: int | None = None, qty: Decimal | None = None) -> Decimal:
    return engine.release(ctx, origin_module, origin_type, origin_id, origin_line_id, qty)


def reservation_qty(db, origin_module: str, origin_type: str, origin_id: int, origin_line_id: int | None = None) -> Decimal:
    return sum((r.qty for r in engine.active_reservations(db, origin_module, origin_type, origin_id, origin_line_id, lock=False)), Decimal('0'))


def consume(ctx: Ctx, *, product_id: int, location_id: int, to_location_id: int, qty, origin_module: str, origin_type: str, origin_id: int,
            origin_line_id: int, reservation_origin_type: str, reservation_origin_id: int, lot_code: str | None = None,
            reference: str | None = None) -> list[dict]:
    engine.lock_products(ctx.db, [product_id])
    snapshot = product_snapshot(ctx.db, product_id)
    qty = engine._check_qty(snapshot, qty)
    rows = engine.active_reservations(ctx.db, origin_module, reservation_origin_type, reservation_origin_id, origin_line_id)
    rows = [r for r in rows if r.location_id == location_id and r.product_id == product_id]
    lot_id = engine.find_lot(ctx.db, product_id, lot_code) if lot_code else None
    left, moves = qty, []
    for row in rows:
        take = min(row.qty, left)
        moves.append(move_out(engine.post_move(ctx, product_id=product_id, qty=take, lot_id=lot_id, from_location_id=location_id,
             to_location_id=to_location_id, origin_module=origin_module, origin_type=origin_type, origin_id=origin_id,
             origin_line_id=origin_line_id, reference=reference, reservation_id=row.id)))
        left -= take
        if left == 0:
            break
    if left:
        moves.append(move_out(engine.post_move(ctx, product_id=product_id, qty=left, lot_id=lot_id, from_location_id=location_id,
             to_location_id=to_location_id, origin_module=origin_module, origin_type=origin_type, origin_id=origin_id,
             origin_line_id=origin_line_id, reference=reference)))
    return moves
