import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from ...kernel import approvals
from ...kernel.context import Ctx, check_scope, check_version, scoped
from ...kernel.csvio import csv_response
from ...kernel.errors import DomainError, InvalidState
from ...kernel.http import need
from ...kernel.query import like, paginate
from ...kernel.services import audit
from . import service
from .models import Contract, Delivery, Sale, SalesReturn

router = APIRouter(prefix='/trade', tags=['trade'])


class SaleLineIn(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    tax_id: int | None = None


class SaleIn(BaseModel):
    kind: Literal['quote', 'order']
    partner_id: int
    currency_code: str = Field(min_length=3, max_length=3)
    location_id: int | None = None
    contract_id: int | None = None
    customer_reference: str | None = Field(None, max_length=80)
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    delivery_date: dt.date | None = None
    note: str | None = Field(None, max_length=2000)
    lines: list[SaleLineIn] = Field(min_length=1, max_length=500)
    version: int | None = None


class ActionIn(BaseModel):
    version: int = Field(ge=1)


class ReasonIn(ActionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.get('/sales')
def sales(kind: Literal['quote', 'order'] | None = None, status: str | None = None, q: str | None = None,
          limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('trade.read'))):
    stmt = scoped(select(Sale), Sale, ctx.user, 'trade.read').order_by(Sale.id.desc())
    if kind:
        stmt = stmt.where(Sale.kind == kind)
    if status:
        stmt = stmt.where(Sale.status == status)
    if q:
        stmt = stmt.where(Sale.number.ilike(like(q)) | Sale.partner_name.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.sale_out(ctx, r) for r in rows], 'total': total}


@router.get('/sales/export')
def export_sales(ctx: Ctx = Depends(need('trade.read', 'data.export'))):
    rows = ctx.db.execute(scoped(select(Sale), Sale, ctx.user, 'trade.read').order_by(Sale.number)).scalars().all()
    cols = ['number', 'kind', 'partner_name', 'status', 'currency_code', 'delivery_date']
    if ctx.user.has('field.sales_price'):
        cols += ['net_amount', 'tax_amount', 'gross_amount']
    audit(ctx, 'TRADE', 'sale.export', f'Exported {len(rows)} sales documents', category='export')
    return csv_response('sales.csv', cols, ([getattr(row, col) for col in cols] for row in rows))


@router.get('/sales/{ident}')
def get_sale(ident: int, ctx: Ctx = Depends(need('trade.read'))):
    return service.sale_out(ctx, service.sale_doc(ctx, ident, 'trade.read'))


