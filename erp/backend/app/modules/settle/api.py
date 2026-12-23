import datetime as dt
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from ...kernel import approvals
from ...kernel.context import Ctx, check_scope, check_version, scoped
from ...kernel.errors import InvalidState
from ...kernel.http import need
from ...kernel.query import paginate
from ...kernel.services import audit
from . import service
from .models import Allocation, Debt, Payment, Settlement, SettlementLine, Source, SourceLine

router = APIRouter(prefix='/settle', tags=['settle'])


class ActionIn(BaseModel):
    version: int = Field(ge=1)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')
    reversed_date: dt.date | None = None


class DocumentIn(BaseModel):
    source_line_ids: list[int] = Field(min_length=1, max_length=500)
    due_date: dt.date | None = None
    invoice_number: str | None = Field(None, min_length=1, max_length=80, pattern=r'\S')
    invoice_date: dt.date | None = None
    note: str | None = Field(None, max_length=2000)


class PaymentIn(BaseModel):
    side: Literal['AR', 'AP']
    kind: Literal['payment', 'advance', 'deposit', 'refund'] = 'payment'
    partner_id: int
    currency_code: str = Field(min_length=3, max_length=3)
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    reference: str = Field(min_length=1, max_length=80, pattern=r'\S')
    paid_date: dt.date
    refund_of_id: int | None = None
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class AllocationIn(BaseModel):
    debt_id: int
    payment_id: int | None = None
    credit_id: int | None = None
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    allocated_date: dt.date
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class ManualIn(BaseModel):
    side: Literal['AR', 'AP']
    partner_id: int
    currency_code: str = Field(min_length=3, max_length=3)
    amount: Decimal = Field(max_digits=20, decimal_places=4)
    origin_type: str = Field(pattern=r'^external\.[a-z0-9_.]{2,70}$', max_length=80)
    origin_id: int = Field(ge=1)
    reference: str = Field(min_length=1, max_length=80, pattern=r'\S')
    posted_date: dt.date
    due_date: dt.date
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


class AdjustmentIn(BaseModel):
    amount: Decimal = Field(max_digits=20, decimal_places=4)
    origin_id: int = Field(ge=1)
    reference: str = Field(min_length=1, max_length=80, pattern=r'\S')
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.post('/manual')
def manual(body: ManualIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_manual(ctx, body))


@router.post('/documents/{ident}/adjustments')
def adjustment(ident: int, body: AdjustmentIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_adjustment(ctx, ident, body))


class InvoiceLineIn(BaseModel):
    source_line_id: int
    qty: Decimal = Field(max_digits=20, decimal_places=6)
    unit_price: Decimal = Field(ge=0, max_digits=20, decimal_places=6)
    tax_rate: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=4)


class InvoiceIn(ActionIn):
    number: str = Field(min_length=1, max_length=80, pattern=r'\S')
    date: dt.date
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=500)


@router.put('/documents/{ident}/invoice')
def save_invoice(ident: int, body: InvoiceIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return service.save_invoice(ctx, ident, body)


@router.get('/aging')
def aging(as_of: dt.date | None = None, side: Literal['AR', 'AP'] | None = None, partner_id: int | None = None, settlement_id: int | None = None,
          ctx: Ctx = Depends(need('settle.read', 'field.payment'))):
    from ...kernel import clock
    return service.aging(ctx, as_of or clock.today(), side, partner_id, settlement_id)


@router.get('/sources')
def sources(side: Literal['AR', 'AP'] | None = None, partner_id: int | None = None, source_type: str | None = None, source_id: int | None = None,
            limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('settle.read'))):
    stmt = scoped(select(Source), Source, ctx.user, 'settle.read').order_by(Source.id.desc())
    for name, value in [('side', side), ('partner_id', partner_id), ('source_type', source_type), ('source_id', source_id)]:
        if value is not None:
            stmt = stmt.where(getattr(Source, name) == value)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.source_out(ctx, r) for r in rows], 'total': total}


@router.get('/documents')
def documents(status: str | None = None, side: Literal['AR', 'AP'] | None = None, partner_id: int | None = None,
              limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('settle.read'))):
    stmt = scoped(select(Settlement), Settlement, ctx.user, 'settle.read').order_by(Settlement.id.desc())
    for name, value in [('status', status), ('side', side), ('partner_id', partner_id)]:
        if value is not None:
            stmt = stmt.where(getattr(Settlement, name) == value)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.settlement_out(ctx, r) for r in rows], 'total': total}


