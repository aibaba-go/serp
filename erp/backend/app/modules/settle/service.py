import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState, NotFound
from ...kernel.models import ApprovalPolicy, Attachment
from ...kernel.services import audit, emit, get_setting, next_number
from ..master.contracts import currency_decimals, partner_names, partner_snapshot, round_amount
from .models import Allocation, AllocationReversal, Debt, Payment, Settlement, SettlementLine, Source, SourceLine

ACTIVE_DOCUMENTS = ('draft', 'rejected', 'pending', 'variance_pending', 'confirmed')
MONEY = ('net_amount', 'tax_amount', 'gross_amount', 'variance_amount', 'amount', 'balance', 'allocated', 'unallocated', 'unit_price')


def money_out(ctx, data):
    return mask(data, ctx.user, {k: 'field.payment' for k in MONEY})


def consume_source(db, event):
    data = event.payload
    existing = db.execute(select(Source).where(Source.source_type == data['source_type'], Source.source_id == data['source_id'])).scalar_one_or_none()
    if existing:
        if existing.snapshot != data:
            raise Conflict('source_conflict', 'Settlement source was replayed with different facts')
        return
    lines = data['lines']
    posted = dt.date.fromisoformat(data['posted_date'])
    values = dict(event_id=event.id, source_type=data['source_type'], source_id=data['source_id'], number=data['number'], side=data['side'],
        partner_id=data['partner_id'], partner_name=partner_names(db, [data['partner_id']])[data['partner_id']], currency_code=data['currency_code'],
        currency_decimals=currency_decimals(db, data['currency_code']), posted_date=posted,
        due_date=posted + dt.timedelta(days=data['payment_terms_days']), snapshot=data, owner_id=data['owner_id'], department_id=data['department_id'],
        **{k: sum((Decimal(r[k]) for r in lines), Decimal(0)) for k in ('net_amount', 'tax_amount', 'gross_amount')})
    ident = db.execute(insert(Source).values(**values).on_conflict_do_nothing(index_elements=['source_type', 'source_id']).returning(Source.id)).scalar()
    if ident is None:
        existing = db.execute(select(Source).where(Source.source_type == data['source_type'], Source.source_id == data['source_id'])).scalar_one()
        if existing.snapshot != data:
            raise Conflict('source_conflict', 'Settlement source was replayed with different facts')
        return
    for line in lines:
        db.add(SourceLine(source_id=ident, origin_line_id=line['id'], order_type=line['order_type'], order_id=line['order_id'],
            order_line_id=line['order_line_id'], product_id=line['product_id'], description=line['description'],
            **{k: Decimal(line[k]) for k in ('qty', 'unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount')}))
    audit(Ctx(db), 'SETTLE', 'source.receive', data['number'], entity='settle.source', entity_id=ident)


def source_lines(db, ident):
    return db.execute(select(SourceLine).where(SourceLine.source_id == ident).order_by(SourceLine.id)).scalars().all()


def source_out(ctx, row):
    claimed = set(ctx.db.execute(select(SettlementLine.source_line_id).join(Settlement).where(Settlement.status.in_(ACTIVE_DOCUMENTS))).scalars())
    data = {k: getattr(row, k) for k in ('id', 'source_type', 'source_id', 'number', 'side', 'partner_id', 'partner_name', 'currency_code',
        'posted_date', 'due_date', 'net_amount', 'tax_amount', 'gross_amount')}
    data['lines'] = [money_out(ctx, {**{k: getattr(r, k) for k in ('id', 'origin_line_id', 'order_type', 'order_id', 'order_line_id', 'product_id',
        'description', 'qty', 'unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount')}, 'available': r.id not in claimed}) for r in source_lines(ctx.db, row.id)]
    return money_out(ctx, data)


def settlement_doc(ctx, ident, perm='settle.read', lock=False):
    row = ctx.get(Settlement, ident, lock=lock)
    check_scope(row, ctx.user, perm)
    return row


