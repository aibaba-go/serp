import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...kernel.context import Ctx, check_scope, scoped
from ...kernel.http import need
from ...kernel.query import paginate
from . import service
from .models import Demand, Policy, Run

router = APIRouter(prefix='/plan', tags=['plan'])


class DemandIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_key: str = Field(min_length=1, max_length=100, pattern=r'\S')
    source_version: int = Field(1, ge=1)
    kind: Literal['forecast', 'schedule', 'firm', 'project']
    product_id: int = Field(gt=0)
    location_id: int = Field(gt=0)
    due_date: dt.date
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    delivered_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    customer_key: str = Field('', max_length=100)
    forecast_group: str = Field('', max_length=100)
    business_key: str | None = Field(None, max_length=100)
    active: bool = True

    @model_validator(mode='after')
    def quantities(self):
        if self.delivered_qty > self.qty or self.kind == 'forecast' and self.delivered_qty:
            raise ValueError('Fulfilled quantity must not exceed demand; forecasts cannot be fulfilled')
        return self


class PolicyIn(BaseModel):
    product_id: int = Field(gt=0)
    location_id: int = Field(gt=0)
    supply_kind: Literal['purchase', 'manufacture'] = 'purchase'
    strategy: Literal['MTS', 'MTO', 'ATO', 'ETO', 'CTO'] = 'MTS'
    bom_revision_id: int | None = Field(None, gt=0)
    min_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    max_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    min_lot_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    multiple_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    batch_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    lead_days: int = Field(0, ge=0, le=365)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], min_length=1, max_length=7)
    version: int | None = Field(None, ge=1)

    @model_validator(mode='after')
    def rules(self):
        if self.max_qty < self.min_qty or any(day not in range(7) for day in self.weekdays) or len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError('Invalid stock targets or working weekdays')
        if self.supply_kind == 'manufacture' and not self.bom_revision_id:
            raise ValueError('Manufacturing policy requires a published BOM revision')
        if self.supply_kind == 'purchase' and self.bom_revision_id:
            raise ValueError('Purchase policy cannot reference a manufacturing BOM')
        return self


class RunIn(BaseModel):
    location_id: int = Field(gt=0)
    start_date: dt.date
    end_date: dt.date
    include_sales: bool = False
    include_purchase: bool = False
    include_project: bool = False

    @model_validator(mode='after')
    def window(self):
        if not 0 <= (self.end_date - self.start_date).days <= 366:
            raise ValueError('Planning window must be ordered and no longer than 366 days')
        return self


class ConvertIn(BaseModel):
    version: int = Field(ge=1)
    partner_id: int = Field(gt=0)
    currency_code: str = Field(min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=10)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    tax_id: int | None = Field(None, gt=0)


class ReleaseIn(BaseModel):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.get('/demands')
def demands(location_id: int | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('plan.read'))):
    stmt = scoped(select(Demand), Demand, ctx.user, 'plan.read').order_by(Demand.id.desc())
    if location_id:
        stmt = stmt.where(Demand.location_id == location_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.demand_out(row) for row in rows], 'total': total}


@router.post('/demands')
def create_demand(body: DemandIn, ctx: Ctx = Depends(need('plan.write'))):
    row = ctx.db.execute(select(Demand).where(Demand.source_key == body.source_key)).scalar_one_or_none()
    if row:
        check_scope(row, ctx.user, 'plan.write')
    return ctx.idempotent(body.model_dump(), lambda: service.save_demand(ctx, body))


@router.get('/policies')
def policies(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('plan.read'))):
    rows, total = paginate(ctx.db, scoped(select(Policy), Policy, ctx.user, 'plan.read').order_by(Policy.id.desc()), limit, offset)
    return {'items': [service.policy_out(row) for row in rows], 'total': total}


@router.post('/policies')
def create_policy(body: PolicyIn, ctx: Ctx = Depends(need('plan.write'))):
    row = ctx.db.execute(select(Policy).where(Policy.product_id == body.product_id, Policy.location_id == body.location_id)).scalar_one_or_none()
    if row:
        check_scope(row, ctx.user, 'plan.write')
    return ctx.idempotent(body.model_dump(), lambda: service.save_policy(ctx, body))


@router.get('/runs')
def runs(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('plan.read'))):
    rows, total = paginate(ctx.db, scoped(select(Run), Run, ctx.user, 'plan.read').order_by(Run.id.desc()), limit, offset)
    return {'items': [{key: getattr(row, key) for key in ('id', 'location_id', 'start_date', 'end_date', 'status', 'created_at')} for row in rows], 'total': total}


@router.post('/runs')
def create_run(body: RunIn, ctx: Ctx = Depends(need('plan.run', 'plan.read'))):
    result = ctx.idempotent(body.model_dump(), lambda: service.create_run(ctx, body))
    if ctx.replayed:
        service.check_project_sources(ctx, result['snapshot'])
    return result


@router.get('/runs/{ident}')
def get_run(ident: int, ctx: Ctx = Depends(need('plan.read'))):
    row = ctx.get(Run, ident, entity='plan.run')
    check_scope(row, ctx.user, 'plan.read')
    return service.run_out(ctx, row)


@router.post('/suggestions/{ident}/convert')
def convert(ident: int, body: ConvertIn, ctx: Ctx = Depends(need('plan.convert', 'purchase.write', 'field.quote'))):
    service.conversion_scope(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.convert(ctx, ident, body))


class ManufactureIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)


@router.post('/suggestions/{ident}/manufacture')
def manufacture(ident: int, body: ManufactureIn, ctx: Ctx = Depends(need('plan.convert', 'mfg.write', 'bom.read'))):
    service.conversion_scope(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.manufacture(ctx, ident, body))


@router.post('/suggestions/{ident}/release')
def release(ident: int, body: ReleaseIn, ctx: Ctx = Depends(need('plan.convert'))):
    service.conversion_scope(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.release(ctx, ident, body))
