"""Stock ledger engine. Every mutation locks the product's valuation row first, so availability checks are serialised per product."""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ...kernel.context import Ctx
from ...kernel.errors import Conflict, DomainError, InvalidState, NotFound
from ..master.contracts import product_snapshot, round_qty
from .models import STOCKED, Location, Lot, Move, Quant, Reservation, Valuation

ZERO = Decimal('0')
Q6 = Decimal('0.000001')


class InsufficientStock(DomainError):
    status = 409

    def __init__(self, product: dict, location: Location, available: Decimal, requested: Decimal, reason: str = 'available'):
        super().__init__('insufficient_stock', f'{product["code"]}: only {available.normalize():f} {reason} at {location.code}, {requested.normalize():f} requested',
                         details={'product_id': product['id'], 'location_id': location.id, 'available': available, 'requested': requested, 'reason': reason})


def lock_products(db, product_ids) -> dict[int, Valuation]:
    ids = sorted(set(product_ids))
    if not ids:
        return {}
    db.execute(insert(Valuation).values([{'product_id': i, 'qty': 0, 'value': 0} for i in ids]).on_conflict_do_nothing())
    rows = db.execute(select(Valuation).where(Valuation.product_id.in_(ids)).order_by(Valuation.product_id).with_for_update()
                      .execution_options(populate_existing=True)).scalars()
    return {r.product_id: r for r in rows}


def location(db, location_id: int) -> Location:
    loc = db.get(Location, location_id)
    if loc is None:
        raise NotFound('location', location_id)
    return loc


def location_by_kind(db, kind: str) -> int:
    loc_id = db.execute(select(Location.id).where(Location.kind == kind, Location.warehouse_id.is_(None), Location.active.is_(True)).order_by(Location.id)).scalar()
    if loc_id is None:
        raise DomainError('location_missing', f'No active {kind} location configured')
    return loc_id


def default_location(db, warehouse_id: int | None = None) -> int:
    stmt = select(Location.id).where(Location.kind == 'internal', Location.active.is_(True)).order_by(Location.is_default.desc(), Location.id)
    if warehouse_id:
        stmt = stmt.where(Location.warehouse_id == warehouse_id)
    loc_id = db.execute(stmt).scalar()
    if loc_id is None:
        raise DomainError('location_missing', 'No active stock location configured')
    return loc_id


def ensure_lot(db, product_id: int, code: str, expiry_date=None) -> int:
    code = code.strip()
    if not code:
        raise DomainError('lot_required', 'Lot number is required', field='lot_code')
    db.execute(insert(Lot).values(product_id=product_id, code=code, expiry_date=expiry_date).on_conflict_do_nothing())
    return db.execute(select(Lot.id).where(Lot.product_id == product_id, Lot.code == code)).scalar_one()


def find_lot(db, product_id: int, code: str) -> int:
    lot_id = db.execute(select(Lot.id).where(Lot.product_id == product_id, Lot.code == code.strip())).scalar()
    if lot_id is None:
        raise DomainError('lot_unknown', f'Lot {code} does not exist for this product', field='lot_code')
    return lot_id


def _quant(db, product_id: int, location_id: int, lot_id: int | None, create: bool) -> Quant | None:
    q = db.execute(select(Quant).where(Quant.product_id == product_id, Quant.location_id == location_id, Quant.lot_key == (lot_id or 0))
                   .with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if q is None and create:
        q = Quant(product_id=product_id, location_id=location_id, lot_id=lot_id, lot_key=lot_id or 0, qty=ZERO)
        db.add(q)
        db.flush()
    return q


def on_hand(db, product_id: int, location_id: int | None = None, lot_id: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(Quant.qty), 0)).where(Quant.product_id == product_id)
    if location_id:
        stmt = stmt.where(Quant.location_id == location_id)
    else:
        stmt = stmt.join(Location, Location.id == Quant.location_id).where(Location.usable.is_(True), Location.kind == 'internal')
    if lot_id:
        stmt = stmt.where(Quant.lot_id == lot_id)
    return Decimal(db.execute(stmt).scalar())


def reserved(db, product_id: int, location_id: int | None = None, exclude_id: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(Reservation.qty), 0)).where(Reservation.product_id == product_id, Reservation.status == 'active')
    if location_id:
        stmt = stmt.where(Reservation.location_id == location_id)
    if exclude_id:
        stmt = stmt.where(Reservation.id != exclude_id)
    return Decimal(db.execute(stmt).scalar())


