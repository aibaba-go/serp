from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit, get_setting, next_number
from ..master.contracts import currency_decimals, partner_snapshot, product_snapshot, round_amount, round_qty, tax_rate
from ..stock.contracts import lock_stock, location_snapshot, post_stock, return_stock, virtual_location
from ..trade.contracts import contract_snapshot
from .models import Order, OrderLine, PurchaseReturn, Receipt, ReceiptLine, ReturnLine, Revision

PRICE_FIELDS = {k: 'field.quote' for k in ('unit_price', 'net_amount', 'tax_amount', 'gross_amount', 'contract_terms')}
ZERO = Decimal('0')


def order_lines(db, ident):
    return list(db.execute(select(OrderLine).where(OrderLine.order_id == ident).order_by(OrderLine.id)).scalars())


def open_qty(line):
    return line.qty - line.received_qty + line.returned_qty - line.closed_qty


def order_doc(ctx, ident, perm, lock=False):
    doc = ctx.get(Order, ident, lock=lock, entity='purchase_order')
    check_scope(doc, ctx.user, perm)
    return doc


def order_out(ctx, doc):
    data = {k: getattr(doc, k) for k in ('id', 'number', 'partner_id', 'partner_name', 'currency_code', 'exchange_rate', 'contract_id', 'contract_terms',
             'payment_terms_days', 'requested_date', 'supplier_reference', 'note', 'status', 'reject_reason', 'net_amount', 'tax_amount', 'gross_amount',
             'revision', 'owner_id', 'department_id', 'version')}
    data['lines'] = []
    for row in order_lines(ctx.db, doc.id):
        item = {k: getattr(row, k) for k in ('id', 'product_id', 'product_code', 'product_name', 'spec', 'product_kind', 'uom_code', 'qty', 'unit_price', 'tax_id',
                   'tax_rate', 'net_amount', 'tax_amount', 'gross_amount', 'received_qty', 'returned_qty', 'closed_qty', 'supplier_confirmed_date')}
        item['open_qty'] = open_qty(row)
        data['lines'].append(mask(item, ctx.user, PRICE_FIELDS))
    return mask(data, ctx.user, PRICE_FIELDS)


def prices(qty, price, rate, decimals):
    net = round_amount(qty * price, decimals)
    tax = round_amount(net * rate / 100, decimals)
    return {'net_amount': net, 'tax_amount': tax, 'gross_amount': net + tax}