def settlement_out(ctx, row):
    data = {k: getattr(row, k) for k in ('id', 'number', 'side', 'partner_id', 'partner_name', 'currency_code', 'status', 'version', 'due_date',
        'confirmed_date', 'invoice_number', 'invoice_date', 'invoice_status', 'source_kind', 'original_id', 'note', 'reject_reason', 'net_amount', 'tax_amount', 'gross_amount', 'variance_amount')}
    data['lines'] = [money_out(ctx, {k: getattr(r, k) for k in ('id', 'source_line_id', 'qty', 'unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount')})
        for r in ctx.db.execute(select(SettlementLine).where(SettlementLine.settlement_id == row.id).order_by(SettlementLine.id)).scalars()]
    debt = ctx.db.execute(select(Debt).where(Debt.settlement_id == row.id)).scalar_one_or_none()
    data['debt'] = debt_out(ctx, debt) if debt else None
    data['match'] = invoice_match(ctx, row) if ctx.user.has('field.payment') else None
    return money_out(ctx, data)


def create_settlement(ctx, body):
    ctx.require('field.payment')
    ids = sorted(body.source_line_ids)
    if len(ids) != len(set(ids)):
        raise DomainError('duplicate_line', 'A source line can only be selected once')
    lines = ctx.db.execute(select(SourceLine).where(SourceLine.id.in_(ids)).order_by(SourceLine.id).with_for_update()).scalars().all()
    if len(lines) != len(ids):
        raise NotFound('source_line', next(i for i in ids if i not in {r.id for r in lines}))
    sources = [ctx.get(Source, i) for i in sorted({r.source_id for r in lines})]
    for source in sources:
        check_scope(source, ctx.user, 'settle.read')
    first = sources[0]
    if any((r.side, r.partner_id, r.currency_code) != (first.side, first.partner_id, first.currency_code) for r in sources):
        raise DomainError('source_mismatch', 'Settlement sources must share side, partner and currency')
    claimed = ctx.db.execute(select(SettlementLine.source_line_id).join(Settlement).where(SettlementLine.source_line_id.in_(ids),
        Settlement.status.in_(ACTIVE_DOCUMENTS))).first()
    if claimed:
        raise Conflict('source_already_settled', 'A source line is already included in an active settlement')
    totals = {k: sum((getattr(r, k) for r in lines), Decimal(0)) for k in ('net_amount', 'tax_amount', 'gross_amount')}
    doc = Settlement(number=next_number(ctx, 'settle.document', 'STL'), side=first.side, partner_id=first.partner_id, partner_name=first.partner_name,
        currency_code=first.currency_code, currency_decimals=first.currency_decimals, due_date=body.due_date or max(r.due_date for r in sources),
        source_kind='adjustment' if first.snapshot.get('original_id') else 'manual' if first.snapshot.get('manual') else 'business',
        original_id=first.snapshot.get('original_id'),
        note=body.note, invoice_number=body.invoice_number, invoice_date=body.invoice_date,
        invoice_status='received' if body.invoice_number else 'not_received', owner_id=ctx.user.user_id, department_id=ctx.user.department_id, **totals)
    ctx.db.add(doc)
    ctx.db.flush()
    for line in lines:
        ctx.db.add(SettlementLine(settlement_id=doc.id, source_line_id=line.id,
            **{k: getattr(line, k) for k in ('qty', 'unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount')}))
    ctx.db.flush()
    audit(ctx, 'SETTLE', 'document.create', doc.number, entity='settle.document', entity_id=doc.id)
    return settlement_out(ctx, doc)


