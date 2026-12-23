from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import Disposition, Inspection, Standard

router = APIRouter(prefix='/quality', tags=['quality'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CheckIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    minimum: Decimal | None = Field(None, max_digits=20, decimal_places=6)
    maximum: Decimal | None = Field(None, max_digits=20, decimal_places=6)


class StandardIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    checks: list[CheckIn] = Field(min_length=1, max_length=100)


class ReviewIn(StrictIn):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


@router.get('/standards')
def standards(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('quality.read'))):
    stmt = scoped(select(Standard), Standard, ctx.user, 'quality.read')
    if q:
        stmt = stmt.where(Standard.code.ilike(like(q)) | Standard.name.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt.order_by(Standard.id.desc()), limit, offset)
    return {'items': [service.standard_out(row) for row in rows], 'total': total}


@router.get('/standards/{ident}')
def standard(ident: int, ctx: Ctx = Depends(need('quality.read'))):
    return service.standard_out(service.standard_doc(ctx, ident))


@router.post('/standards')
def create_standard(body: StandardIn, ctx: Ctx = Depends(need('quality.read', 'quality.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_standard(ctx, body))


@router.post('/standards/{ident}/publish')
def publish_standard(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('quality.read', 'quality.approve'))):
    service.standard_doc(ctx, ident, 'quality.approve')
    return ctx.idempotent(body.model_dump(), lambda: service.publish_standard(ctx, ident, body))


class SampleIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    value: Decimal = Field(max_digits=20, decimal_places=6)


class InspectionIn(StrictIn):
    standard_id: int = Field(gt=0)
    source_move_id: int | None = Field(None, gt=0)
    product_id: int | None = Field(None, gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    samples: list[SampleIn] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


class ActionIn(StrictIn):
    version: int = Field(ge=1)


class DispositionIn(StrictIn):
    kind: Literal['release', 'concession', 'return', 'scrap', 'rework']
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    to_location_id: int | None = Field(None, gt=0)
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


@router.get('/inspections')
def inspections(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('quality.read'))):
    stmt = scoped(select(Inspection), Inspection, ctx.user, 'quality.read')
    if q:
        stmt = stmt.where(Inspection.number.ilike(like(q)) | Inspection.reason.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt.order_by(Inspection.id.desc()), limit, offset)
    return {'items': [service.inspection_out(ctx, row) for row in rows], 'total': total}


@router.get('/inspections/{ident}')
def inspection(ident: int, ctx: Ctx = Depends(need('quality.read'))):
    return service.inspection_out(ctx, service.inspection_doc(ctx, ident))


@router.post('/inspections')
def create_inspection(body: InspectionIn, ctx: Ctx = Depends(need('quality.read', 'quality.write'))):
    service.inspection_preflight(ctx, body)
    return ctx.idempotent(body.model_dump(), lambda: service.create_inspection(ctx, body))


@router.post('/inspections/{ident}/submit')
def submit_inspection(ident: int, body: ActionIn, ctx: Ctx = Depends(need('quality.read', 'quality.write'))):
    service.inspection_doc(ctx, ident, 'quality.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_inspection(ctx, ident, body))


@router.post('/inspections/{ident}/approve')
def approve_inspection(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('quality.read', 'quality.approve'))):
    service.inspection_doc(ctx, ident, 'quality.approve')
    return ctx.idempotent(body.model_dump(), lambda: service.approve_inspection(ctx, ident, body))


@router.post('/inspections/{ident}/reject')
def reject_inspection(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('quality.read', 'quality.approve'))):
    service.inspection_doc(ctx, ident, 'quality.approve')
    return ctx.idempotent(body.model_dump(), lambda: service.reject_inspection(ctx, ident, body))


@router.get('/inspections/{ident}/dispositions')
def dispositions(ident: int, ctx: Ctx = Depends(need('quality.read'))):
    service.inspection_doc(ctx, ident)
    rows = ctx.db.execute(scoped(select(Disposition), Disposition, ctx.user, 'quality.read')
        .where(Disposition.inspection_id == ident).order_by(Disposition.id)).scalars()
    return {'items': [service.disposition_out(row) for row in rows]}


@router.post('/inspections/{ident}/dispositions')
def create_disposition(ident: int, body: DispositionIn, ctx: Ctx = Depends(need('quality.read', 'quality.write'))):
    if body.kind == 'concession':
        ctx.require('quality.concession')
        service.inspection_doc(ctx, ident, 'quality.concession')
    service.inspection_doc(ctx, ident, 'quality.write')
    return ctx.idempotent(body.model_dump(), lambda: service.create_disposition(ctx, ident, body))


@router.get('/dispositions/{ident}')
def disposition(ident: int, ctx: Ctx = Depends(need('quality.read'))):
    return service.disposition_out(service.disposition_doc(ctx, ident))


@router.post('/dispositions/{ident}/submit')
def submit_disposition(ident: int, body: ActionIn, ctx: Ctx = Depends(need('quality.read', 'quality.write'))):
    row = service.disposition_doc(ctx, ident, 'quality.write')
    if row.kind == 'concession':
        ctx.require('quality.concession')
        service.disposition_doc(ctx, ident, 'quality.concession')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_disposition(ctx, ident, body))
