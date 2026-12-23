from decimal import Decimal

from sqlalchemy import select

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit, next_number
from ..master.contracts import currency_decimals, partner_snapshot, product_snapshot, round_amount, round_qty, tax_rate
from ..stock.contracts import consume, location_snapshot, lock_stock, movement, reservation_qty, reserve_stock, release_stock, return_stock, stock_location, virtual_location
from .contracts import contract_snapshot
from .models import Contract, Delivery, DeliveryLine, ReturnLine, Sale, SaleLine, SalesReturn

PRICE_FIELDS = {'unit_price': 'field.sales_price', 'net_amount': 'field.sales_price', 'tax_amount': 'field.sales_price', 'gross_amount': 'field.sales_price'}
ZERO = Decimal('0')


def sale_lines(db, ident):
    return list(db.execute(select(SaleLine).where(SaleLine.sale_id == ident).order_by(SaleLine.id)).scalars())


def remaining(row):
    return row.qty - row.delivered_qty + row.returned_qty - row.cancelled_qty - row.return_closed_qty


def sale_doc(ctx, ident, perm, lock=False):
    row = ctx.get(Sale, ident, lock=lock, entity='sales_document')
    check_scope(row, ctx.user, perm)
    return row


def sale_out(ctx, doc):
    lines = []
    for row in sale_lines(ctx.db, doc.id):
        data = {k: getattr(row, k) for k in ('id', 'product_id', 'product_code', 'product_name', 'spec', 'product_kind', 'uom_code', 'qty',
                       'unit_price', 'tax_id', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount', 'delivered_qty', 'returned_qty', 'cancelled_qty', 'return_closed_qty')}
        data['remaining_qty'] = remaining(row)
        data['reserved_qty'] = reservation_qty(ctx.db, 'TRADE', 'trade.order', doc.id, row.id)
        lines.append(mask(data, ctx.user, PRICE_FIELDS))
    data = {k: getattr(doc, k) for k in ('id', 'number', 'kind', 'partner_id', 'partner_name', 'currency_code', 'location_id', 'contract_id', 'contract_terms',
                  'customer_reference', 'payment_terms_days', 'delivery_date', 'note', 'status', 'reject_reason', 'net_amount', 'tax_amount', 'gross_amount',
                  'converted_to_id', 'owner_id', 'department_id', 'version')}
    data['lines'] = lines
    return mask(data, ctx.user, {**PRICE_FIELDS, 'contract_terms': 'field.sales_price'})


def amounts(qty, unit_price, rate, decimals):
    net = round_amount(qty * unit_price, decimals)
    tax = round_amount(net * rate / 100, decimals)
    return {'net_amount': net, 'tax_amount': tax, 'gross_amount': net + tax}


def save_sale(ctx, body, doc=None):
    ctx.require('field.sales_price')
    partner = partner_snapshot(ctx.db, body.partner_id, 'customer')
    decimals = currency_decimals(ctx.db, body.currency_code)
    loc_id = body.location_id or stock_location(ctx.db)
    loc = location_snapshot(ctx.db, loc_id)
    if not loc['active'] or loc['kind'] != 'internal' or not loc['usable']:
        raise DomainError('invalid_stock_location', 'Sales require an active usable stock location', field='location_id')
    contract = contract_snapshot(ctx.db, body.contract_id, partner_id=body.partner_id, kind='sales') if body.contract_id else None
    if contract and contract['currency_code'] != body.currency_code:
        raise DomainError('contract_currency', 'Contract and order currencies must match', field='currency_code')
    if doc is None:
        doc = Sale(number=next_number(ctx, f'trade.{body.kind}', 'SQ' if body.kind == 'quote' else 'SO'),
                   owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(doc)
    else:
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Only draft or rejected sales documents may be changed')
        if doc.kind != body.kind:
            raise DomainError('kind_locked', 'Document kind cannot change', field='kind')
        check_version(doc, body.version)
        ctx.db.execute(SaleLine.__table__.delete().where(SaleLine.sale_id == doc.id))
    for name in ('kind', 'partner_id', 'currency_code', 'contract_id', 'customer_reference', 'delivery_date', 'note'):
        setattr(doc, name, getattr(body, name))
    doc.partner_name, doc.currency_decimals, doc.location_id = partner['name'], decimals, loc_id
    doc.payment_terms_days = body.payment_terms_days if body.payment_terms_days is not None else partner['payment_terms_days']
    doc.contract_terms, doc.status, doc.reject_reason = contract, 'draft', None
    ctx.db.flush()
    totals = {k: ZERO for k in ('net_amount', 'tax_amount', 'gross_amount')}
    for line in body.lines:
        product = product_snapshot(ctx.db, line.product_id)
        if round_qty(line.qty, product['uom_decimals']) != line.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        rate = tax_rate(ctx.db, line.tax_id)
        prices = amounts(line.qty, line.unit_price, rate, decimals)
        row = SaleLine(sale_id=doc.id, product_id=line.product_id, product_code=product['code'], product_name=product['name'], spec=product['spec'],
                product_kind=product['kind'], uom_code=product['uom_code'], uom_decimals=product['uom_decimals'], qty=line.qty,
                unit_price=line.unit_price, tax_id=line.tax_id, tax_rate=rate, **prices)
        ctx.db.add(row)
        for name, value in prices.items():
            totals[name] += value
    for name, value in totals.items():
        setattr(doc, name, value)
    ctx.db.flush()
    audit(ctx, 'TRADE', 'sale.save', doc.number, entity='trade.sale', entity_id=doc.id)
    return sale_out(ctx, doc)


def reserve_remaining(ctx, doc, rows):
    lock_stock(ctx.db, [r.product_id for r in rows if r.product_kind != 'service'])
    for row in rows:
        if row.product_kind == 'service':
            continue
        needed = remaining(row) - reservation_qty(ctx.db, 'TRADE', 'trade.order', doc.id, row.id)
        if needed > 0:
            reserve_stock(ctx, product_id=row.product_id, location_id=doc.location_id, qty=needed, origin_module='TRADE', origin_type='trade.order',
                          origin_id=doc.id, origin_line_id=row.id, reference=doc.number, partial=True)


def approve_sale(ctx, ident):
    doc = ctx.get(Sale, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Sales document is not pending approval')
    rows = sale_lines(ctx.db, ident)
    partner_snapshot(ctx.db, doc.partner_id, 'customer')
    for row in rows:
        product_snapshot(ctx.db, row.product_id, mark_used=True)
    doc.status = 'confirmed'
    doc.version += 1
    if doc.kind == 'order':
        reserve_remaining(ctx, doc, rows)
    audit(ctx, 'TRADE', 'sale.confirm', doc.number, entity='trade.sale', entity_id=ident)


def reject_sale(ctx, ident, reason):
    doc = ctx.get(Sale, ident, lock=True)
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def submit_sale(ctx, ident, version):
    doc = sale_doc(ctx, ident, 'trade.write', lock=True)
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected sales documents may be submitted')
    check_version(doc, version)
    doc.status = 'pending'
    approvals.submit(ctx, 'trade.sale', ident, doc.number, doc.partner_name, doc.gross_amount, doc.currency_code, doc.department_id)
    return sale_out(ctx, doc)


def refresh_status(db, doc):
    rows = sale_lines(db, doc.id)
    if all(remaining(r) == 0 for r in rows):
        doc.status = 'closed' if any(r.cancelled_qty or r.return_closed_qty for r in rows) else 'done'
    else:
        doc.status = 'partial' if any(r.delivered_qty for r in rows) else 'confirmed'


def convert_quote(ctx, ident, version):
    quote = sale_doc(ctx, ident, 'trade.write', lock=True)
    if quote.kind != 'quote' or quote.status != 'confirmed':
        raise InvalidState('Only confirmed quotations may become orders')
    check_version(quote, version)
    data = {k: getattr(quote, k) for k in ('partner_id', 'partner_name', 'currency_code', 'currency_decimals', 'location_id', 'contract_id', 'contract_terms',
              'customer_reference', 'payment_terms_days', 'delivery_date', 'note', 'net_amount', 'tax_amount', 'gross_amount')}
    doc = Sale(number=next_number(ctx, 'trade.order', 'SO'), kind='order', owner_id=ctx.user.user_id, department_id=ctx.user.department_id, **data)
    ctx.db.add(doc)
    ctx.db.flush()
    for row in sale_lines(ctx.db, quote.id):
        values = {k: getattr(row, k) for k in ('product_id', 'product_code', 'product_name', 'spec', 'product_kind', 'uom_code', 'uom_decimals', 'qty',
                   'unit_price', 'tax_id', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount')}
        ctx.db.add(SaleLine(sale_id=doc.id, **values))
    quote.converted_to_id, quote.status = doc.id, 'converted'
    ctx.db.flush()
    audit(ctx, 'TRADE', 'quote.convert', quote.number, entity='trade.sale', entity_id=quote.id, detail={'order_id': doc.id})
    return sale_out(ctx, doc)


def delivery_out(ctx, doc):
    rows = ctx.db.execute(select(DeliveryLine).where(DeliveryLine.delivery_id == doc.id).order_by(DeliveryLine.id)).scalars()
    data = {'id': doc.id, 'number': doc.number, 'sale_id': doc.sale_id, 'location_id': doc.location_id, 'status': doc.status,
            'posted_at': doc.posted_at, 'note': doc.note, 'version': doc.version, 'lines': []}
    for row in rows:
        line = ctx.db.get(SaleLine, row.order_line_id)
        data['lines'].append(mask({'id': row.id, 'order_line_id': row.order_line_id, 'product_id': line.product_id, 'product_code': line.product_code,
             'product_name': line.product_name, 'qty': row.qty, 'returned_qty': row.returned_qty, 'lot_code': row.lot_code,
             'move_ids': row.move_ids, 'unit_price': line.unit_price, 'net_amount': row.net_amount, 'tax_amount': row.tax_amount,
             'gross_amount': row.gross_amount}, ctx.user, PRICE_FIELDS))
    return data


def emit_source(ctx, doc, source, source_type, lines):
    emit(ctx, 'TRADE', 'settlement.source.confirmed', {'side': 'AR', 'partner_id': doc.partner_id, 'currency_code': doc.currency_code,
         'source_type': source_type, 'source_id': source.id, 'number': source.number, 'posted_date': clock.today().isoformat(),
         'payment_terms_days': doc.payment_terms_days, 'owner_id': doc.owner_id, 'department_id': doc.department_id, 'lines': lines},
         dedupe_key=f'{source_type}:{source.id}:settlement')


def source_line(line, row, qty, negative=False):
    sign = -1 if negative else 1
    return {'id': row.id, 'order_type': 'trade.order', 'order_id': line.sale_id, 'order_line_id': line.id, 'product_id': line.product_id,
            'description': line.product_name, 'qty': str(qty * sign), 'unit_price': str(line.unit_price), 'tax_rate': str(line.tax_rate),
            'net_amount': str(row.net_amount * sign), 'tax_amount': str(row.tax_amount * sign), 'gross_amount': str(row.gross_amount * sign)}


def deliver(ctx, ident, body):
    doc = sale_doc(ctx, ident, 'trade.deliver', lock=True)
    if doc.kind != 'order' or doc.status not in ('confirmed', 'partial'):
        raise InvalidState('Only open confirmed orders can be delivered')
    check_version(doc, body.version)
    rows = {r.id: r for r in sale_lines(ctx.db, ident)}
    if len(body.lines) != len({r.order_line_id for r in body.lines}) or any(r.order_line_id not in rows for r in body.lines):
        raise DomainError('invalid_delivery_lines', 'Delivery lines must belong to this order and be unique', field='lines')
    loc = location_snapshot(ctx.db, body.location_id)
    if not loc['active'] or loc['kind'] != 'internal' or not loc['usable']:
        raise DomainError('invalid_stock_location', 'Delivery requires an active usable stock location', field='location_id')
    lock_stock(ctx.db, [rows[r.order_line_id].product_id for r in body.lines if rows[r.order_line_id].product_kind != 'service'])
    shipment = Delivery(number=next_number(ctx, 'trade.delivery', 'SD'), sale_id=ident, location_id=body.location_id, posted_at=clock.now(),
                        note=body.note, owner_id=doc.owner_id, department_id=doc.department_id)
    ctx.db.add(shipment)
    ctx.db.flush()
    sources = []
    for item in body.lines:
        line = rows[item.order_line_id]
        if item.qty > remaining(line):
            raise Conflict('delivery_exceeds_remaining', 'Delivery exceeds the order balance', details={'remaining': remaining(line), 'line_id': line.id})
        if round_qty(item.qty, line.uom_decimals) != item.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        moves = []
        if line.product_kind != 'service':
            moves = consume(ctx, product_id=line.product_id, qty=item.qty, location_id=body.location_id, to_location_id=virtual_location(ctx.db, 'customer'),
                   origin_module='TRADE', origin_type='trade.delivery', origin_id=shipment.id, origin_line_id=line.id,
                   reservation_origin_type='trade.order', reservation_origin_id=ident, lot_code=item.lot_code, reference=shipment.number)
        if line.product_kind != 'service' and body.location_id != doc.location_id:
            release_stock(ctx, 'TRADE', 'trade.order', doc.id, line.id, qty=item.qty)
        prices = {}
        for name in ('net_amount', 'tax_amount', 'gross_amount'):
            total = getattr(line, name)
            prices[name] = round_amount(total * (line.delivered_qty + item.qty) / line.qty, doc.currency_decimals) - round_amount(total * line.delivered_qty / line.qty, doc.currency_decimals)
        entry = DeliveryLine(delivery_id=shipment.id, order_line_id=line.id, qty=item.qty, move_ids=[m['id'] for m in moves], lot_code=item.lot_code, **prices)
        ctx.db.add(entry)
        ctx.db.flush()
        line.delivered_qty += item.qty
        sources.append(source_line(line, entry, item.qty))
    refresh_status(ctx.db, doc)
    audit(ctx, 'TRADE', 'delivery.post', shipment.number, entity='trade.delivery', entity_id=shipment.id)
    emit_source(ctx, doc, shipment, 'trade.delivery', sources)
    return delivery_out(ctx, shipment)


def return_out(ctx, doc):
    rows = ctx.db.execute(select(ReturnLine).where(ReturnLine.return_id == doc.id).order_by(ReturnLine.id)).scalars()
    return {'id': doc.id, 'number': doc.number, 'delivery_id': doc.delivery_id, 'disposition': doc.disposition, 'reason': doc.reason, 'status': doc.status,
            'lines': [mask({k: getattr(r, k) for k in ('id', 'delivery_line_id', 'qty', 'move_ids', 'net_amount', 'tax_amount', 'gross_amount')},
                          ctx.user, PRICE_FIELDS) for r in rows]}


def return_delivery(ctx, ident, body):
    shipment = ctx.get(Delivery, ident, entity='sales_delivery')
    doc = sale_doc(ctx, shipment.sale_id, 'trade.deliver', lock=True)
    rows = {r.id: r for r in ctx.db.execute(select(DeliveryLine).where(DeliveryLine.delivery_id == ident)).scalars()}
    if len(body.lines) != len({r.delivery_line_id for r in body.lines}) or any(r.delivery_line_id not in rows for r in body.lines):
        raise DomainError('invalid_return_lines', 'Return lines must belong to this delivery and be unique', field='lines')
    lines = {r.id: r for r in sale_lines(ctx.db, doc.id)}
    lock_stock(ctx.db, [lines[rows[r.delivery_line_id].order_line_id].product_id for r in body.lines])
    returned = SalesReturn(number=next_number(ctx, 'trade.return', 'SR'), delivery_id=ident, disposition=body.disposition,
                           reason=body.reason, owner_id=doc.owner_id, department_id=doc.department_id)
    ctx.db.add(returned)
    ctx.db.flush()
    sources = []
    for item in body.lines:
        delivered = rows[item.delivery_line_id]
        line = lines[delivered.order_line_id]
        if item.qty > delivered.qty - delivered.returned_qty:
            raise Conflict('return_exceeds_delivered', 'Return exceeds the unreturned delivery quantity')
        if round_qty(item.qty, line.uom_decimals) != item.qty:
            raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
        moves, offset, left = [], delivered.returned_qty, item.qty
        for move_id in delivered.move_ids:
            original = movement(ctx.db, move_id)
            if offset >= original['qty']:
                offset -= original['qty']
                continue
            take = min(original['qty'] - offset, left)
            moves.append(return_stock(ctx, move_id=move_id, qty=take, origin_module='TRADE', origin_type='trade.return', origin_id=returned.id,
                                      origin_line_id=line.id, reference=returned.number, note=body.reason))
            left -= take
            offset = ZERO
            if left == 0:
                break
        prices = {}
        for name in ('net_amount', 'tax_amount', 'gross_amount'):
            total = getattr(delivered, name)
            prices[name] = round_amount(total * (delivered.returned_qty + item.qty) / delivered.qty, doc.currency_decimals) - round_amount(total * delivered.returned_qty / delivered.qty, doc.currency_decimals)
        entry = ReturnLine(return_id=returned.id, delivery_line_id=delivered.id, qty=item.qty, move_ids=[m['id'] for m in moves], **prices)
        ctx.db.add(entry)
        ctx.db.flush()
        delivered.returned_qty += item.qty
        line.returned_qty += item.qty
        if body.disposition == 'close':
            line.return_closed_qty += item.qty
        sources.append(source_line(line, entry, item.qty, negative=True))
    refresh_status(ctx.db, doc)
    doc.version += 1
    if body.disposition == 'replace':
        reserve_remaining(ctx, doc, list(lines.values()))
    audit(ctx, 'TRADE', 'return.post', returned.number, entity='trade.return', entity_id=returned.id, detail={'reason': body.reason})
    emit_source(ctx, doc, returned, 'trade.return', sources)
    return return_out(ctx, returned)


def cancel_remaining(ctx, ident, version, reason):
    doc = sale_doc(ctx, ident, 'trade.write', lock=True)
    if doc.kind != 'order' or doc.status not in ('confirmed', 'partial'):
        raise InvalidState('Only open confirmed orders have a balance to cancel')
    check_version(doc, version)
    rows = sale_lines(ctx.db, ident)
    lock_stock(ctx.db, [r.product_id for r in rows])
    release_stock(ctx, 'TRADE', 'trade.order', ident)
    for row in rows:
        row.cancelled_qty += remaining(row)
    refresh_status(ctx.db, doc)
    audit(ctx, 'TRADE', 'sale.cancel_remaining', doc.number, entity='trade.sale', entity_id=ident, detail={'reason': reason})
    return sale_out(ctx, doc)


def contract_out(ctx, doc):
    data = {k: getattr(doc, k) for k in ('id', 'number', 'kind', 'partner_id', 'partner_name', 'title', 'currency_code', 'payment_terms_days', 'terms',
                                       'start_date', 'end_date', 'status', 'reject_reason', 'owner_id', 'department_id', 'version')}
    return mask(data, ctx.user, {'terms': 'field.quote' if doc.kind == 'purchase' else 'field.sales_price'})


def save_contract(ctx, body, doc=None):
    partner = partner_snapshot(ctx.db, body.partner_id, 'customer' if body.kind == 'sales' else 'supplier')
    currency_decimals(ctx.db, body.currency_code)
    if body.start_date and body.end_date and body.end_date < body.start_date:
        raise DomainError('invalid_contract_dates', 'Contract end must be on or after the start', field='end_date')
    if doc is None:
        doc = Contract(number=next_number(ctx, 'trade.contract', 'CT'), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(doc)
    else:
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Only draft or rejected contracts can be edited')
        check_version(doc, body.version)
    for name, value in body.model_dump(exclude={'version'}).items():
        setattr(doc, name, value)
    doc.partner_name, doc.status = partner['name'], 'draft'
    ctx.db.flush()
    audit(ctx, 'TRADE', 'contract.save', doc.number, entity='trade.contract', entity_id=doc.id)
    return contract_out(ctx, doc)


def approve_contract(ctx, ident):
    doc = ctx.get(Contract, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Contract is not pending approval')
    doc.status = 'confirmed'
    doc.version += 1


def reject_contract(ctx, ident, reason):
    doc = ctx.get(Contract, ident, lock=True)
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def sale_attachment(ctx, ident, write):
    perm = 'trade.write' if write else 'trade.read'
    ctx.require(perm)
    doc = sale_doc(ctx, ident, perm)
    if write and doc.status not in ('draft', 'rejected'):
        raise InvalidState('Confirmed or pending documents cannot have attachments changed')
    if not write:
        ctx.require('field.sales_price')


def contract_attachment(ctx, ident, write):
    perm = 'trade.write' if write else 'trade.read'
    ctx.require(perm)
    doc = ctx.get(Contract, ident)
    check_scope(doc, ctx.user, perm)
    if write and doc.status not in ('draft', 'rejected'):
        raise InvalidState('Confirmed or pending contracts cannot have attachments changed')
    if not write:
        ctx.require('field.quote' if doc.kind == 'purchase' else 'field.sales_price')