def submit_settlement(ctx, ident, version):
    ctx.require('field.payment')
    doc = settlement_doc(ctx, ident, 'settle.write', lock=True)
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only editable settlement drafts can be submitted')
    check_version(doc, version)
    if doc.source_kind in ('manual', 'adjustment') and not ctx.db.execute(select(Attachment.id).where(Attachment.owner_type == 'settle.document',
            Attachment.owner_id == ident, Attachment.deleted_at.is_(None))).first():
        raise DomainError('evidence_required', 'Manual settlements and adjustments require supporting attachments')
    match = invoice_match(ctx, doc)
    if match['status'] == 'quantity_mismatch':
        raise Conflict('invoice_qty_mismatch', 'Invoice quantities must match selected accepted source quantities')
    if match['status'] == 'over_tolerance':
        review = Decimal(match['review_amount'])
        policy = ctx.db.execute(select(ApprovalPolicy).where(ApprovalPolicy.doc_type == 'settle.variance', ApprovalPolicy.active.is_(True))).scalar_one_or_none()
        if not policy or not any(review >= Decimal(r['min_amount']) for r in policy.levels):
            raise Conflict('variance_policy_required', 'An applicable variance approval policy is required for invoice differences beyond tolerance')
        doc.status = 'variance_pending'
        approvals.submit(ctx, 'settle.variance', doc.id, doc.number, 'Invoice variance', review, doc.currency_code, doc.department_id)
    else:
        doc.status = 'pending'
        approvals.submit(ctx, 'settle.document', doc.id, doc.number, 'Business settlement', abs(doc.gross_amount), doc.currency_code, doc.department_id)
    ctx.db.flush()
    return settlement_out(ctx, doc)


def approve_settlement(ctx, ident):
    doc = ctx.get(Settlement, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Settlement is not awaiting approval')
    doc.status = 'confirmed'
    doc.confirmed_date = clock.today()
    doc.version += 1
    if doc.gross_amount:
        ctx.db.add(Debt(settlement_id=doc.id, number=next_number(ctx, 'settle.debt', doc.side), side=doc.side,
            kind='debit' if doc.gross_amount > 0 else 'credit', partner_id=doc.partner_id, partner_name=doc.partner_name, currency_code=doc.currency_code,
            currency_decimals=doc.currency_decimals, amount=abs(doc.gross_amount), confirmed_date=doc.confirmed_date, due_date=doc.due_date,
            owner_id=doc.owner_id, department_id=doc.department_id))
    changes = invoice_match(ctx, doc)['lines']
    if any(Decimal(r['net_delta']) or Decimal(r['tax_delta']) for r in changes):
        emit(ctx, 'SETTLE', 'settlement.variance.confirmed', {'settlement_id': ident, 'number': doc.number, 'side': doc.side,
            'currency_code': doc.currency_code, 'confirmed_date': doc.confirmed_date.isoformat(),
            'net_delta': str(sum((Decimal(r['net_delta']) for r in changes), Decimal(0))),
            'tax_delta': str(sum((Decimal(r['tax_delta']) for r in changes), Decimal(0))), 'lines': changes},
            dedupe_key=f'settle:{ident}:variance')
    if doc.original_id:
        emit(ctx, 'SETTLE', 'settlement.adjustment.confirmed', {'settlement_id': ident, 'original_id': doc.original_id,
            'side': doc.side, 'partner_id': doc.partner_id, 'currency_code': doc.currency_code, 'amount': str(doc.gross_amount)},
            dedupe_key=f'settle:{ident}:adjustment')
    audit(ctx, 'SETTLE', 'document.confirm', doc.number, entity='settle.document', entity_id=ident)
    ctx.db.flush()


def reject_settlement(ctx, ident, reason):
    doc = ctx.get(Settlement, ident, lock=True)
    doc.status = 'rejected'
    doc.reject_reason = reason
    doc.version += 1


def effective_allocations(on=None):
    stmt = select(Allocation)
    reversed_match = select(AllocationReversal.id).where(AllocationReversal.allocation_id == Allocation.id)
    if on:
        stmt = stmt.where(Allocation.allocated_date <= on)
        reversed_match = reversed_match.where(AllocationReversal.reversed_date <= on)
    return stmt.where(~reversed_match.exists())


def allocated(db, *, debt_id=None, payment_id=None, credit_id=None, on=None):
    stmt = effective_allocations(on)
    if debt_id is not None:
        stmt = stmt.where(Allocation.debt_id == debt_id)
    if payment_id is not None:
        stmt = stmt.where(Allocation.payment_id == payment_id)
    if credit_id is not None:
        stmt = stmt.where(Allocation.credit_id == credit_id)
    return db.execute(select(func.coalesce(func.sum(stmt.subquery().c.amount), 0))).scalar_one()


def debt_balance(db, debt, on=None):
    used = allocated(db, debt_id=debt.id, on=on)
    if debt.kind == 'credit':
        used += allocated(db, credit_id=debt.id, on=on)
    return debt.amount - used


def debt_out(ctx, row, on=None):
    data = {k: getattr(row, k) for k in ('id', 'settlement_id', 'number', 'side', 'kind', 'partner_id', 'partner_name', 'currency_code',
        'amount', 'confirmed_date', 'due_date')}
    data['balance'] = debt_balance(ctx.db, row, on)
    data['allocated'] = row.amount - data['balance']
    return money_out(ctx, data)


def refunded(db, payment_id, on=None):
    stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.refund_of_id == payment_id)
    if on:
        stmt = stmt.where(Payment.paid_date <= on)
    return db.execute(stmt).scalar_one()


