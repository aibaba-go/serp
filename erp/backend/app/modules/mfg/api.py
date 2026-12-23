import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import paginate
from . import service
from .models import Order

router = APIRouter(prefix='/mfg', tags=['mfg'])


class OrderIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    bom_revision_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    batches: int = Field(1, ge=1, le=1000000)
    location_id: int = Field(gt=0)
    start_date: dt.date
    due_date: dt.date
    note: str | None = Field(None, max_length=1000)

    @model_validator(mode='after')
    def dates(self):
        if self.due_date < self.start_date:
            raise ValueError('Completion date cannot precede release date')
        return self


class VersionIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class IssueIn(VersionIn):
    material_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, min_length=1, max_length=100, pattern=r'\S')
    supplemental: bool = False
    reason: str | None = Field(None, max_length=1000)


class ReturnIn(ReasonIn):
    issue_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class FinishIn(VersionIn):
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    to_location_id: int | None = Field(None, gt=0)
    lot_code: str | None = Field(None, min_length=1, max_length=100, pattern=r'\S')


@router.get('/orders')
def orders(status: str | None = None, q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('mfg.read'))):
    stmt = scoped(select(Order), Order, ctx.user, 'mfg.read').order_by(Order.id.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        stmt = stmt.where(Order.number.ilike(f'%{q}%'))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.order_out(ctx, row) for row in rows], 'total': total}


@router.get('/orders/{ident}')
def get_order(ident: int, ctx: Ctx = Depends(need('mfg.read'))):
    return service.order_out(ctx, service.order_doc(ctx, ident))


@router.post('/orders')
def create_order(body: OrderIn, ctx: Ctx = Depends(need('mfg.write', 'bom.read'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_order(ctx, body))


def perform(ctx, ident, body, perm, fn):
    service.order_doc(ctx, ident, perm)
    return ctx.idempotent(body.model_dump(), lambda: fn(ctx, ident, body))


@router.post('/orders/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('mfg.write'))):
    return perform(ctx, ident, body, 'mfg.write', service.submit)


@router.post('/orders/{ident}/reserve')
def reserve(ident: int, body: VersionIn, ctx: Ctx = Depends(need('mfg.execute'))):
    return perform(ctx, ident, body, 'mfg.execute', service.reserve)


@router.post('/orders/{ident}/issue')
def issue(ident: int, body: IssueIn, ctx: Ctx = Depends(need('mfg.execute'))):
    return perform(ctx, ident, body, 'mfg.execute', service.issue)


@router.post('/orders/{ident}/return')
def return_material(ident: int, body: ReturnIn, ctx: Ctx = Depends(need('mfg.execute'))):
    return perform(ctx, ident, body, 'mfg.execute', service.return_material)


@router.post('/orders/{ident}/finish')
def finish(ident: int, body: FinishIn, ctx: Ctx = Depends(need('mfg.execute'))):
    return perform(ctx, ident, body, 'mfg.execute', service.finish)


@router.post('/orders/{ident}/cancel')
def cancel(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('mfg.write'))):
    return perform(ctx, ident, body, 'mfg.write', service.cancel)


@router.post('/orders/{ident}/close')
def close(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('mfg.execute'))):
    return perform(ctx, ident, body, 'mfg.execute', service.close)