def _check_qty(product: dict, qty) -> Decimal:
    qty = Decimal(qty)
    if qty <= 0:
        raise DomainError('qty_positive', 'Quantity must be greater than zero', field='qty')
    if round_qty(qty, product['uom_decimals']) != qty:
        raise DomainError('qty_precision', f'{product["code"]} allows {product["uom_decimals"]} decimal places in {product["uom_code"]}', field='qty')
    return qty


def post_move(ctx: Ctx, *, product_id: int, qty, from_location_id: int, to_location_id: int, origin_module: str, origin_type: str,
              origin_id: int | None = None, origin_line_id: int | None = None, lot_id: int | None = None, unit_cost: Decimal | None = None,
              reference: str | None = None, note: str | None = None, reservation_id: int | None = None, check_reserved: bool = True,
              reversal_of_id: int | None = None, reversal_value: Decimal | None = None) -> Move:
    db = ctx.db
    val = lock_products(db, [product_id])[product_id]
    product = product_snapshot(db, product_id, require_active=reversal_of_id is None, mark_used=True)
    if product['is_service']:
        raise DomainError('service_not_stocked', f'{product["code"]} is a service and has no stock', field='product_id')
    qty = _check_qty(product, qty)
    src, dst = location(db, from_location_id), location(db, to_location_id)
    if not src.active or not dst.active:
        raise DomainError('location_inactive', 'Source and destination must be active')
    if unit_cost is not None and (not Decimal(unit_cost).is_finite() or unit_cost < 0):
        raise DomainError('cost_invalid', 'Unit cost must be finite and non-negative', field='unit_cost')
    if src.id == dst.id:
        raise DomainError('same_location', 'Source and destination must differ', field='to_location_id')
    src_stocked, dst_stocked = src.kind in STOCKED, dst.kind in STOCKED
    if not src_stocked and not dst_stocked:
        raise DomainError('no_stock_location', 'A move must touch a stock location')
    if product['tracking'] == 'lot':
        if not lot_id:
            raise DomainError('lot_required', f'{product["code"]} is lot tracked', field='lot_code')
        lot = db.get(Lot, lot_id)
        if lot is None:
            raise DomainError('lot_unknown', 'Lot does not exist', field='lot_code')
        if lot.product_id != product_id:
            raise DomainError('lot_mismatch', 'Lot belongs to another product', field='lot_code')
    else:
        lot_id = None
    from ...kernel.plugin import registry
    if src.kind == 'quality' and registry.get('QUALITY'):
        from ..quality.contracts import authorize_movement
        authorize_movement(ctx, product_id=product_id, lot_id=lot_id, qty=qty, from_location_id=src.id,
            to_location_id=dst.id, origin_module=origin_module, origin_type=origin_type, origin_id=origin_id)
    res = None
    if reservation_id:
        res = db.get(Reservation, reservation_id, with_for_update=True)
        if res is None or res.product_id != product_id or res.location_id != src.id or res.status != 'active':
            raise InvalidState('Reservation is not active for this product and location')
    if src_stocked:
        quant = _quant(db, product_id, src.id, lot_id, create=False)
        have = quant.qty if quant else ZERO
        if have < qty:
            raise InsufficientStock(product, src, have, qty, 'on hand' + (' in this lot' if lot_id else ''))
        if src.usable and check_reserved:
            free = on_hand(db, product_id, src.id) - reserved(db, product_id, src.id, exclude_id=res.id if res else None)
            if free < qty:
                raise InsufficientStock(product, src, max(free, ZERO), qty, 'unreserved')
        quant.qty -= qty
    if dst_stocked:
        _quant(db, product_id, dst.id, lot_id, create=True).qty += qty
    if dst_stocked and not src_stocked:
        kind = 'in'
        cost = unit_cost if unit_cost is not None else (val.avg_cost if val.avg_cost is not None else (product['standard_cost'] or ZERO))
        move_value = reversal_value if reversal_value is not None else (qty * cost).quantize(Q6)
        val.qty += qty
        val.value += move_value
        val.avg_cost = (val.value / val.qty).quantize(Q6)
    elif src_stocked and not dst_stocked:
        kind = 'out'
        cost = unit_cost if unit_cost is not None else (val.avg_cost or ZERO)
        move_value = reversal_value if reversal_value is not None else (qty * cost).quantize(Q6)
        if unit_cost is None and val.qty == qty:
            move_value = val.value
            cost = move_value / qty
        remaining_value = val.value - move_value
        if remaining_value < 0 or (val.qty == qty and remaining_value != 0):
            raise Conflict('valuation_conflict', 'The original cost conflicts with current inventory value; reconcile valuation before returning stock',
                           details={'product_id': product_id, 'current_value': val.value, 'return_value': move_value})
        val.qty -= qty
        val.value = remaining_value
        if val.qty:
            val.avg_cost = (val.value / val.qty).quantize(Q6)
    else:
        kind, cost = 'internal', val.avg_cost or ZERO
        move_value = ZERO
    if res is not None:
        res.qty = max(res.qty - qty, ZERO)
        if res.qty == 0:
            res.status = 'done'
    move = Move(product_id=product_id, lot_id=lot_id, qty=qty, from_location_id=src.id, to_location_id=dst.id, unit_cost=Decimal(cost).quantize(Q6),
                value=move_value, valuation=kind, origin_module=origin_module, origin_type=origin_type, origin_id=origin_id,
                origin_line_id=origin_line_id, reference=reference, note=note, user_id=ctx.principal.user_id if ctx.principal else None,
                reversal_of_id=reversal_of_id)
    db.add(move)
    db.flush()
    return move