def payment_available(db, row, on=None):
    if row.refund_of_id is not None:
        return Decimal(0)
    return row.amount - allocated(db, payment_id=row.id, on=on) - refunded(db, row.id, on)


def payment_out(ctx, row, on=None):
    data = {k: getattr(row, k) for k in ('id', 'number', 'side', 'kind', 'partner_id', 'partner_name', 'currency_code', 'amount', 'reference', 'paid_date', 'reason', 'refund_of_id')}
    data['allocated'] = allocated(ctx.db, payment_id=row.id, on=on)
    data['refunded'] = refunded(ctx.db, row.id, on)
    data['unallocated'] = payment_available(ctx.db, row, on)
    return mask(money_out(ctx, data), ctx.user, {'refunded': 'field.payment'})


def validate_amount(amount, decimals):
    if round_amount(amount, decimals) != amount:
        raise DomainError('amount_precision', 'Amount exceeds currency precision', field='amount')


def create_payment(ctx, body):
    ctx.require('field.payment')
    partner = partner_snapshot(ctx.db, body.partner_id, 'supplier' if body.side == 'AP' else 'customer')
    decimals = currency_decimals(ctx.db, body.currency_code)
    validate_amount(body.amount, decimals)
    if body.paid_date > clock.today():
        raise DomainError('payment_date', 'Posted cash cannot be future-dated', field='paid_date')
    if body.refund_of_id is not None:
        if body.kind != 'refund':
            raise DomainError('refund_kind', 'Only refunds may refer to an original payment')
        original = ctx.get(Payment, body.refund_of_id, lock=True)
        check_scope(original, ctx.user, 'settle.write')
        if original.kind == 'refund' or (original.side, original.partner_id, original.currency_code) != (body.side, body.partner_id, body.currency_code):
            raise DomainError('refund_mismatch', 'Refund must match an original non-refund payment by side, partner and currency')
        if body.paid_date < original.paid_date:
            raise DomainError('refund_date', 'Refund cannot precede its original payment')
        if body.amount > payment_available(ctx.db, original):
            raise Conflict('over_refund', 'Refund exceeds the unallocated original payment')
    row = Payment(number=next_number(ctx, 'settle.payment', 'PAY'), side=body.side, kind=body.kind,
        partner_id=body.partner_id, partner_name=partner['name'], currency_code=body.currency_code, currency_decimals=decimals,
        amount=body.amount, reference=body.reference.strip(), paid_date=body.paid_date, reason=body.reason, refund_of_id=body.refund_of_id,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'SETTLE', 'payment.register', row.number, entity='settle.payment', entity_id=row.id, detail={'reason': row.reason, 'reference': row.reference})
    return payment_out(ctx, row)


def lock_resources(ctx, debt_id, payment_id=None, credit_id=None):
    debts = {}
    for ident in sorted({i for i in (debt_id, credit_id) if i is not None}):
        debts[ident] = ctx.get(Debt, ident, lock=True)
        check_scope(debts[ident], ctx.user, 'settle.write')
    payment = ctx.get(Payment, payment_id, lock=True) if payment_id is not None else None
    if payment:
        check_scope(payment, ctx.user, 'settle.write')
    return debts[debt_id], payment or debts[credit_id]


