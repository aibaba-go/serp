import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ...kernel.context import Ctx, check_version, mask, scoped
from ...kernel.csvio import csv_response
from ...kernel.errors import DomainError, InvalidState
from ...kernel.http import need
from ...kernel.query import like, paginate
from ...kernel.services import audit
from ..master.contracts import product_labels
from . import engine, service
from .models import Count, Location, Lot, Move, Quant, Reservation, Transfer, Valuation, Warehouse

router = APIRouter(prefix='/stock', tags=['stock'])


class WarehouseIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=120)
    address: str | None = None
    active: bool = True
    version: int | None = None


def warehouse_out(row):
    return {k: getattr(row, k) for k in ('id', 'code', 'name', 'address', 'active', 'version')}


@router.get('/warehouses')
def warehouses(ctx: Ctx = Depends(need('stock.read'))):
    return {'items': [warehouse_out(r) for r in ctx.db.execute(select(Warehouse).order_by(Warehouse.code)).scalars()]}


@router.post('/warehouses')
def create_warehouse(body: WarehouseIn, ctx: Ctx = Depends(need('stock.write', 'stock.approve'))):
    row = Warehouse(**body.model_dump(exclude={'version'}))
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'STOCK', 'warehouse.create', row.code, entity='stock.warehouse', entity_id=row.id)
    return warehouse_out(row)


@router.put('/warehouses/{ident}')
def update_warehouse(ident: int, body: WarehouseIn, ctx: Ctx = Depends(need('stock.write', 'stock.approve'))):
    row = ctx.get(Warehouse, ident, lock=True)
    check_version(row, body.version)
    if row.code != body.code:
        raise DomainError('code_locked', 'Warehouse code cannot change', field='code')
    row.name, row.address, row.active = body.name, body.address, body.active
    audit(ctx, 'STOCK', 'warehouse.update', row.code, entity='stock.warehouse', entity_id=row.id)
    return warehouse_out(row)


class LocationIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    warehouse_id: int | None = None
    kind: Literal['internal', 'quality', 'transit', 'supplier', 'customer', 'adjustment', 'scrap', 'production', 'subcontract']
    usable: bool = True
    is_default: bool = False
    active: bool = True
    version: int | None = None


def location_out(row):
    return {k: getattr(row, k) for k in ('id', 'code', 'name', 'warehouse_id', 'kind', 'usable', 'is_default', 'active', 'version')}


def apply_location(ctx, row, body):
    if body.kind in ('internal', 'quality', 'transit'):
        if not body.warehouse_id:
            raise DomainError('warehouse_required', 'Stocked locations require a warehouse', field='warehouse_id')
        ctx.get(Warehouse, body.warehouse_id)
    elif body.warehouse_id:
        raise DomainError('virtual_warehouse', 'Virtual locations must not belong to warehouses', field='warehouse_id')
    if body.is_default and body.kind != 'internal':
        raise DomainError('invalid_default', 'Only internal locations may be defaults')
    for key, value in body.model_dump(exclude={'version'}).items():
        setattr(row, key, value)
    row.usable = body.usable and body.kind == 'internal'
    if row.is_default:
        ctx.db.execute(Location.__table__.update().where(Location.warehouse_id == row.warehouse_id,
                       Location.id != (row.id or 0)).values(is_default=False))


@router.get('/locations')
def locations(warehouse_id: int | None = None, ctx: Ctx = Depends(need('stock.read'))):
    stmt = select(Location).order_by(Location.code)
    if warehouse_id:
        stmt = stmt.where(Location.warehouse_id == warehouse_id)
    return {'items': [location_out(r) for r in ctx.db.execute(stmt).scalars()]}


@router.post('/locations')
def create_location(body: LocationIn, ctx: Ctx = Depends(need('stock.write', 'stock.approve'))):
    row = Location()
    apply_location(ctx, row, body)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'STOCK', 'location.create', row.code, entity='stock.location', entity_id=row.id)
    return location_out(row)


@router.put('/locations/{ident}')
def update_location(ident: int, body: LocationIn, ctx: Ctx = Depends(need('stock.write', 'stock.approve'))):
    row = ctx.get(Location, ident, lock=True)
    check_version(row, body.version)
    if (row.kind, row.warehouse_id, row.code) != (body.kind, body.warehouse_id, body.code):
        raise DomainError('location_identity_locked', 'Location code, kind and warehouse cannot change')
    if not body.active or not body.usable:
        res = ctx.db.execute(select(Reservation.id).where(Reservation.location_id == ident, Reservation.status == 'active').limit(1)).first()
        if res:
            raise DomainError('location_reserved', 'Release reservations before disabling this location')
    if not body.active and ctx.db.execute(select(Quant.id).where(Quant.location_id == ident, Quant.qty > 0).limit(1)).first():
        raise DomainError('location_has_stock', 'Move stock out before disabling this location')
    apply_location(ctx, row, body)
    audit(ctx, 'STOCK', 'location.update', row.code, entity='stock.location', entity_id=row.id)
    return location_out(row)