@router.post('/sales')
def create_sale(body: SaleIn, ctx: Ctx = Depends(need('trade.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_sale(ctx, body))


@router.put('/sales/{ident}')
def update_sale(ident: int, body: SaleIn, ctx: Ctx = Depends(need('trade.write'))):
    if body.version is None:
        raise DomainError('version_required', 'A record version is required', field='version')
    return service.save_sale(ctx, body, service.sale_doc(ctx, ident, 'trade.write', lock=True))


@router.post('/sales/{ident}/submit')
def submit_sale(ident: int, body: ActionIn, ctx: Ctx = Depends(need('trade.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.submit_sale(ctx, ident, body.version))


@router.post('/sales/{ident}/convert')
def convert_quote(ident: int, body: ActionIn, ctx: Ctx = Depends(need('trade.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.convert_quote(ctx, ident, body.version))


@router.post('/sales/{ident}/cancel-remaining')
def cancel_remaining(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('trade.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.cancel_remaining(ctx, ident, body.version, body.reason))


@router.post('/sales/{ident}/cancel')
def cancel_sale(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('trade.write'))):
    def run():
        doc = service.sale_doc(ctx, ident, 'trade.write', lock=True)
        if doc.status not in ('draft', 'pending', 'rejected'):
            raise InvalidState('Only unconfirmed documents may be cancelled; cancel the remaining balance instead')
        check_version(doc, body.version)
        approvals.cancel_pending(ctx, 'trade.sale', ident, body.reason)
        doc.status = 'cancelled'
        audit(ctx, 'TRADE', 'sale.cancel', doc.number, entity='trade.sale', entity_id=ident, detail={'reason': body.reason})
        return service.sale_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


@router.post('/sales/{ident}/reserve')
def reserve_sale(ident: int, body: ActionIn, ctx: Ctx = Depends(need('trade.write'))):
    def run():
        doc = service.sale_doc(ctx, ident, 'trade.write', lock=True)
        if doc.kind != 'order' or doc.status not in ('confirmed', 'partial'):
            raise InvalidState('Only open confirmed orders may reserve stock')
        check_version(doc, body.version)
        service.reserve_remaining(ctx, doc, service.sale_lines(ctx.db, ident))
        audit(ctx, 'TRADE', 'sale.reserve', doc.number, entity='trade.sale', entity_id=ident)
        return service.sale_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


class DeliveryLineIn(BaseModel):
    order_line_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, max_length=60)


class DeliveryIn(ActionIn):
    location_id: int
    note: str | None = Field(None, max_length=2000)
    lines: list[DeliveryLineIn] = Field(min_length=1, max_length=500)


@router.post('/sales/{ident}/deliveries')
def deliver(ident: int, body: DeliveryIn, ctx: Ctx = Depends(need('trade.deliver'))):
    return ctx.idempotent(body.model_dump(), lambda: service.deliver(ctx, ident, body))


@router.get('/deliveries')
def deliveries(sale_id: int | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
               ctx: Ctx = Depends(need('trade.read'))):
    stmt = scoped(select(Delivery), Delivery, ctx.user, 'trade.read').order_by(Delivery.id.desc())
    if sale_id:
        stmt = stmt.where(Delivery.sale_id == sale_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.delivery_out(ctx, r) for r in rows], 'total': total}


@router.get('/deliveries/{ident}')
def get_delivery(ident: int, ctx: Ctx = Depends(need('trade.read'))):
    doc = ctx.get(Delivery, ident)
    check_scope(doc, ctx.user, 'trade.read')
    return service.delivery_out(ctx, doc)


class ReturnLineIn(BaseModel):
    delivery_line_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class ReturnIn(BaseModel):
    disposition: Literal['replace', 'close']
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=500)


@router.post('/deliveries/{ident}/returns')
def return_delivery(ident: int, body: ReturnIn, ctx: Ctx = Depends(need('trade.deliver'))):
    return ctx.idempotent(body.model_dump(), lambda: service.return_delivery(ctx, ident, body))


@router.get('/returns')
def returns(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('trade.read'))):
    stmt = scoped(select(SalesReturn), SalesReturn, ctx.user, 'trade.read').order_by(SalesReturn.id.desc())
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.return_out(ctx, r) for r in rows], 'total': total}


class ContractIn(BaseModel):
    kind: Literal['sales', 'purchase']
    partner_id: int
    title: str = Field(min_length=1, max_length=200)
    currency_code: str = Field(min_length=3, max_length=3)
    payment_terms_days: int = Field(30, ge=0, le=365)
    terms: str | None = Field(None, max_length=10000)
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    version: int | None = None


@router.get('/contracts')
def contracts(kind: Literal['sales', 'purchase'] | None = None, partner_id: int | None = None,
              limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('trade.read'))):
    stmt = scoped(select(Contract), Contract, ctx.user, 'trade.read').order_by(Contract.id.desc())
    if kind:
        stmt = stmt.where(Contract.kind == kind)
    if partner_id:
        stmt = stmt.where(Contract.partner_id == partner_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.contract_out(ctx, r) for r in rows], 'total': total}


@router.get('/contracts/{ident}')
def get_contract(ident: int, ctx: Ctx = Depends(need('trade.read'))):
    doc = ctx.get(Contract, ident)
    check_scope(doc, ctx.user, 'trade.read')
    return service.contract_out(ctx, doc)


@router.post('/contracts')
def create_contract(body: ContractIn, ctx: Ctx = Depends(need('trade.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_contract(ctx, body))


@router.put('/contracts/{ident}')
def update_contract(ident: int, body: ContractIn, ctx: Ctx = Depends(need('trade.write'))):
    if body.version is None:
        raise DomainError('version_required', 'A record version is required', field='version')
    doc = ctx.get(Contract, ident, lock=True)
    check_scope(doc, ctx.user, 'trade.write')
    return service.save_contract(ctx, body, doc)


@router.post('/contracts/{ident}/submit')
def submit_contract(ident: int, body: ActionIn, ctx: Ctx = Depends(need('trade.write'))):
    def run():
        doc = ctx.get(Contract, ident, lock=True)
        check_scope(doc, ctx.user, 'trade.write')
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Only draft or rejected contracts may be submitted')
        check_version(doc, body.version)
        doc.status = 'pending'
        approvals.submit(ctx, 'trade.contract', ident, doc.number, doc.title, Decimal('0'), doc.currency_code, doc.department_id)
        return service.contract_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


@router.post('/contracts/{ident}/cancel')
def cancel_contract(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('trade.write'))):
    def run():
        doc = ctx.get(Contract, ident, lock=True)
        check_scope(doc, ctx.user, 'trade.write')
        if doc.status == 'cancelled':
            raise InvalidState('Contract is already cancelled')
        check_version(doc, body.version)
        approvals.cancel_pending(ctx, 'trade.contract', ident, body.reason)
        doc.status = 'cancelled'
        audit(ctx, 'TRADE', 'contract.cancel', doc.number, entity='trade.contract', entity_id=ident, detail={'reason': body.reason})
        return service.contract_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)
