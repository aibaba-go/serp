import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import Package

router = APIRouter(prefix='/rfq', tags=['rfq'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class ScopeLine(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    product_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    specification: str | None = Field(None, max_length=2000)


class ScopeIn(StrictIn):
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    lines: list[ScopeLine] = Field(min_length=1, max_length=200)
    note: str | None = Field(None, max_length=2000)


class CreateIn(ScopeIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')


class UpdateIn(ScopeIn):
    version: int = Field(ge=1)


class TargetIn(StrictIn):
    key: str = Field(min_length=1, max_length=60)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class QuoteLine(StrictIn):
    source_key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    targets: list[TargetIn] = Field(min_length=1, max_length=200)
    uom_id: int = Field(gt=0)
    unit_price: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    tax_id: int | None = Field(None, gt=0)
    tax_recoverable: bool | None = None
    alternative: str | None = Field(None, max_length=2000)


class FeeIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    amount: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    product_id: int | None = Field(None, gt=0)


class QuoteIn(StrictIn):
    package_version: int = Field(ge=1)
    partner_id: int = Field(gt=0)
    currency_code: str = Field(min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=10)
    valid_until: dt.date
    payment_terms_days: int = Field(30, ge=0, le=365)
    delivery_days: int | None = Field(None, ge=0, le=3650)
    warranty: str | None = Field(None, max_length=1000)
    deviations: str | None = Field(None, max_length=2000)
    reference: str | None = Field(None, max_length=80)
    lines: list[QuoteLine] = Field(max_length=200)
    fees: list[FeeIn] = Field(default_factory=list, max_length=50)


class AwardIn(StrictIn):
    package_version: int = Field(ge=1)
    quote_id: int = Field(gt=0)
    reason: str = Field('', max_length=1000)
    lines: list[TargetIn] = Field(min_length=1, max_length=200)


class EstimateLine(StrictIn):
    key: str = Field(min_length=1, max_length=60)
    unit_amount: Decimal = Field(ge=0, max_digits=20, decimal_places=6)


class EstimateIn(StrictIn):
    package_version: int = Field(ge=1)
    currency_code: str = Field(min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=10)
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')
    lines: list[EstimateLine] = Field(min_length=1, max_length=200)


@router.post('/packages/{ident}/estimates')
def create_estimate(ident: int, body: EstimateIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote'))):
    return action(ctx, ident, body, 'rfq.write', service.save_estimate)


@router.post('/estimates/{ident}/submit')
def submit_estimate(ident: int, body: VersionIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote'))):
    service.estimate_doc(ctx, ident, 'rfq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_estimate(ctx, ident, body))


@router.get('/packages')
def packages(q: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('rfq.read'))):
    stmt = scoped(select(Package), Package, ctx.user, 'rfq.read').order_by(Package.id.desc())
    if q:
        stmt = stmt.where(Package.code.ilike(like(q)) | Package.title.ilike(like(q)))
    if status:
        stmt = stmt.where(Package.status == status)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.package_out(ctx, row) for row in rows], 'total': total}


@router.post('/packages')
def create(body: CreateIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_package(ctx, body))


@router.get('/packages/{ident}')
def get_package(ident: int, ctx: Ctx = Depends(need('rfq.read'))):
    return service.package_out(ctx, service.package_doc(ctx, ident))


@router.put('/packages/{ident}')
def update(ident: int, body: UpdateIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write'))):
    service.package_doc(ctx, ident, 'rfq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.save_package(ctx, body, ident))


def action(ctx, ident, body, perm, fn):
    service.package_doc(ctx, ident, perm)
    return ctx.idempotent(body.model_dump(), lambda: fn(ctx, ident, body))


@router.post('/packages/{ident}/publish')
def publish(ident: int, body: VersionIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write'))):
    return action(ctx, ident, body, 'rfq.write', service.publish)


@router.post('/packages/{ident}/derive')
def derive(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write'))):
    return action(ctx, ident, body, 'rfq.write', service.derive)


@router.post('/packages/{ident}/quotes')
def create_quote(ident: int, body: QuoteIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote'))):
    return action(ctx, ident, body, 'rfq.write', service.save_quote)


@router.get('/packages/{ident}/comparison')
def comparison(ident: int, ctx: Ctx = Depends(need('rfq.read', 'field.quote'))):
    return service.comparison(ctx, service.package_doc(ctx, ident))


@router.post('/packages/{ident}/awards')
def create_award(ident: int, body: AwardIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote'))):
    return action(ctx, ident, body, 'rfq.write', service.save_award)


@router.get('/awards/{ident}')
def get_award(ident: int, ctx: Ctx = Depends(need('rfq.read', 'field.quote'))):
    return service.award_out(ctx, service.award_doc(ctx, ident))


@router.post('/awards/{ident}/submit')
def submit_award(ident: int, body: VersionIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote'))):
    service.award_doc(ctx, ident, 'rfq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_award(ctx, ident, body))


@router.post('/awards/{ident}/convert')
def convert_award(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('rfq.read', 'rfq.write', 'field.quote', 'purchase.write', 'trade.write'))):
    service.award_doc(ctx, ident, 'rfq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.convert_award(ctx, ident, body))
