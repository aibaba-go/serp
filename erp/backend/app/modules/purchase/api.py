import datetime as dt
from decimal import Decimal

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
from .models import Order, OrderLine, PurchaseReturn, Receipt, Revision

router = APIRouter(prefix='/purchase', tags=['purchase'])


class LineIn(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    tax_id: int | None = None


class OrderIn(BaseModel):
    partner_id: int
    currency_code: str = Field(min_length=3, max_length=3)
    exchange_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=10)
    contract_id: int | None = None
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    requested_date: dt.date | None = None
    supplier_reference: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=2000)
    lines: list[LineIn] = Field(min_length=1, max_length=500)
    version: int | None = None


class ActionIn(BaseModel):
    version: int = Field(ge=1)


class ReasonIn(ActionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.get('/orders')
def orders(status: str | None = None, q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
           ctx: Ctx = Depends(need('purchase.read'))):
    stmt = scoped(select(Order), Order, ctx.user, 'purchase.read').order_by(Order.id.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        stmt = stmt.where(Order.number.ilike(like(q)) | Order.partner_name.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.order_out(ctx, r) for r in rows], 'total': total}


@router.get('/orders/export')
def export_orders(ctx: Ctx = Depends(need('purchase.read', 'data.export'))):
    rows = ctx.db.execute(scoped(select(Order), Order, ctx.user, 'purchase.read').order_by(Order.number)).scalars().all()
    cols = ['number', 'partner_name', 'status', 'currency_code', 'requested_date']
    if ctx.user.has('field.quote'):
        cols += ['net_amount', 'tax_amount', 'gross_amount']
    audit(ctx, 'PURCHASE', 'order.export', f'Exported {len(rows)} purchase orders', category='export')
    return csv_response('purchase-orders.csv', cols, ([getattr(r, c) for c in cols] for r in rows))


@router.get('/orders/{ident}')
def get_order(ident: int, ctx: Ctx = Depends(need('purchase.read'))):
    return service.order_out(ctx, service.order_doc(ctx, ident, 'purchase.read'))


@router.post('/orders')
def create_order(body: OrderIn, ctx: Ctx = Depends(need('purchase.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.save_order(ctx, body))


@router.put('/orders/{ident}')
def update_order(ident: int, body: OrderIn, ctx: Ctx = Depends(need('purchase.write'))):
    if body.version is None:
        raise DomainError('version_required', 'A record version is required', field='version')
    return service.save_order(ctx, body, service.order_doc(ctx, ident, 'purchase.write', lock=True))


@router.post('/orders/{ident}/submit')
def submit_order(ident: int, body: ActionIn, ctx: Ctx = Depends(need('purchase.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.submit_order(ctx, ident, body.version))


@router.post('/orders/{ident}/close-balance')
def close_balance(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('purchase.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.close_balance(ctx, ident, body.version, body.reason))


@router.post('/orders/{ident}/cancel')
def cancel_order(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('purchase.write'))):
    def run():
        doc = service.order_doc(ctx, ident, 'purchase.write', lock=True)
        if doc.status not in ('draft', 'pending', 'rejected') or any(r.received_qty for r in service.order_lines(ctx.db, ident)):
            raise InvalidState('Orders with confirmed receipts must close their remaining balance instead')
        check_version(doc, body.version)
        approvals.cancel_pending(ctx, 'purchase.order', ident, body.reason)
        doc.status = 'cancelled'
        audit(ctx, 'PURCHASE', 'order.cancel', doc.number, entity='purchase.order', entity_id=ident, detail={'reason': body.reason})
        return service.order_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


class ReceiptLineIn(BaseModel):
    order_line_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    lot_code: str | None = Field(None, max_length=60)


class ReceiptIn(ActionIn):
    location_id: int
    note: str | None = Field(None, max_length=2000)
    lines: list[ReceiptLineIn] = Field(min_length=1, max_length=500)


@router.post('/orders/{ident}/receipts')
def receive(ident: int, body: ReceiptIn, ctx: Ctx = Depends(need('purchase.receive'))):
    return ctx.idempotent(body.model_dump(), lambda: service.receive(ctx, ident, body))


@router.get('/receipts')
def receipts(order_id: int | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
             ctx: Ctx = Depends(need('purchase.read'))):
    stmt = scoped(select(Receipt), Receipt, ctx.user, 'purchase.read').order_by(Receipt.id.desc())
    if order_id:
        stmt = stmt.where(Receipt.order_id == order_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.receipt_out(ctx, r) for r in rows], 'total': total}


@router.get('/receipts/{ident}')
def get_receipt(ident: int, ctx: Ctx = Depends(need('purchase.read'))):
    doc = ctx.get(Receipt, ident)
    check_scope(doc, ctx.user, 'purchase.read')
    return service.receipt_out(ctx, doc)


class ReturnLineIn(BaseModel):
    receipt_line_id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)


class ReturnIn(BaseModel):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=500)


@router.post('/receipts/{ident}/returns')
def return_receipt(ident: int, body: ReturnIn, ctx: Ctx = Depends(need('purchase.receive'))):
    return ctx.idempotent(body.model_dump(), lambda: service.return_receipt(ctx, ident, body))


@router.get('/returns')
def returns(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('purchase.read'))):
    stmt = scoped(select(PurchaseReturn), PurchaseReturn, ctx.user, 'purchase.read').order_by(PurchaseReturn.id.desc())
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.return_out(ctx, r) for r in rows], 'total': total}


class PromiseLineIn(BaseModel):
    id: int
    supplier_confirmed_date: dt.date


class PromiseIn(ReasonIn):
    lines: list[PromiseLineIn] = Field(min_length=1, max_length=500)


@router.post('/orders/{ident}/supplier-confirmation')
def confirm_supplier(ident: int, body: PromiseIn, ctx: Ctx = Depends(need('purchase.write'))):
    def run():
        doc = service.order_doc(ctx, ident, 'purchase.write', lock=True)
        if doc.status not in ('confirmed', 'partial'):
            raise InvalidState('Only open confirmed orders can update supplier promises')
        check_version(doc, body.version)
        rows = {r.id: r for r in service.order_lines(ctx.db, ident)}
        if len(body.lines) != len({r.id for r in body.lines}) or any(r.id not in rows for r in body.lines):
            raise DomainError('invalid_lines', 'Supplier confirmation lines must belong to this order and be unique')
        for item in body.lines:
            rows[item.id].supplier_confirmed_date = item.supplier_confirmed_date
        audit(ctx, 'PURCHASE', 'supplier.confirmation', doc.number, entity='purchase.order', entity_id=ident,
              detail={'reason': body.reason, 'lines': [r.model_dump(mode='json') for r in body.lines]})
        return service.order_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


class RevisionLineIn(BaseModel):
    id: int
    qty: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)


class RevisionIn(ReasonIn):
    requested_date: dt.date | None = None
    lines: list[RevisionLineIn] = Field(min_length=1, max_length=500)


@router.post('/orders/{ident}/revise')
def revise(ident: int, body: RevisionIn, ctx: Ctx = Depends(need('purchase.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.revise(ctx, ident, body))


@router.get('/orders/{ident}/revisions')
def revisions(ident: int, ctx: Ctx = Depends(need('purchase.read', 'field.quote'))):
    service.order_doc(ctx, ident, 'purchase.read')
    rows = ctx.db.execute(select(Revision).where(Revision.order_id == ident).order_by(Revision.revision)).scalars()
    return {'items': [{'revision': r.revision, 'reason': r.reason, 'snapshot': r.snapshot} for r in rows]}