def balance_rows(ctx, product_id, location_id, warehouse_id, q, limit, offset):
    reservations = (select(Reservation.product_id, Reservation.location_id, func.sum(Reservation.qty).label('qty'))
                    .where(Reservation.status == 'active').group_by(Reservation.product_id, Reservation.location_id).subquery())
    quantities = select(Quant.product_id, Quant.location_id, func.sum(Quant.qty).label('qty')).group_by(Quant.product_id, Quant.location_id).subquery()
    stmt = (select(quantities.c.product_id, Location, quantities.c.qty, func.coalesce(reservations.c.qty, 0), Valuation.avg_cost)
            .join(Location, Location.id == quantities.c.location_id).outerjoin(Valuation, Valuation.product_id == quantities.c.product_id)
            .outerjoin(reservations, (reservations.c.product_id == quantities.c.product_id) & (reservations.c.location_id == quantities.c.location_id))
            .order_by(quantities.c.product_id, Location.code))
    if product_id:
        stmt = stmt.where(quantities.c.product_id == product_id)
    if location_id:
        stmt = stmt.where(Location.id == location_id)
    if warehouse_id:
        stmt = stmt.where(Location.warehouse_id == warehouse_id)
    if q:
        ids = [ident for ident, label in product_labels(ctx.db, ctx.db.execute(select(Quant.product_id).distinct()).scalars()).items()
               if q.casefold() in (label['code'] + ' ' + label['name']).casefold()]
        stmt = stmt.where(quantities.c.product_id.in_(ids))
    rows, total = paginate(ctx.db, stmt, limit, offset, scalars=False)
    labels = product_labels(ctx.db, [r[0] for r in rows])
    items = []
    for ident, loc, qty, reserved, cost in rows:
        available = max(qty - reserved, Decimal('0')) if loc.active and loc.usable else Decimal('0')
        items.append(mask({'product_id': ident, **labels.get(ident, {}), 'location_id': loc.id, 'location_code': loc.code,
            'location_name': loc.name, 'warehouse_id': loc.warehouse_id, 'kind': loc.kind, 'usable': loc.usable,
            'on_hand': qty, 'reserved': reserved, 'available': available, 'avg_cost': cost, 'value': qty * cost if cost is not None else None},
            ctx.user, {'avg_cost': 'field.cost', 'value': 'field.cost'}))
    return {'items': items, 'total': total}


@router.get('/balances')
def balances(product_id: int | None = None, location_id: int | None = None, warehouse_id: int | None = None, q: str | None = None,
             limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('stock.read'))):
    return balance_rows(ctx, product_id, location_id, warehouse_id, q, limit, offset)


@router.get('/balances/export')
def export_balances(ctx: Ctx = Depends(need('stock.read', 'data.export'))):
    data = balance_rows(ctx, None, None, None, None, 100000, 0)
    cols = ['code', 'name', 'uom_code', 'location_code', 'on_hand', 'reserved', 'available']
    if ctx.user.has('field.cost'):
        cols += ['avg_cost', 'value']
    audit(ctx, 'STOCK', 'balance.export', f"Exported {len(data['items'])} balances", category='export')
    return csv_response('stock.csv', cols, ([row[col] for col in cols] for row in data['items']))


@router.get('/valuations')
def valuations(product_id: int | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
               ctx: Ctx = Depends(need('stock.read', 'field.cost'))):
    stmt = select(Valuation).order_by(Valuation.product_id)
    if product_id:
        stmt = stmt.where(Valuation.product_id == product_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    labels = product_labels(ctx.db, [r.product_id for r in rows])
    return {'items': [{'product_id': r.product_id, **labels.get(r.product_id, {}), 'qty': r.qty, 'value': r.value,
                      'avg_cost': r.avg_cost, 'updated_at': r.updated_at} for r in rows], 'total': total}


@router.get('/lots')
def lots(product_id: int, ctx: Ctx = Depends(need('stock.read'))):
    rows = ctx.db.execute(select(Lot).where(Lot.product_id == product_id).order_by(Lot.code)).scalars()
    return {'items': [{'id': r.id, 'code': r.code, 'product_id': r.product_id, 'expiry_date': r.expiry_date} for r in rows]}


@router.get('/moves')
def moves(product_id: int | None = None, location_id: int | None = None, q: str | None = None,
          limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('stock.read'))):
    stmt = select(Move).order_by(Move.id.desc())
    if product_id:
        stmt = stmt.where(Move.product_id == product_id)
    if location_id:
        stmt = stmt.where(or_(Move.from_location_id == location_id, Move.to_location_id == location_id))
    if q:
        stmt = stmt.where(Move.reference.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    labels = product_labels(ctx.db, [r.product_id for r in rows])
    items = []
    for row in rows:
        data = {k: getattr(row, k) for k in ('id', 'product_id', 'qty', 'lot_id', 'from_location_id', 'to_location_id', 'unit_cost', 'value',
                    'valuation', 'origin_module', 'origin_type', 'origin_id', 'reference', 'reversal_of_id', 'note', 'posted_at')}
        data.update(labels.get(row.product_id, {}))
        items.append(mask(data, ctx.user, {'unit_cost': 'field.cost', 'value': 'field.cost'}))
    return {'items': items, 'total': total}


class TransferLineIn(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, max_length=60)
    unit_cost: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    note: str | None = Field(None, max_length=200)


class TransferIn(BaseModel):
    kind: Literal['opening', 'internal', 'scrap', 'quality', 'release']
    from_location_id: int
    to_location_id: int
    planned_date: dt.date | None = None
    note: str | None = Field(None, max_length=2000)
    lines: list[TransferLineIn] = Field(min_length=1, max_length=500)
    version: int | None = None


class ActionIn(BaseModel):
    version: int = Field(ge=1)


class ReasonIn(ActionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.get('/transfers')
def transfers(status: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
              ctx: Ctx = Depends(need('stock.read'))):
    stmt = scoped(select(Transfer), Transfer, ctx.user, 'stock.read').order_by(Transfer.id.desc())
    if status:
        stmt = stmt.where(Transfer.status == status)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.transfer_out(ctx, r) for r in rows], 'total': total}


