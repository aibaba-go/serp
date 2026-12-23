import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from ...kernel import clock
from ...kernel.csvio import csv_response
from ...kernel.services import audit

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH

from ...kernel.context import Ctx, scoped
from ...kernel.query import like, paginate
from . import service
from .models import Bom, Revision
from ...kernel.http import need

router = APIRouter(prefix='/bom', tags=['bom'])


class LineIn(BaseModel):
    key: str = Field(min_length=1, max_length=60)
    product_id: int = Field(gt=0)
    child_revision_id: int | None = Field(None, gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    loss_type: Literal['none', 'addition', 'yield'] = 'none'
    loss_rate: Decimal = Field(Decimal(0), ge=0, le=1, max_digits=8, decimal_places=6)
    fixed_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)

    @model_validator(mode='after')
    def loss_model(self):
        if self.loss_type == 'yield' and self.loss_rate == 0:
            raise ValueError('Yield must be greater than zero')
        if self.loss_type == 'none' and self.loss_rate != 0:
            raise ValueError('No-loss model must have a zero rate')
        if not self.key.strip():
            raise ValueError('Line identity cannot be blank')
        return self


class RevisionIn(BaseModel):
    base_qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    uom_id: int = Field(gt=0)
    note: str | None = Field(None, max_length=2000)
    lines: list[LineIn] = Field(default_factory=list, max_length=500)


class CreateIn(RevisionIn):
    code: str = Field(min_length=1, max_length=60)
    product_id: int = Field(gt=0)


class UpdateIn(RevisionIn):
    version: int = Field(ge=1)


class VersionIn(BaseModel):
    version: int = Field(ge=1)


class ActionIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000)

    @model_validator(mode='after')
    def reason_required(self):
        if not self.reason.strip():
            raise ValueError('A reason is required')
        return self


@router.get('')
def list_revisions(q: str | None = None, product_id: int | None = None, bom_id: int | None = None,
                   status: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                   ctx: Ctx = Depends(need('bom.read'))):
    stmt = scoped(select(Revision).join(Bom, Bom.id == Revision.bom_id), Revision, ctx.user, 'bom.read')
    if q:
        stmt = stmt.where(Bom.code.ilike(like(q)))
    if product_id:
        stmt = stmt.where(Bom.product_id == product_id)
    if bom_id:
        stmt = stmt.where(Bom.id == bom_id)
    if status:
        stmt = stmt.where(Revision.status == status)
    rows, total = paginate(ctx.db, stmt.order_by(Revision.id.desc()), limit, offset)
    return {'items': [service.revision_out(ctx, r) for r in rows], 'total': total}


class ActivityIn(BaseModel):
    q: str = Field('', max_length=100)
    bom_id: int | None = Field(None, gt=0)
    revision_id: int | None = Field(None, gt=0)
    other_id: int | None = Field(None, gt=0)
    status: Literal['', 'draft', 'pending', 'published', 'inactive', 'rejected'] = ''
    start_date: dt.date = Field(default_factory=lambda: clock.today() - dt.timedelta(days=30))
    end_date: dt.date = Field(default_factory=clock.today)
    location_id: int | None = Field(None, gt=0)
    qty: Decimal = Field(Decimal(1), ge=0, max_digits=20, decimal_places=6)
    batches: int = Field(1, ge=1, le=1000000)
    offset: int = Field(0, ge=0)
    activity_offset: int = Field(0, ge=0)
    production_offset: int = Field(0, ge=0)
    risk_offset: int = Field(0, ge=0)

    @model_validator(mode='after')
    def dates_ordered(self):
        if self.end_date < self.start_date:
            raise ValueError('End date must not precede start date')
        return self


@router.get('/activity')
def activity(params: Annotated[ActivityIn, Query()], ctx: Ctx = Depends(need('analytics.read', 'bom.read'))):
    from .dashboard import collect
    return collect(ctx, params)


@router.get('/activity/export')
def activity_export(params: Annotated[ActivityIn, Query()], ctx: Ctx = Depends(need('analytics.read', 'bom.read', 'data.export'))):
    from .dashboard import collect, export_rows
    data = collect(ctx, params, exporting=True)
    audit(ctx, 'BOM', 'activity.export', 'Exported authorized BOM activity details', category='export')
    return csv_response('bom-activity.csv', ['section', 'id', 'code', 'revision', 'status', 'qty', 'unit', 'unit_cost',
        'cost', 'available', 'reference_gap', 'source', 'cutoff', 'completeness'], export_rows(data))


@router.get('/where-used')
def where_used(product_id: int, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
               ctx: Ctx = Depends(need('bom.read'))):
    match = func.jsonb_path_exists(cast(Revision.snapshot, JSONB),
        cast('$.**.lines[*].product.id ? (@ == $product_id)', JSONPATH), func.jsonb_build_object('product_id', product_id))
    stmt = scoped(select(Revision), Revision, ctx.user, 'bom.read').where(
        Revision.status.in_(('published', 'inactive')), match).order_by(Revision.id.desc())
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [{'id': doc.id, 'bom_id': doc.bom_id, 'code': doc.snapshot['code'],
        'product_name': doc.snapshot['product']['name'], 'revision': doc.revision, 'status': doc.status} for doc in rows], 'total': total}


@router.post('')
def create(body: CreateIn, ctx: Ctx = Depends(need('bom.read', 'bom.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_bom(ctx, body))


@router.get('/revisions/{ident}')
def detail(ident: int, ctx: Ctx = Depends(need('bom.read'))):
    return service.revision_out(ctx, service.revision_doc(ctx, ident))


@router.put('/revisions/{ident}')
def update(ident: int, body: UpdateIn, ctx: Ctx = Depends(need('bom.read', 'bom.write'))):
    service.revision_doc(ctx, ident, 'bom.write')
    return ctx.idempotent(body.model_dump(), lambda: service.update_revision(ctx, ident, body))


@router.post('/revisions/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('bom.read', 'bom.write'))):
    service.revision_doc(ctx, ident, 'bom.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_revision(ctx, ident, body.version))


@router.post('/revisions/{ident}/derive')
def derive(ident: int, body: ActionIn, ctx: Ctx = Depends(need('bom.read', 'bom.write'))):
    service.revision_doc(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.derive_revision(ctx, ident, body))


@router.post('/revisions/{ident}/retire')
def retire(ident: int, body: ActionIn, ctx: Ctx = Depends(need('bom.read', 'bom.publish'))):
    service.revision_doc(ctx, ident, 'bom.publish')
    return ctx.idempotent(body.model_dump(), lambda: service.retire_revision(ctx, ident, body))


@router.get('/revisions/{ident}/expand')
def expansion(ident: int, qty: Decimal = Query(Decimal(1), ge=0, max_digits=20, decimal_places=6),
              batches: int = Query(1, ge=1, le=1000000), ctx: Ctx = Depends(need('bom.read'))):
    return service.expansion(ctx, ident, qty, batches)


@router.get('/revisions/{ident}/compare')
def compare(ident: int, other_id: int, ctx: Ctx = Depends(need('bom.read'))):
    return service.comparison(ctx, ident, other_id)
