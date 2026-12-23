import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import CostObject

router = APIRouter(prefix='/cost', tags=['cost'])
Category = Literal['material', 'labor', 'processing', 'subcontract', 'freight', 'direct', 'allocated']


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class ScopeLine(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    category: Category
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    product_id: int | None = Field(None, gt=0)


class ObjectIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    lines: list[ScopeLine] = Field(min_length=1, max_length=200)


class BomIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    revision_id: int = Field(gt=0)
    route_revision_id: int | None = Field(None, gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    batches: int = Field(1, ge=1, le=1000000)
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class Tier(StrictIn):
    min_qty: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)


class PriceLine(StrictIn):
    key: str = Field(min_length=1, max_length=60)
    unit_price: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    currency_code: str = Field(min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=10)
    tax_id: int | None = Field(None, gt=0)
    tax_recoverable: bool | None = None
    loss_percent: Decimal = Field(Decimal(0), ge=0, le=1000, decimal_places=6)
    fixed_fee: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    tiers: list[Tier] = Field(default_factory=list, max_length=50)
    price_source: str = Field('manual', min_length=1, max_length=160)
    price_version: str | None = Field(None, max_length=60)
    valid_until: dt.date | None = None


class SnapshotIn(ReasonIn):
    kind: Literal['estimate', 'budget', 'change']
    direction: Literal['increase', 'decrease'] = 'increase'
    lines: list[PriceLine] = Field(min_length=1, max_length=200)


class FactIn(ReasonIn):
    key: str | None = Field(None, min_length=1, max_length=60)
    source_key: str = Field(min_length=1, max_length=120, pattern=r'\S')
    kind: Literal['accrual', 'adjustment', 'expense']
    qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    amount: Decimal = Field(max_digits=20, decimal_places=6)
    adjusts_id: int | None = Field(None, gt=0)


class Remaining(StrictIn):
    key: str = Field(min_length=1, max_length=60)
    source_key: str = Field(min_length=1, max_length=160)
    kind: Literal['committed', 'acquired', 'uncommitted']
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    amount: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)


class ForecastIn(ReasonIn):
    remaining: list[Remaining] = Field(max_length=600)


class Driver(StrictIn):
    key: str = Field(min_length=1, max_length=60)
    weight: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class AllocationIn(ReasonIn):
    method: Literal['quantity', 'value', 'hours', 'manual']
    drivers: list[Driver] = Field(min_length=1, max_length=200)


class MaterialMapping(StrictIn):
    material_id: int = Field(gt=0)
    key: str = Field(min_length=1, max_length=60)


class ManufacturingIn(ReasonIn):
    order_id: int = Field(gt=0)
    mappings: list[MaterialMapping] = Field(min_length=1, max_length=200)


class LaborIn(ReasonIn):
    order_id: int = Field(gt=0)
    key: str = Field(min_length=1, max_length=60)


class SubcontractIn(ReasonIn):
    task_id: int = Field(gt=0)
    processing_key: str = Field(min_length=1, max_length=60)
    mappings: list[MaterialMapping] = Field(min_length=1, max_length=200)


@router.get('/objects')
def objects(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('cost.read', 'field.cost'))):
    stmt = scoped(select(CostObject), CostObject, ctx.user, 'cost.read').order_by(CostObject.id.desc())
    if q:
        stmt = stmt.where(CostObject.code.ilike(like(q)) | CostObject.title.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.object_summary(row) for row in rows], 'total': total}


@router.post('/objects')
def create(body: ObjectIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create(ctx, body))


@router.post('/from-bom')
def from_bom(body: BomIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost', 'bom.read'))):
    if body.route_revision_id:
        ctx.require('route.read')
    return ctx.idempotent(body.model_dump(), lambda: service.from_bom(ctx, body))


@router.get('/objects/{ident}')
def get_object(ident: int, ctx: Ctx = Depends(need('cost.read', 'field.cost'))):
    return service.object_out(ctx, service.object_doc(ctx, ident))


def action(ctx, ident, body, fn):
    service.object_doc(ctx, ident, 'cost.write')
    return ctx.idempotent(body.model_dump(), lambda: fn(ctx, ident, body))


@router.post('/objects/{ident}/snapshots')
def save_snapshot(ident: int, body: SnapshotIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    return action(ctx, ident, body, service.save_snapshot)


@router.get('/snapshots/{ident}')
def get_snapshot(ident: int, ctx: Ctx = Depends(need('cost.read', 'field.cost'))):
    return service.snapshot_out(service.snapshot_doc(ctx, ident))


@router.post('/snapshots/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    service.snapshot_doc(ctx, ident, 'cost.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit(ctx, ident, body))


@router.post('/objects/{ident}/facts')
def save_fact(ident: int, body: FactIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    return action(ctx, ident, body, service.save_fact)


@router.post('/facts/{ident}/reverse')
def reverse(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    service.fact_doc(ctx, ident, 'cost.write')
    return ctx.idempotent(body.model_dump(), lambda: service.reverse(ctx, ident, body))


@router.post('/facts/{ident}/allocate')
def allocate(ident: int, body: AllocationIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    service.fact_doc(ctx, ident, 'cost.write')
    return ctx.idempotent(body.model_dump(), lambda: service.allocate(ctx, ident, body))


@router.post('/objects/{ident}/forecasts')
def save_forecast(ident: int, body: ForecastIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost'))):
    return action(ctx, ident, body, service.save_forecast)


@router.post('/objects/{ident}/import-manufacturing')
def import_manufacturing(ident: int, body: ManufacturingIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost', 'mfg.read'))):
    return action(ctx, ident, body, service.import_manufacturing)


@router.post('/objects/{ident}/import-labor')
def import_labor(ident: int, body: LaborIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost', 'route.read'))):
    return action(ctx, ident, body, service.import_labor)


@router.post('/objects/{ident}/import-subcontract')
def import_subcontract(ident: int, body: SubcontractIn, ctx: Ctx = Depends(need('cost.read', 'cost.write', 'field.cost', 'subcon.read'))):
    service.object_doc(ctx, ident, 'cost.write')
    service.subcontract_source(ctx, body.task_id)
    return ctx.idempotent(body.model_dump(), lambda: service.import_subcontract(ctx, ident, body))