@router.get('/documents/{ident}')
def document(ident: int, ctx: Ctx = Depends(need('settle.read'))):
    return service.settlement_out(ctx, service.settlement_doc(ctx, ident))


@router.post('/documents')
def create_document(body: DocumentIn, ctx: Ctx = Depends(need('settle.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_settlement(ctx, body))


@router.post('/documents/{ident}/submit')
def submit_document(ident: int, body: ActionIn, ctx: Ctx = Depends(need('settle.write'))):
    return ctx.idempotent(body.model_dump(), lambda: service.submit_settlement(ctx, ident, body.version))


class CancelIn(ActionIn):
    reason: str = Field(min_length=1, max_length=1000, pattern=r'\S')


@router.post('/documents/{ident}/cancel')
def cancel_document(ident: int, body: CancelIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    def run():
        doc = service.settlement_doc(ctx, ident, 'settle.write', lock=True)
        if doc.status == 'confirmed' or doc.status == 'cancelled':
            raise InvalidState('Confirmed settlements require linked adjustments, not cancellation')
        check_version(doc, body.version)
        approvals.cancel_pending(ctx, 'settle.document', ident, body.reason)
        approvals.cancel_pending(ctx, 'settle.variance', ident, body.reason)
        doc.status = 'cancelled'
        audit(ctx, 'SETTLE', 'document.cancel', doc.number, entity='settle.document', entity_id=ident, detail={'reason': body.reason})
        return service.settlement_out(ctx, doc)
    return ctx.idempotent(body.model_dump(), run)


@router.get('/debts')
def debts(side: Literal['AR', 'AP'] | None = None, partner_id: int | None = None, source_id: int | None = None,
          limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('settle.read'))):
    stmt = scoped(select(Debt), Debt, ctx.user, 'settle.read').order_by(Debt.id.desc())
    if source_id is not None:
        stmt = stmt.join(SettlementLine, SettlementLine.settlement_id == Debt.settlement_id).join(SourceLine).where(SourceLine.source_id == source_id).distinct()
    if side:
        stmt = stmt.where(Debt.side == side)
    if partner_id is not None:
        stmt = stmt.where(Debt.partner_id == partner_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.debt_out(ctx, r) for r in rows], 'total': total}


@router.get('/debts/{ident}')
def debt(ident: int, ctx: Ctx = Depends(need('settle.read'))):
    row = ctx.get(Debt, ident)
    check_scope(row, ctx.user, 'settle.read')
    return service.debt_out(ctx, row)


@router.get('/payments')
def payments(side: Literal['AR', 'AP'] | None = None, partner_id: int | None = None,
             limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('settle.read'))):
    stmt = scoped(select(Payment), Payment, ctx.user, 'settle.read').order_by(Payment.id.desc())
    if side:
        stmt = stmt.where(Payment.side == side)
    if partner_id is not None:
        stmt = stmt.where(Payment.partner_id == partner_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.payment_out(ctx, r) for r in rows], 'total': total}


@router.get('/payments/{ident}')
def payment(ident: int, ctx: Ctx = Depends(need('settle.read'))):
    row = ctx.get(Payment, ident)
    check_scope(row, ctx.user, 'settle.read')
    return service.payment_out(ctx, row)


@router.post('/payments')
def create_payment(body: PaymentIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_payment(ctx, body))


@router.get('/allocations')
def allocations(debt_id: int | None = None, payment_id: int | None = None,
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('settle.read'))):
    stmt = scoped(select(Allocation).join(Debt, Debt.id == Allocation.debt_id), Debt, ctx.user, 'settle.read').order_by(Allocation.id.desc())
    if debt_id is not None:
        stmt = stmt.where(Allocation.debt_id == debt_id)
    if payment_id is not None:
        stmt = stmt.where(Allocation.payment_id == payment_id)
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [service.allocation_out(ctx, r) for r in rows], 'total': total}


@router.post('/allocations')
def allocate(body: AllocationIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_allocation(ctx, body))


@router.post('/allocations/{ident}/reverse')
def reverse(ident: int, body: ReasonIn, ctx: Ctx = Depends(need('settle.write', 'field.payment'))):
    return ctx.idempotent(body.model_dump(), lambda: service.reverse_allocation(ctx, ident, body.reason, body.reversed_date))