def allocation_out(ctx, row):
    reversal = ctx.db.execute(select(AllocationReversal).where(AllocationReversal.allocation_id == row.id)).scalar_one_or_none()
    return money_out(ctx, {**{k: getattr(row, k) for k in ('id', 'debt_id', 'payment_id', 'credit_id', 'amount', 'allocated_date', 'reason', 'user_id')},
        'reversal_id': reversal.id if reversal else None, 'reversed_date': reversal.reversed_date if reversal else None})


def create_allocation(ctx, body):
    ctx.require('field.payment')
    if (body.payment_id is None) == (body.credit_id is None):
        raise DomainError('allocation_resource', 'Select exactly one payment or credit item')
    debt, funds = lock_resources(ctx, body.debt_id, body.payment_id, body.credit_id)
    refund = isinstance(funds, Payment) and funds.kind == 'refund'
    if debt.kind != ('credit' if refund else 'debit') or isinstance(funds, Debt) and funds.kind != 'credit':
        raise DomainError('allocation_kind', 'Payments and credit offsets apply to debit items; refunds apply to credit items')
    if (debt.side, debt.partner_id, debt.currency_code) != (funds.side, funds.partner_id, funds.currency_code):
        raise DomainError('allocation_mismatch', 'Allocation must share side, partner and currency')
    if body.allocated_date < max(debt.confirmed_date, funds.paid_date if isinstance(funds, Payment) else funds.confirmed_date):
        raise DomainError('allocation_date', 'Allocation date cannot precede the debt or funds confirmation')
    validate_amount(body.amount, debt.currency_decimals)
    if body.allocated_date > clock.today():
        raise DomainError('allocation_date', 'Posted allocations cannot be future-dated', field='allocated_date')
    free = payment_available(ctx.db, funds) if isinstance(funds, Payment) else debt_balance(ctx.db, funds)
    if body.amount > debt_balance(ctx.db, debt) or body.amount > free:
        raise Conflict('over_allocation', 'Allocation exceeds the open debt or available funds')
    row = Allocation(debt_id=debt.id, payment_id=body.payment_id, credit_id=body.credit_id, amount=body.amount,
        allocated_date=body.allocated_date, reason=body.reason, user_id=ctx.user.user_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'SETTLE', 'allocation.post', debt.number, entity='settle.allocation', entity_id=row.id,
        detail={'debt_id': debt.id, 'payment_id': body.payment_id, 'credit_id': body.credit_id, 'reason': body.reason})
    return allocation_out(ctx, row)


def reverse_allocation(ctx, ident, reason, on=None):
    ctx.require('field.payment')
    row = ctx.get(Allocation, ident)
    lock_resources(ctx, row.debt_id, row.payment_id, row.credit_id)
    row = ctx.get(Allocation, ident, lock=True)
    if ctx.db.execute(select(AllocationReversal.id).where(AllocationReversal.allocation_id == ident)).first():
        raise Conflict('allocation_already_reversed', 'Allocation has already been reversed')
    on = on or clock.today()
    if on < row.allocated_date or on > clock.today():
        raise DomainError('reversal_date', 'Reversal date must be between its allocation date and today')
    ctx.db.add(AllocationReversal(allocation_id=ident, reversed_date=on, reason=reason, user_id=ctx.user.user_id))
    ctx.db.flush()
    audit(ctx, 'SETTLE', 'allocation.reverse', str(ident), entity='settle.allocation', entity_id=ident, detail={'reason': reason})
    return allocation_out(ctx, row)


def attachment_owner(ctx, ident, write):
    ctx.require('field.payment')
    settlement_doc(ctx, ident, 'settle.write' if write else 'settle.read')


def payment_attachment_owner(ctx, ident, write):
    ctx.require('field.payment')
    check_scope(ctx.get(Payment, ident), ctx.user, 'settle.write' if write else 'settle.read')


