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
from .models import Task

router = APIRouter(prefix='/subcon', tags=['subcon'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class MaterialIn(StrictIn):
    product_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    ownership: Literal['company', 'supplier']


class TaskIn(StrictIn):
    partner_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    location_id: int = Field(gt=0)
    due_date: dt.date
    purchase_order_id: int = Field(gt=0)
    purchase_order_line_id: int = Field(gt=0)
    service_qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    reference: str = Field(min_length=1, max_length=200, pattern=r'\S')
    note: str | None = Field(None, max_length=2000)
    materials: list[MaterialIn] = Field(min_length=1, max_length=200)


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class ReasonIn(VersionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class SendIn(VersionIn):
    material_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, min_length=1, max_length=60, pattern=r'\S')


class LossIn(SendIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class ReturnIn(ReasonIn):
    send_id: int = Field(gt=0)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class ConsumptionIn(StrictIn):
    material_id: int = Field(gt=0)
    qty: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, min_length=1, max_length=60, pattern=r'\S')


class ReceiptIn(ReasonIn):
    purchase_version: int = Field(ge=1)
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    to_location_id: int | None = Field(None, gt=0)
    lot_code: str | None = Field(None, min_length=1, max_length=60, pattern=r'\S')
    consumption: list[ConsumptionIn] = Field(min_length=1, max_length=200)


@router.get('/tasks')
def tasks(status: str | None = None, q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
          ctx: Ctx = Depends(need('subcon.read'))):
    stmt = scoped(select(Task), Task, ctx.user, 'subcon.read').order_by(Task.id.desc())
    if status:
        stmt = stmt.where(Task.status == status)
    if q:
        stmt = stmt.where(Task.number.ilike(like(q)) | Task.partner_name.ilike(like(q)) | Task.reference.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.task_out(ctx, row) for row in rows], 'total': total}


@router.get('/tasks/{ident}')
def get_task(ident: int, ctx: Ctx = Depends(need('subcon.read'))):
    return service.task_out(ctx, service.task_doc(ctx, ident))


@router.post('/tasks')
def create_task(body: TaskIn, ctx: Ctx = Depends(need('subcon.write', 'stock.read', 'stock.write', 'purchase.read', 'field.quote'))):
    service.create_preflight(ctx, body)
    return service.mask_task(ctx, ctx.idempotent(body.model_dump(), lambda: service.create_task(ctx, body)))


def perform(ctx, ident, body, perm, action):
    service.task_doc(ctx, ident, perm)
    return service.mask_task(ctx, ctx.idempotent(body.model_dump(), lambda: action(ctx, ident, body)))


@router.post('/tasks/{ident}/submit')
def submit(ident: int, body: VersionIn, ctx: Ctx = Depends(need('subcon.write', 'purchase.read', 'field.quote'))):
    service.fee_preflight(ctx, service.task_doc(ctx, ident, 'subcon.write'))
    return perform(ctx, ident, body, 'subcon.write', service.submit)


@router.post('/tasks/{ident}/send')
def send(ident: int, body: SendIn, ctx: Ctx = Depends(need('subcon.execute', 'stock.write'))):
    return perform(ctx, ident, body, 'subcon.execute', service.send)


@router.post('/tasks/{ident}/return-material')
def return_material(ident: int, body: ReturnIn, ctx: Ctx = Depends(need('subcon.execute', 'stock.write'))):
    return perform(ctx, ident, body, 'subcon.execute', service.return_material)


@router.post('/tasks/{ident}/loss')
def loss(ident: int, body: LossIn, ctx: Ctx = Depends(need('subcon.execute', 'stock.write', 'subcon.approve'))):
    return perform(ctx, ident, body, 'subcon.execute', service.loss)


@router.post('/tasks/{ident}/receive')
def receive(ident: int, body: ReceiptIn, ctx: Ctx = Depends(need('subcon.execute', 'stock.write', 'purchase.receive', 'field.quote'))):
    service.fee_preflight(ctx, service.task_doc(ctx, ident, 'subcon.execute'), perm='purchase.receive')
    return perform(ctx, ident, body, 'subcon.execute', service.receive)


@router.post('/tasks/{ident}/close')
def close(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('subcon.execute'))):
    return perform(ctx, ident, body, 'subcon.execute', service.close)


@router.post('/tasks/{ident}/cancel')
def cancel(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('subcon.write'))):
    return perform(ctx, ident, body, 'subcon.write', service.cancel)
