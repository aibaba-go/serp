from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import Boq, Revision

router = APIRouter(prefix='/boq', tags=['boq'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class LineIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    parent_key: str | None = Field(None, min_length=1, max_length=60, pattern=r'\S')
    kind: Literal['group', 'item']
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    spec: str | None = Field(None, max_length=2000)
    uom_id: int | None = Field(None, gt=0)
    qty: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    budget_unit_price: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    contract_unit_price: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    estimate_unit_price: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)

    @model_validator(mode='after')
    def shape(self):
        if self.kind == 'item' and (self.uom_id is None or self.qty is None):
            raise ValueError('BOQ items require a unit and quantity')
        if self.kind == 'group' and any(value is not None for value in
                (self.uom_id, self.qty, self.budget_unit_price, self.contract_unit_price, self.estimate_unit_price)):
            raise ValueError('BOQ groups cannot carry item quantities or prices')
        return self


class ScopeIn(StrictIn):
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    note: str | None = Field(None, max_length=2000)
    lines: list[LineIn] = Field(min_length=1, max_length=500)


class CreateIn(ScopeIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    project_ref: str = Field(min_length=1, max_length=120, pattern=r'\S')
    direction: Literal['expense', 'income']
    currency_code: str = Field(min_length=3, max_length=3)
    tax_basis: Literal['exclusive', 'inclusive']


class UpdateIn(ScopeIn):
    version: int = Field(ge=1)


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.get('')
def listing(q: str | None = None, boq_id: int | None = None, status: str | None = None,
            limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('boq.read'))):
    stmt = scoped(select(Revision).join(Boq, Boq.id == Revision.boq_id), Revision, ctx.user, 'boq.read')
    if q:
        stmt = stmt.where(Boq.code.ilike(like(q)) | Revision.title.ilike(like(q)))
    if boq_id:
        stmt = stmt.where(Boq.id == boq_id)
    if status:
        stmt = stmt.where(Revision.status == status)
    rows, total = paginate(ctx.db, stmt.order_by(Revision.id.desc()), limit, offset)
    return {'items': [service.revision_out(ctx, row) for row in rows], 'total': total}


@router.post('')
def create(body: CreateIn, ctx: Ctx = Depends(need('boq.read', 'boq.write', 'field.cost'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create(ctx, body))


@router.get('/revisions/{ident}')
def detail(ident: int, ctx: Ctx = Depends(need('boq.read'))):
    return service.revision_out(ctx, service.revision_doc(ctx, ident))


@router.put('/revisions/{ident}')
def update(ident: int, body: UpdateIn, ctx: Ctx = Depends(need('boq.read', 'boq.write', 'field.cost'))):
    service.revision_doc(ctx, ident, 'boq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.update(ctx, ident, body))


@router.post('/revisions/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('boq.read', 'boq.write', 'field.cost'))):
    service.revision_doc(ctx, ident, 'boq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit(ctx, ident, body))


@router.post('/revisions/{ident}/derive')
def derive(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('boq.read', 'boq.write', 'field.cost'))):
    service.revision_doc(ctx, ident, 'boq.write')
    return ctx.idempotent(body.model_dump(), lambda: service.derive(ctx, ident, body))


@router.get('/revisions/{ident}/compare')
def compare(ident: int, other_id: int, ctx: Ctx = Depends(need('boq.read'))):
    return service.comparison(ctx, ident, other_id)