def reverse_move(ctx: Ctx, move_id: int, *, reason: str, origin_module: str | None = None, origin_type: str | None = None) -> Move:
    original = ctx.db.get(Move, move_id, with_for_update=True)
    if original is None:
        raise NotFound('stock_move', move_id)
    if original.reversal_of_id:
        raise InvalidState('A reversal cannot itself be reversed; post a new move instead')
    if ctx.db.execute(select(Move.id).where(Move.reversal_of_id == original.id)).first():
        raise Conflict('already_reversed', 'This move has already been reversed')
    return post_move(ctx, product_id=original.product_id, qty=original.qty, from_location_id=original.to_location_id, to_location_id=original.from_location_id,
                     lot_id=original.lot_id, unit_cost=original.unit_cost, origin_module=origin_module or original.origin_module,
                     origin_type=origin_type or original.origin_type, origin_id=original.origin_id, origin_line_id=original.origin_line_id,
                     reference=original.reference, note=reason, reversal_of_id=original.id, reversal_value=original.value)


def reserve(ctx: Ctx, *, product_id: int, location_id: int, qty, origin_module: str, origin_type: str, origin_id: int,
            origin_line_id: int | None = None, reference: str | None = None, partial: bool = False) -> Decimal:
    db = ctx.db
    product = product_snapshot(db, product_id)
    if product['is_service']:
        return ZERO
    qty = _check_qty(product, qty)
    loc = location(db, location_id)
    if loc.kind != 'internal' or not loc.usable:
        raise DomainError('location_not_usable', f'{loc.code} cannot hold reservations', field='location_id')
    lock_products(db, [product_id])
    free = on_hand(db, product_id, loc.id) - reserved(db, product_id, loc.id)
    take = min(qty, max(free, ZERO))
    if take < qty and not partial:
        raise InsufficientStock(product, loc, max(free, ZERO), qty, 'unreserved')
    if take > 0:
        db.add(Reservation(product_id=product_id, location_id=loc.id, qty=take, origin_module=origin_module, origin_type=origin_type, origin_id=origin_id,
                           origin_line_id=origin_line_id, reference=reference))
        db.flush()
    return take


def active_reservations(db, origin_module: str, origin_type: str, origin_id: int, origin_line_id: int | None = None, *, lock=True) -> list[Reservation]:
    stmt = select(Reservation).where(Reservation.origin_module == origin_module, Reservation.origin_type == origin_type, Reservation.origin_id == origin_id,
                                     Reservation.status == 'active').order_by(Reservation.id)
    if origin_line_id is not None:
        stmt = stmt.where(Reservation.origin_line_id == origin_line_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return list(db.execute(stmt).scalars())


def release(ctx: Ctx, origin_module: str, origin_type: str, origin_id: int, origin_line_id: int | None = None, qty: Decimal | None = None) -> Decimal:
    rows = active_reservations(ctx.db, origin_module, origin_type, origin_id, origin_line_id, lock=False)
    lock_products(ctx.db, [r.product_id for r in rows])
    rows = active_reservations(ctx.db, origin_module, origin_type, origin_id, origin_line_id)
    left, released = (Decimal(qty) if qty is not None else None), ZERO
    for r in rows:
        take = r.qty if left is None else min(r.qty, left)
        r.qty -= take
        released += take
        if r.qty == 0:
            r.status = 'cancelled'
        if left is not None:
            left -= take
            if left <= 0:
                break
    return released