def invoice_match(ctx, doc):
    rows = ctx.db.execute(select(SettlementLine, SourceLine).join(SourceLine).where(SettlementLine.settlement_id == doc.id).order_by(SettlementLine.id)).all()
    tolerance = Decimal(get_setting(ctx, 'settle.price_tolerance_pct'))
    status = 'matched' if doc.invoice_status == 'received' else 'not_invoiced'
    details, review = [], Decimal(0)
    for invoice, source in rows:
        delta = invoice.gross_amount - source.gross_amount
        price_delta = abs(invoice.unit_price - source.unit_price)
        over = price_delta > abs(source.unit_price) * tolerance / 100 or invoice.tax_rate != source.tax_rate
        if over and status != 'quantity_mismatch':
            status = 'over_tolerance'
        if invoice.qty != source.qty:
            status = 'quantity_mismatch'
        review += abs(delta)
        details.append({'source_line_id': source.id, 'order_type': source.order_type, 'order_id': source.order_id, 'order_line_id': source.order_line_id,
            'order_unit_price': str(source.unit_price), 'accepted_qty': str(source.qty), 'invoice_qty': str(invoice.qty),
            'invoice_unit_price': str(invoice.unit_price), 'net_delta': str(invoice.net_amount - source.net_amount),
            'tax_delta': str(invoice.tax_amount - source.tax_amount), 'gross_delta': str(delta)})
    return {'type': 'manual_evidence' if doc.source_kind in ('manual', 'adjustment') else 'three_way',
        'basis': 'external_document' if doc.source_kind in ('manual', 'adjustment') else 'historical_order_and_acceptance_snapshot',
        'status': status, 'tolerance_pct': str(tolerance),
        'review_amount': str(review), 'lines': details}


def save_invoice(ctx, ident, body):
    ctx.require('field.payment')
    doc = settlement_doc(ctx, ident, 'settle.write', lock=True)
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Confirmed settlement amounts cannot be overwritten; create a linked adjustment')
    check_version(doc, body.version)
    rows = ctx.db.execute(select(SettlementLine, SourceLine).join(SourceLine).where(SettlementLine.settlement_id == ident)).all()
    incoming = {r.source_line_id: r for r in body.lines}
    if len(incoming) != len(body.lines) or set(incoming) != {s.id for _, s in rows}:
        raise DomainError('invoice_lines', 'Invoice must contain each selected source line exactly once')
    totals = {k: Decimal(0) for k in ('net_amount', 'tax_amount', 'gross_amount')}
    original = Decimal(0)
    for line, source in rows:
        value = incoming[source.id]
        if not value.qty:
            raise DomainError('invoice_qty', 'Invoice quantity cannot be zero')
        line.qty, line.unit_price, line.tax_rate = value.qty, value.unit_price, value.tax_rate
        if (line.qty, line.unit_price, line.tax_rate) == (source.qty, source.unit_price, source.tax_rate):
            line.net_amount, line.tax_amount, line.gross_amount = source.net_amount, source.tax_amount, source.gross_amount
        else:
            line.net_amount = round_amount(line.qty * line.unit_price, doc.currency_decimals)
            line.tax_amount = round_amount(line.net_amount * line.tax_rate / 100, doc.currency_decimals)
            line.gross_amount = line.net_amount + line.tax_amount
        for k in totals:
            totals[k] += getattr(line, k)
        original += source.gross_amount
    for k, v in totals.items():
        setattr(doc, k, v)
    doc.variance_amount = doc.gross_amount - original
    doc.invoice_number, doc.invoice_date, doc.invoice_status = body.number.strip(), body.date, 'received'
    audit(ctx, 'SETTLE', 'invoice.record', doc.number, entity='settle.document', entity_id=ident, detail={'invoice_number': doc.invoice_number})
    ctx.db.flush()
    return settlement_out(ctx, doc)


def approve_variance(ctx, ident):
    doc = ctx.get(Settlement, ident, lock=True)
    if doc.status != 'variance_pending':
        raise InvalidState('Settlement variance is not awaiting approval')
    doc.status = 'pending'
    doc.version += 1
    approvals.submit(ctx, 'settle.document', ident, doc.number, 'Business settlement', abs(doc.gross_amount), doc.currency_code, doc.department_id)


