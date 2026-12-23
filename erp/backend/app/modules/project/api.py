import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...kernel.context import Ctx, scoped
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .models import Measurement, Project

router = APIRouter(prefix='/project', tags=['project'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class MaterialIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    product_id: int = Field(gt=0)
    location_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    due_date: dt.date
    business_key: str | None = Field(None, min_length=1, max_length=100, pattern=r'\S')


class TaskIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    materials: list[MaterialIn] = Field(default_factory=list, max_length=1000)

    @model_validator(mode='after')
    def dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError('Task end date must not precede start date')
        return self


class ProjectIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    boq_revision_id: int = Field(gt=0)
    contract_id: int = Field(gt=0)
    tasks: list[TaskIn] = Field(min_length=1, max_length=500)
    retention_percent: Decimal = Field(Decimal(0), ge=0, le=100, max_digits=8, decimal_places=4)
    advance_recovery_percent: Decimal = Field(Decimal(0), ge=0, le=100, max_digits=8, decimal_places=4)
    advance_cap_amount: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=4)
    tax_id: int | None = Field(None, gt=0)
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode='after')
    def rates(self):
        if self.retention_percent + self.advance_recovery_percent > 100:
            raise ValueError('Retention and advance recovery percentages cannot exceed 100 in total')
        return self


class UpdateIn(StrictIn):
    version: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    tasks: list[TaskIn] = Field(min_length=1, max_length=500)
    note: str | None = Field(None, max_length=2000)


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ClaimLineIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    declared_qty: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    mode: Literal['incremental', 'cumulative'] = 'incremental'


class ClaimIn(StrictIn):
    period: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    location: str = Field(min_length=1, max_length=200, pattern=r'\S')
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')
    lines: list[ClaimLineIn] = Field(min_length=1, max_length=500)
    deduction_amount: Decimal = Field(Decimal(0), ge=0, max_digits=20, decimal_places=4)
    correction_of_id: int | None = Field(None, gt=0)


class RecognizedIn(StrictIn):
    key: str = Field(min_length=1, max_length=60, pattern=r'\S')
    recognized_qty: Decimal = Field(ge=0, max_digits=20, decimal_places=6)


class ReviewIn(VersionIn):
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')
    lines: list[RecognizedIn] = Field(min_length=1, max_length=500)


class RejectIn(VersionIn):
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


@router.get('/projects')
def projects(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('project.read'))):
    stmt = scoped(select(Project), Project, ctx.user, 'project.read')
    if q:
        stmt = stmt.where(Project.code.ilike(like(q)) | Project.title.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt.order_by(Project.id.desc()), limit, offset)
    return {'items': [service.project_out(ctx, row) for row in rows], 'total': total}


@router.post('/projects')
def create(body: ProjectIn, ctx: Ctx = Depends(need('project.read', 'project.write', 'field.cost'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create(ctx, body))


@router.get('/projects/{ident}')
def detail(ident: int, ctx: Ctx = Depends(need('project.read'))):
    return service.project_out(ctx, service.project_doc(ctx, ident))


@router.put('/projects/{ident}')
def update(ident: int, body: UpdateIn, ctx: Ctx = Depends(need('project.read', 'project.write', 'field.cost'))):
    service.project_doc(ctx, ident, 'project.write')
    return ctx.idempotent(body.model_dump(), lambda: service.update(ctx, ident, body))


@router.post('/projects/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('project.read', 'project.write', 'field.cost'))):
    service.project_doc(ctx, ident, 'project.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit(ctx, ident, body))


@router.get('/projects/{ident}/measurements')
def measurements(ident: int, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('project.read'))):
    service.project_doc(ctx, ident)
    stmt = scoped(select(Measurement), Measurement, ctx.user, 'project.read').where(Measurement.project_id == ident)
    rows, total = paginate(ctx.db, stmt.order_by(Measurement.id.desc()), limit, offset)
    return {'items': [service.measurement_out(ctx, row) for row in rows], 'total': total}


@router.post('/projects/{ident}/measurements')
def create_measurement(ident: int, body: ClaimIn, ctx: Ctx = Depends(need('project.read', 'project.write', 'field.cost'))):
    service.project_doc(ctx, ident, 'project.write')
    return ctx.idempotent(body.model_dump(), lambda: service.create_measurement(ctx, ident, body))


@router.get('/measurements/{ident}')
def measurement(ident: int, ctx: Ctx = Depends(need('project.read'))):
    return service.measurement_out(ctx, service.measurement_doc(ctx, ident))


@router.post('/measurements/{ident}/submit')
def submit_measurement(ident: int, body: VersionIn, ctx: Ctx = Depends(need('project.read', 'project.write', 'field.cost'))):
    service.measurement_doc(ctx, ident, 'project.write')
    return ctx.idempotent(body.model_dump(), lambda: service.submit_measurement(ctx, ident, body))


@router.post('/measurements/{ident}/approve')
def approve_measurement(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('project.read', 'project.approve', 'field.cost'))):
    service.measurement_doc(ctx, ident, 'project.approve')
    return ctx.idempotent(body.model_dump(), lambda: service.approve_measurement(ctx, ident, body))


@router.post('/measurements/{ident}/reject')
def reject_measurement(ident: int, body: RejectIn, ctx: Ctx = Depends(need('project.read', 'project.approve'))):
    service.measurement_doc(ctx, ident, 'project.approve')
    return ctx.idempotent(body.model_dump(), lambda: service.reject_measurement(ctx, ident, body))