@router.get('/transfers/{ident}')
def get_transfer(ident: int, ctx: Ctx = Depends(need('stock.read'))):
    return service.transfer_out(ctx, service.transfer_doc(ctx, ident, 'stock.read'))


@router.post('/transfers')
def create_transfer(body: TransferIn, ctx: Ctx = Depends(need('stock.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_transfer(ctx, body))


@router.put('/transfers/{ident}')
def update_transfer(ident: int, body: TransferIn, ctx: Ctx = Depends(need('stock.write'))):
    if body.version is None:
        raise DomainError('version_required', 'A record version is required', field='version')
    return service.save_transfer(ctx, body, service.transfer_doc(ctx, ident, 'stock.write', lock=True))


@router.post('/transfers/{ident}/post')
def post_transfer(ident: int, body: ActionIn, ctx: Ctx = Depends(need('stock.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.post_transfer(ctx, ident, body.version))


@router.post('/transfers/{ident}/reverse')
def reverse_transfer(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('stock.approve'))):
    return ctx.idempotent(body.model_dump(), lambda: service.reverse_transfer(ctx, ident, body.version, body.reason))


@router.post('/transfers/{ident}/cancel')
def cancel_transfer(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('stock.write'))):
    def run():
        doc = service.transfer_doc(ctx, ident, 'stock.write', lock=True)
        if doc.status != 'draft':
            raise InvalidState('Only draft transfers can be cancelled')
        check_version(doc, body.version)
        doc.status = 'cancelled'
        audit(ctx, 'STOCK', 'transfer.cancel', doc.number, entity='stock.transfer', entity_id=ident, detail={'reason': body.reason})
        return service.transfer_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


class CountIn(BaseModel):
    location_id: int
    product_ids: list[int] = Field(default_factory=list, max_length=500)
    note: str | None = Field(None, max_length=2000)


class CountLineIn(BaseModel):
    id: int
    counted_qty: Decimal = Field(ge=0, max_digits=20, decimal_places=6)


class CountUpdateIn(ActionIn):
    note: str | None = Field(None, max_length=2000)
    lines: list[CountLineIn] = Field(max_length=5000)


@router.get('/counts')
def counts(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('stock.read'))):
    stmt = scoped(select(Count), Count, ctx.user, 'stock.read').order_by(Count.id.desc())
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.count_out(ctx, r) for r in rows], 'total': total}


@router.get('/counts/{ident}')
def get_count(ident: int, ctx: Ctx = Depends(need('stock.read'))):
    return service.count_out(ctx, service.count_doc(ctx, ident, 'stock.read'))


@router.post('/counts')
def create_count(body: CountIn, ctx: Ctx = Depends(need('stock.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_count(ctx, body))


@router.put('/counts/{ident}')
def update_count(ident: int, body: CountUpdateIn, ctx: Ctx = Depends(need('stock.write'))):
    return service.update_count(ctx, ident, body)


@router.post('/counts/{ident}/submit')
def submit_count(ident: int, body: ActionIn, ctx: Ctx = Depends(need('stock.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.submit_count(ctx, ident, body.version))


@router.post('/counts/{ident}/cancel')
def cancel_count(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('stock.write'))):
    def run():
        doc = service.count_doc(ctx, ident, 'stock.write', lock=True)
        if doc.status not in ('draft', 'pending', 'rejected'):
            raise InvalidState('Posted counts cannot be cancelled')
        check_version(doc, body.version)
        from ...kernel.approvals import cancel_pending
        cancel_pending(ctx, 'stock.count', ident, body.reason)
        doc.status = 'cancelled'
        audit(ctx, 'STOCK', 'count.cancel', doc.number, entity='stock.count', entity_id=ident, detail={'reason': body.reason})
        return service.count_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)
