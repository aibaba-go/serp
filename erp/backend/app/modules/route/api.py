import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...kernel.context import Ctx, check_scope, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import Execution, Resource, Revision

router = APIRouter(prefix='/route', tags=['route'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class ResourceIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    daily_minutes: Decimal = Field(gt=0, le=1440, max_digits=20, decimal_places=6)
    hourly_rate: Decimal | None = Field(None, ge=0, max_digits=20, decimal_places=6)
    active: bool = True


class ResourceUpdate(ResourceIn):
    version: int = Field(ge=1)


class OperationIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    resource_id: int = Field(gt=0)
    setup_minutes: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    unit_minutes: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)


class RevisionIn(StrictIn):
    operations: list[OperationIn] = Field(default_factory=list, max_length=100)
    note: str | None = Field(None, max_length=1000)


class CreateIn(RevisionIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    product_id: int = Field(gt=0)


class UpdateIn(RevisionIn):
    version: int = Field(ge=1)


class BindIn(StrictIn):
    revision_id: int = Field(gt=0)
    order_version: int = Field(ge=1)


class ReportIn(VersionIn):
    operation_key: str = Field(min_length=1, max_length=60)
    good_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    scrap_qty: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    minutes: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=6)
    rework: bool = False
    reason: str | None = Field(None, max_length=1000)

    @model_validator(mode='after')
    def meaningful_report(self):
        if not (self.good_qty or self.scrap_qty or self.minutes):
            raise ValueError('Report output or time')
        if (self.scrap_qty or self.rework) and not (self.reason or '').strip():
            raise ValueError('Scrap and rework require a reason')
        return self


class ReverseIn(ReasonIn):
    report_id: int = Field(gt=0)


@router.get('/resources')
def resources(q: str | None = None, active: bool | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('route.read'))):
    stmt = scoped(select(Resource), Resource, ctx.user, 'route.read').order_by(Resource.id.desc())
    if q:
        stmt = stmt.where(Resource.code.ilike(like(q)) | Resource.name.ilike(like(q)))
    if active is not None:
        stmt = stmt.where(Resource.active == active)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.resource_out(ctx, row) for row in rows], 'total': total}


@router.post('/resources')
def create_resource(body: ResourceIn, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    if body.hourly_rate is not None:
        ctx.require('field.cost')
    return ctx.idempotent(body.model_dump(), lambda: service.save_resource(ctx, body))


@router.put('/resources/{ident}')
def update_resource(ident: int, body: ResourceUpdate, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    check_scope(ctx.get(Resource, ident), ctx.user, 'route.write')
    ctx.require('field.cost')
    return ctx.idempotent(body.model_dump(), lambda: service.save_resource(ctx, body, ident))


@router.get('/revisions')
def revisions(q: str | None = None, product_id: int | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('route.read'))):
    stmt = scoped(select(Revision), Revision, ctx.user, 'route.read').order_by(Revision.id.desc())
    if q:
        stmt = stmt.where(Revision.code.ilike(like(q)))
    if product_id:
        stmt = stmt.where(Revision.product_id == product_id)
    if status:
        stmt = stmt.where(Revision.status == status)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.revision_out(ctx, row) for row in rows], 'total': total}


@router.post('/revisions')
def create_revision(body: CreateIn, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_revision(ctx, body))


@router.get('/revisions/{ident}')
def get_revision(ident: int, ctx: Ctx = Depends(need('route.read'))):
    return service.revision_out(ctx, service.revision_doc(ctx, ident))


@router.put('/revisions/{ident}')
def update_revision(ident: int, body: UpdateIn, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    service.revision_doc(ctx, ident, 'route.write')
    return ctx.idempotent(body.model_dump(), lambda: service.save_revision(ctx, body, ident))


def revision_action(ctx, ident, body, perm, fn):
    service.revision_doc(ctx, ident, perm)
    return ctx.idempotent(body.model_dump(), lambda: fn(ctx, ident, body))


@router.post('/revisions/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    return revision_action(ctx, ident, body, 'route.write', service.submit)


@router.post('/revisions/{ident}/derive')
def derive(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('route.read', 'route.write'))):
    return revision_action(ctx, ident, body, 'route.write', service.derive)


@router.post('/revisions/{ident}/retire')
def retire(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('route.read', 'route.publish'))):
    return revision_action(ctx, ident, body, 'route.publish', service.retire)


@router.get('/executions')
def executions(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('route.read', 'mfg.read'))):
    rows, total = paginate(ctx.db, scoped(select(Execution), Execution, ctx.user, 'route.read').order_by(Execution.order_id.desc()), limit, offset)
    result = []
    for row in rows:
        service.basis(ctx, row.order_id, 'mfg.read')
        result.append(service.execution_out(ctx, row))
    return {'items': result, 'total': total}


@router.get('/executions/{ident}')
def get_execution(ident: int, ctx: Ctx = Depends(need('route.read', 'mfg.read'))):
    service.basis(ctx, ident, 'mfg.read')
    return service.execution_out(ctx, service.execution_doc(ctx, ident))


@router.post('/executions/{ident}/bind')
def bind(ident: int, body: BindIn, ctx: Ctx = Depends(need('route.read', 'route.write', 'mfg.write'))):
    service.basis(ctx, ident, 'mfg.write')
    return ctx.idempotent(body.model_dump(), lambda: service.bind(ctx, ident, body))


def execution_action(ctx, ident, body, fn):
    service.basis(ctx, ident, 'mfg.execute')
    service.execution_doc(ctx, ident, 'route.execute')
    return ctx.idempotent(body.model_dump(), lambda: fn(ctx, ident, body))


@router.post('/executions/{ident}/report')
def report(ident: int, body: ReportIn, ctx: Ctx = Depends(need('route.read', 'route.execute', 'mfg.execute'))):
    return execution_action(ctx, ident, body, service.report)


@router.post('/executions/{ident}/reverse')
def reverse(ident: int, body: ReverseIn, ctx: Ctx = Depends(need('route.read', 'route.execute', 'mfg.execute'))):
    return execution_action(ctx, ident, body, service.reverse)


@router.get('/load')
def load(start: dt.date, end: dt.date, ctx: Ctx = Depends(need('route.read', 'mfg.read'))):
    return service.load(ctx, start, end)