def create_manual(ctx, body, original_id=None):
    ctx.require('field.payment')
    partner = partner_snapshot(ctx.db, body.partner_id, 'supplier' if body.side == 'AP' else 'customer')
    decimals = currency_decimals(ctx.db, body.currency_code)
    validate_amount(body.amount, decimals)
    if not body.amount or body.posted_date > clock.today():
        raise DomainError('manual_amount_or_date', 'Manual facts require a nonzero amount and a posting date no later than today')
    if ctx.db.execute(select(Source.id).where(Source.source_type == body.origin_type, Source.source_id == body.origin_id)).first():
        raise Conflict('source_already_recorded', 'This external origin is already recorded; use its existing settlement source')
    source = Source(event_id=None, source_type=body.origin_type, source_id=body.origin_id, number=next_number(ctx, 'settle.manual_source', 'EXT'),
        side=body.side, partner_id=body.partner_id, partner_name=partner['name'], currency_code=body.currency_code, currency_decimals=decimals,
        posted_date=body.posted_date, due_date=body.due_date, net_amount=body.amount, tax_amount=Decimal(0), gross_amount=body.amount,
        snapshot={'manual': True, 'original_id': original_id, 'reference': body.reference, 'reason': body.reason},
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(source)
    ctx.db.flush()
    line = SourceLine(source_id=source.id, origin_line_id=1, order_type='external', order_id=body.origin_id, order_line_id=1, product_id=None,
        description=body.reason[:400], qty=Decimal(1 if body.amount > 0 else -1), unit_price=abs(body.amount), tax_rate=Decimal(0),
        net_amount=body.amount, tax_amount=Decimal(0), gross_amount=body.amount)
    ctx.db.add(line)
    ctx.db.flush()
    data = create_settlement(ctx, SimpleNamespace(source_line_ids=[line.id], due_date=body.due_date, note=body.reason,
        invoice_number=None, invoice_date=None))
    audit(ctx, 'SETTLE', 'manual.create', source.number, entity='settle.document', entity_id=data['id'],
        detail={'origin_type': body.origin_type, 'origin_id': body.origin_id, 'reference': body.reference, 'reason': body.reason, 'original_id': original_id})
    return data


def create_adjustment(ctx, ident, body):
    original = settlement_doc(ctx, ident, 'settle.write', lock=True)
    if original.status != 'confirmed':
        raise InvalidState('Adjustments must reference a confirmed settlement')
    return create_manual(ctx, SimpleNamespace(side=original.side, partner_id=original.partner_id, currency_code=original.currency_code,
        amount=body.amount, origin_type='external.adjustment', origin_id=body.origin_id, reference=body.reference,
        posted_date=clock.today(), due_date=original.due_date, reason=body.reason), original_id=ident)


def aging(ctx, on, side=None, partner_id=None, settlement_id=None):
    from ...kernel.context import scoped
    stmt = scoped(select(Debt).where(Debt.confirmed_date <= on), Debt, ctx.user, 'settle.read').order_by(Debt.id)
    for name, value in [('side', side), ('partner_id', partner_id), ('settlement_id', settlement_id)]:
        if value is not None:
            stmt = stmt.where(getattr(Debt, name) == value)
    groups = {}
    buckets = ('not_due', 'days_1_30', 'days_31_60', 'days_61_90', 'days_over_90')
    for debt in ctx.db.execute(stmt).scalars():
        balance = debt_balance(ctx.db, debt, on)
        if not balance:
            continue
        key = (debt.side, debt.partner_id, debt.currency_code)
        row = groups.setdefault(key, {'side': debt.side, 'partner_id': debt.partner_id, 'partner_name': debt.partner_name,
            'currency_code': debt.currency_code, **{k: Decimal(0) for k in buckets}, 'credit_balance': Decimal(0), 'debit_balance': Decimal(0), 'debt_ids': []})
        row['debt_ids'].append(debt.id)
        if debt.kind == 'credit':
            row['credit_balance'] += balance
        else:
            row['debit_balance'] += balance
            days = (on - debt.due_date).days
            bucket = 'not_due' if days <= 0 else 'days_1_30' if days <= 30 else 'days_31_60' if days <= 60 else 'days_61_90' if days <= 90 else 'days_over_90'
            row[bucket] += balance
    return {'as_of': on, 'basis': 'due_date', 'allocation_basis': 'effective_allocation_and_reversal_dates', 'items': list(groups.values())}