def save_order(ctx, body, doc=None):
    ctx.require('field.quote')
    partner = partner_snapshot(ctx.db, body.partner_id, 'supplier')
    decimals = currency_decimals(ctx.db, body.currency_code)
    base = get_setting(ctx, 'company.base_currency')
    fx = body.exchange_rate
    if body.currency_code == base:
        if fx is not None and fx != 1:
            raise DomainError('base_currency_rate', 'Base currency exchange rate must be one', field='exchange_rate')
        fx = Decimal('1')
    elif fx is None:
        raise DomainError('exchange_rate_required', 'An exchange rate to the company base currency is required', field='exchange_rate')
    contract = contract_snapshot(ctx.db, body.contract_id, partner_id=body.partner_id, kind='purchase') if body.contract_id else None
    if contract and contract['currency_code'] != body.currency_code:
        raise DomainError('contract_currency', 'Contract and order currencies must match', field='currency_code')
    if doc is None:
        doc = Order(number=next_number(ctx, 'purchase.order', 'PO'), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(doc)
    else:
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Confirmed purchase orders require a revision, not a draft overwrite')
        if any(r.received_qty for r in order_lines(ctx.db, doc.id)):
            raise InvalidState('Orders with receipts cannot have their lines replaced')
        check_version(doc, body.version)
        ctx.db.execute(OrderLine.__table__.delete().where(OrderLine.order_id == doc.id))
    for name in ('partner_id', 'currency_code', 'contract_id', 'requested_date', 'supplier_reference', 'note'):
        setattr(doc, name, getattr(body, name))
    doc.partner_name, doc.currency_decimals, doc.exchange_rate = partner['name'], decimals, fx
    doc.contract_terms, doc.status, doc.reject_reason = contract, 'draft', None
    doc.payment_terms_days = body.payment_terms_days if body.payment_terms_days is not None else partner['payment_terms_days']
    ctx.db.flush()
    totals = {k: ZERO for k in ('net_amount', 'tax_amount', 'gross_amount')}
    for line in body.lines:
        snap = product_snapshot(ctx.db, line.product_id)
        if round_qty(line.qty, snap['uom_decimals']) != line.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        rate = tax_rate(ctx.db, line.tax_id)
        values = prices(line.qty, line.unit_price, rate, decimals)
        ctx.db.add(OrderLine(order_id=doc.id, product_id=line.product_id, product_code=snap['code'], product_name=snap['name'], spec=snap['spec'],
              product_kind=snap['kind'], uom_code=snap['uom_code'], uom_decimals=snap['uom_decimals'], qty=line.qty, unit_price=line.unit_price,
              tax_id=line.tax_id, tax_rate=rate, **values))
        for name, value in values.items():
            totals[name] += value
    for name, value in totals.items():
        setattr(doc, name, value)
    ctx.db.flush()
    audit(ctx, 'PURCHASE', 'order.save', doc.number, entity='purchase.order', entity_id=doc.id)
    return order_out(ctx, doc)


def approve_order(ctx, ident):
    doc = ctx.get(Order, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Order is not pending approval')
    partner_snapshot(ctx.db, doc.partner_id, 'supplier')
    for row in order_lines(ctx.db, ident):
        product_snapshot(ctx.db, row.product_id, mark_used=True)
    refresh_status(ctx.db, doc)
    doc.version += 1
    audit(ctx, 'PURCHASE', 'order.confirm', doc.number, entity='purchase.order', entity_id=ident)


def reject_order(ctx, ident, reason):
    doc = ctx.get(Order, ident, lock=True)
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def submit_order(ctx, ident, version):
    doc = order_doc(ctx, ident, 'purchase.write', lock=True)
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected orders may be submitted')
    check_version(doc, version)
    doc.status = 'pending'
    approvals.submit(ctx, 'purchase.order', ident, doc.number, doc.partner_name, doc.gross_amount, doc.currency_code, doc.department_id)
    return order_out(ctx, doc)


def refresh_status(db, doc):
    rows = order_lines(db, doc.id)
    if all(open_qty(r) == 0 for r in rows):
        doc.status = 'closed' if any(r.closed_qty for r in rows) else 'done'
    else:
        doc.status = 'partial' if any(r.received_qty for r in rows) else 'confirmed'


def receipt_out(ctx, doc):
    items = []
    for row in ctx.db.execute(select(ReceiptLine).where(ReceiptLine.receipt_id == doc.id).order_by(ReceiptLine.id)).scalars():
        line = ctx.db.get(OrderLine, row.order_line_id)
        item = {k: getattr(row, k) for k in ('id', 'order_line_id', 'qty', 'returned_qty', 'lot_code', 'move_id', 'unit_price', 'tax_rate',
                                            'net_amount', 'tax_amount', 'gross_amount')}
        item.update(product_id=line.product_id, product_code=line.product_code, product_name=line.product_name)
        items.append(mask(item, ctx.user, PRICE_FIELDS))
    return {'id': doc.id, 'number': doc.number, 'order_id': doc.order_id, 'location_id': doc.location_id, 'posted_at': doc.posted_at,
            'status': doc.status, 'note': doc.note, 'version': doc.version, 'lines': items}


def source_line(line, row, qty, negative=False, unit_price=None):
    sign = -1 if negative else 1
    return {'id': row.id, 'order_type': 'purchase.order', 'order_id': line.order_id, 'order_line_id': line.id, 'product_id': line.product_id,
            'description': line.product_name, 'qty': str(sign * qty), 'unit_price': str(unit_price if unit_price is not None else line.unit_price),
            'tax_rate': str(line.tax_rate), 'net_amount': str(sign * row.net_amount), 'tax_amount': str(sign * row.tax_amount),
            'gross_amount': str(sign * row.gross_amount)}


def emit_source(ctx, doc, record, kind, lines):
    emit(ctx, 'PURCHASE', 'settlement.source.confirmed', {'side': 'AP', 'partner_id': doc.partner_id, 'currency_code': doc.currency_code,
         'exchange_rate': str(doc.exchange_rate), 'source_type': kind, 'source_id': record.id, 'number': record.number, 'posted_date': clock.today().isoformat(),
         'payment_terms_days': doc.payment_terms_days, 'owner_id': doc.owner_id, 'department_id': doc.department_id, 'lines': lines},
         dedupe_key=f'{kind}:{record.id}:settlement')


def receive(ctx, ident, body):
    doc = order_doc(ctx, ident, 'purchase.receive', lock=True)
    if doc.status not in ('confirmed', 'partial'):
        raise InvalidState('Only open confirmed orders may receive goods or services')
    check_version(doc, body.version)
    rows = {r.id: r for r in order_lines(ctx.db, ident)}
    if len(body.lines) != len({r.order_line_id for r in body.lines}) or any(r.order_line_id not in rows for r in body.lines):
        raise DomainError('invalid_receipt_lines', 'Receipt lines must belong to this order and be unique')
    loc = location_snapshot(ctx.db, body.location_id)
    if not loc['active'] or loc['kind'] not in ('internal', 'quality'):
        raise DomainError('invalid_stock_location', 'Receipts require an active internal or quality location')
    lock_stock(ctx.db, [rows[r.order_line_id].product_id for r in body.lines if rows[r.order_line_id].product_kind != 'service'])
    record = Receipt(number=next_number(ctx, 'purchase.receipt', 'PR'), order_id=ident, location_id=body.location_id, posted_at=clock.now(),
                     note=body.note, owner_id=doc.owner_id, department_id=doc.department_id)
    ctx.db.add(record)
    ctx.db.flush()
    sources = []
    for item in body.lines:
        line = rows[item.order_line_id]
        if item.qty > open_qty(line):
            raise Conflict('receipt_exceeds_open', 'Receipt exceeds the purchase order balance', details={'open_qty': open_qty(line), 'line_id': line.id})
        if round_qty(item.qty, line.uom_decimals) != item.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        move = None
        if line.product_kind != 'service':
            move = post_stock(ctx, product_id=line.product_id, qty=item.qty, from_location_id=virtual_location(ctx.db, 'supplier'),
                   to_location_id=body.location_id, lot_code=item.lot_code, unit_cost=(line.unit_price * doc.exchange_rate).quantize(Decimal('0.000001')),
                   origin_module='PURCHASE', origin_type='purchase.receipt', origin_id=record.id, origin_line_id=line.id, reference=record.number)
        values = {}
        for name in ('net_amount', 'tax_amount', 'gross_amount'):
            total = getattr(line, name)
            values[name] = round_amount(total * (line.received_qty + item.qty) / line.qty, doc.currency_decimals) - round_amount(total * line.received_qty / line.qty, doc.currency_decimals)
        entry = ReceiptLine(receipt_id=record.id, order_line_id=line.id, qty=item.qty, unit_price=line.unit_price, tax_rate=line.tax_rate,
                            lot_code=item.lot_code, move_id=move['id'] if move else None, **values)
        ctx.db.add(entry)
        ctx.db.flush()
        line.received_qty += item.qty
        sources.append(source_line(line, entry, item.qty))
    refresh_status(ctx.db, doc)
    audit(ctx, 'PURCHASE', 'receipt.post', record.number, entity='purchase.receipt', entity_id=record.id)
    emit_source(ctx, doc, record, 'purchase.receipt', sources)
    return receipt_out(ctx, record)


def return_out(ctx, doc):
    rows = ctx.db.execute(select(ReturnLine).where(ReturnLine.return_id == doc.id).order_by(ReturnLine.id)).scalars()
    return {'id': doc.id, 'number': doc.number, 'receipt_id': doc.receipt_id, 'reason': doc.reason, 'status': doc.status,
            'lines': [mask({k: getattr(r, k) for k in ('id', 'receipt_line_id', 'qty', 'move_id', 'net_amount', 'tax_amount', 'gross_amount')},
                          ctx.user, PRICE_FIELDS) for r in rows]}


def return_receipt(ctx, ident, body, *, quality_disposition_id=None):
    receipt = ctx.get(Receipt, ident)
    doc = order_doc(ctx, receipt.order_id, 'purchase.receive', lock=True)
    if doc.status == 'pending':
        raise InvalidState('Complete approval before returning against this order')
    rows = {r.id: r for r in ctx.db.execute(select(ReceiptLine).where(ReceiptLine.receipt_id == ident)).scalars()}
    if len(body.lines) != len({r.receipt_line_id for r in body.lines}) or any(r.receipt_line_id not in rows for r in body.lines):
        raise DomainError('invalid_return_lines', 'Return lines must belong to this receipt and be unique')
    lines = {r.id: r for r in order_lines(ctx.db, doc.id)}
    lock_stock(ctx.db, [lines[rows[r.receipt_line_id].order_line_id].product_id for r in body.lines])
    returned = PurchaseReturn(number=next_number(ctx, 'purchase.return', 'PV'), receipt_id=ident, reason=body.reason,
                              owner_id=doc.owner_id, department_id=doc.department_id)
    ctx.db.add(returned)
    ctx.db.flush()
    sources = []
    for item in body.lines:
        original = rows[item.receipt_line_id]
        line = lines[original.order_line_id]
        if item.qty > original.qty - original.returned_qty:
            raise Conflict('return_exceeds_received', 'Return exceeds the unreturned receipt quantity')
        if round_qty(item.qty, line.uom_decimals) != item.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        move = return_stock(ctx, move_id=original.move_id, qty=item.qty,
                            origin_module='QUALITY' if quality_disposition_id is not None else 'PURCHASE',
                            origin_type='quality.disposition' if quality_disposition_id is not None else 'purchase.return',
                            origin_id=quality_disposition_id if quality_disposition_id is not None else returned.id,
                            origin_line_id=line.id, reference=returned.number, note=body.reason) if original.move_id else None
        values = {}
        for name in ('net_amount', 'tax_amount', 'gross_amount'):
            total = getattr(original, name)
            values[name] = round_amount(total * (original.returned_qty + item.qty) / original.qty, doc.currency_decimals) - round_amount(total * original.returned_qty / original.qty, doc.currency_decimals)
        entry = ReturnLine(return_id=returned.id, receipt_line_id=original.id, qty=item.qty, move_id=move['id'] if move else None, **values)
        ctx.db.add(entry)
        ctx.db.flush()
        original.returned_qty += item.qty
        line.returned_qty += item.qty
        sources.append(source_line(line, entry, item.qty, negative=True, unit_price=original.unit_price))
    refresh_status(ctx.db, doc)
    doc.version += 1
    audit(ctx, 'PURCHASE', 'return.post', returned.number, entity='purchase.return', entity_id=returned.id, detail={'reason': body.reason})
    emit_source(ctx, doc, returned, 'purchase.return', sources)
    return return_out(ctx, returned)


def close_balance(ctx, ident, version, reason):
    doc = order_doc(ctx, ident, 'purchase.write', lock=True)
    if doc.status not in ('confirmed', 'partial'):
        raise InvalidState('Only open confirmed orders have a balance to close')
    check_version(doc, version)
    for row in order_lines(ctx.db, ident):
        row.closed_qty += open_qty(row)
    refresh_status(ctx.db, doc)
    audit(ctx, 'PURCHASE', 'order.close_balance', doc.number, entity='purchase.order', entity_id=ident, detail={'reason': reason})
    return order_out(ctx, doc)


def revise(ctx, ident, body):
    ctx.require('field.quote')
    doc = order_doc(ctx, ident, 'purchase.write', lock=True)
    if doc.status not in ('confirmed', 'partial') and not (doc.status == 'rejected' and doc.revision > 1):
        raise InvalidState('Only open confirmed orders or rejected revisions may be revised')
    check_version(doc, body.version)
    rows = {r.id: r for r in order_lines(ctx.db, ident)}
    if set(rows) != {r.id for r in body.lines} or len(rows) != len(body.lines):
        raise DomainError('revision_lines', 'A revision must retain all existing line identities')
    before = order_out(ctx, doc)
    ctx.db.add(Revision(order_id=ident, revision=doc.revision, snapshot=jsonable_encoder(before), reason=body.reason, user_id=ctx.user.user_id))
    for item in body.lines:
        row = rows[item.id]
        if item.qty < row.received_qty - row.returned_qty + row.closed_qty:
            raise DomainError('qty_below_received', 'Revised quantity cannot be below completed and closed quantities', field='qty')
        if round_qty(item.qty, row.uom_decimals) != item.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        row.qty, row.unit_price = item.qty, item.unit_price
        for name, value in prices(row.qty, row.unit_price, row.tax_rate, doc.currency_decimals).items():
            setattr(row, name, value)
    doc.requested_date = body.requested_date
    doc.revision += 1
    for name in ('net_amount', 'tax_amount', 'gross_amount'):
        setattr(doc, name, sum(getattr(r, name) for r in rows.values()))
    doc.status = 'pending'
    approvals.submit(ctx, 'purchase.order', ident, doc.number, 'Purchase order revision', doc.gross_amount, doc.currency_code, doc.department_id)
    audit(ctx, 'PURCHASE', 'order.revise', doc.number, entity='purchase.order', entity_id=ident, detail={'reason': body.reason, 'revision': doc.revision})
    return order_out(ctx, doc)


def attachment_owner(ctx, ident, write):
    perm = 'purchase.write' if write else 'purchase.read'
    ctx.require(perm, 'field.quote')
    doc = order_doc(ctx, ident, perm)
    if write and doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected orders may have attachments changed')
