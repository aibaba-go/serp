from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text

from ...kernel import approvals, clock
from ...kernel.context import check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.plugin import registry
from ...kernel.services import audit, get_setting
from ..master.contracts import convert_qty, currency_decimals, partner_snapshot, product_snapshot, round_amount, round_qty, tax_rate
from .models import Award, Estimate, Package, Quote

ZERO = Decimal(0)
Q6 = Decimal('0.000001')


def lock(ctx):
    ctx.db.execute(text('SELECT pg_advisory_xact_lock(734200034)'))


def package_doc(ctx, ident, perm='rfq.read'):
    doc = ctx.get(Package, ident)
    check_scope(doc, ctx.user, perm)
    return doc


def package_out(ctx, doc):
    result = {key: getattr(doc, key) for key in ('id', 'code', 'revision', 'source_id', 'title', 'base_currency', 'status', 'version', 'note', 'reason')}
    result['lines'] = [{**line, 'product': mask(deepcopy(line['product']), ctx.user, {'standard_cost': 'field.cost', 'sales_price': 'field.sales_price'})} for line in doc.lines]
    return result


def require_version(doc, version):
    if doc.version != version:
        raise Conflict('version_conflict', 'Quotation scope changed; reload and retry')


def unique(rows, key, field):
    if len({getattr(row, key) for row in rows}) != len(rows):
        raise DomainError('rfq_duplicate_key', 'Stable identities must be unique', field=field)


def save_package(ctx, body, ident=None):
    lock(ctx)
    unique(body.lines, 'key', 'lines')
    lines = []
    for line in body.lines:
        item = product_snapshot(ctx.db, line.product_id, mark_used=True)
        if round_qty(line.qty, item['uom_decimals']) != line.qty:
            raise DomainError('qty_precision', 'Scope quantity exceeds product unit precision', field='qty')
        lines.append(jsonable_encoder({**line.model_dump(), 'product': item}))
    if ident:
        doc = package_doc(ctx, ident, 'rfq.write')
        ctx.db.refresh(doc)
        if doc.status != 'draft':
            raise InvalidState('Published scope is immutable; derive a revision')
        check_version(doc, body.version)
    else:
        base = get_setting(ctx, 'company.base_currency')
        currency_decimals(ctx.db, base)
        doc = Package(code=body.code, base_currency=base, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    doc.title, doc.lines, doc.note = body.title, lines, body.note
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'RFQ', 'scope.save', doc.code, entity='rfq.package', entity_id=doc.id)
    return package_out(ctx, doc)


def publish(ctx, ident, body):
    lock(ctx)
    doc = package_doc(ctx, ident, 'rfq.write')
    ctx.db.refresh(doc)
    check_version(doc, body.version)
    if doc.status != 'draft':
        raise InvalidState('Only draft scope can be published')
    doc.status = 'published'
    audit(ctx, 'RFQ', 'scope.publish', doc.code, entity='rfq.package', entity_id=ident)
    return package_out(ctx, doc)


def derive(ctx, ident, body):
    lock(ctx)
    source = package_doc(ctx, ident, 'rfq.write')
    require_version(source, body.version)
    if source.status != 'published':
        raise InvalidState('Derive from a published scope')
    revision = ctx.db.execute(select(func.max(Package.revision)).where(Package.code == source.code)).scalar_one() + 1
    doc = Package(code=source.code, revision=revision, source_id=ident, title=source.title, lines=deepcopy(source.lines), base_currency=source.base_currency,
        note=source.note, reason=body.reason, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'RFQ', 'scope.derive', doc.code, entity='rfq.package', entity_id=doc.id, detail={'source_id': ident, 'reason': body.reason})
    return package_out(ctx, doc)


def normalize(ctx, doc, body):
    currency_decimals(ctx.db, body.currency_code)
    decimals = currency_decimals(ctx.db, doc.base_currency)
    if body.currency_code == doc.base_currency and body.exchange_rate not in (None, Decimal(1)):
        raise DomainError('exchange_rate', 'Base currency exchange rate must be one', field='exchange_rate')
    rate = Decimal(1) if body.currency_code == doc.base_currency else body.exchange_rate
    scope = {line['key']: line for line in doc.lines}
    result = {key: {'key': key, 'qty': ZERO, 'amount': ZERO, 'sources': [], 'complete': True} for key in scope}
    unique(body.lines, 'source_key', 'lines')
    unique(body.fees, 'key', 'fees')
    for line in body.lines:
        unique(line.targets, 'key', 'targets')
        tax = tax_rate(ctx.db, line.tax_id)
        for target in line.targets:
            if target.key not in scope:
                raise DomainError('rfq_unknown_scope', 'Supplier mapping refers to an unknown scope line', field='key')
            item = scope[target.key]['product']
            if round_qty(target.qty, item['uom_decimals']) != target.qty:
                raise DomainError('qty_precision', 'Mapping quantity exceeds product unit precision', field='qty')
            factor = convert_qty(ctx.db, Decimal(1), item['uom_id'], line.uom_id)
            complete = rate is not None and line.unit_price is not None and line.tax_recoverable is not None and not (line.alternative or '').strip()
            net = target.qty * factor * line.unit_price if line.unit_price is not None else None
            amount = round_amount(net * (1 + (ZERO if line.tax_recoverable else tax) / 100) * rate, decimals) if complete else None
            entry = result[target.key]
            entry['qty'] += target.qty
            entry['complete'] = entry['complete'] and complete
            if amount is not None:
                entry['amount'] += amount
            entry['sources'].append(jsonable_encoder({'source_key': line.source_key, 'qty': target.qty, 'quote_qty': target.qty * factor,
                'unit_price': line.unit_price, 'uom_id': line.uom_id, 'tax_id': line.tax_id, 'alternative': line.alternative,
                'basis': {'uom_factor': factor, 'exchange_rate': rate, 'tax_rate': tax, 'tax_recoverable': line.tax_recoverable, 'currency_code': body.currency_code}, 'amount': amount}))
    for key, row in result.items():
        row['complete'] = row['complete'] and row['qty'] == Decimal(scope[key]['qty'])
        if row['qty'] > Decimal(scope[key]['qty']):
            raise DomainError('rfq_mapping_exceeds_scope', 'Supplier mappings exceed the requested quantity', field='qty')
        if not row['complete']:
            row['amount'] = None
        row['basis'] = row['sources'][0]['basis'] if len(row['sources']) == 1 else None
    fees = []
    for fee in body.fees:
        if fee.product_id:
            item = product_snapshot(ctx.db, fee.product_id, mark_used=True)
            if not item['is_service']:
                raise DomainError('rfq_fee_product', 'Extra fees must map to service products', field='product_id')
        fees.append(jsonable_encoder({**fee.model_dump(), 'base_amount': round_amount(fee.amount * rate, decimals) if rate is not None else None}))
    fee_amount = sum((Decimal(fee['base_amount']) for fee in fees), ZERO) if rate is not None else None
    complete = all(row['complete'] for row in result.values()) and fee_amount is not None and not (body.deviations or '').strip()
    return jsonable_encoder({'lines': list(result.values()), 'fees': fees, 'fees_amount': fee_amount,
        'total_amount': sum((row['amount'] for row in result.values()), ZERO) + fee_amount if complete else None,
        'base_currency': doc.base_currency, 'exchange_rate': rate, 'scope_revision': doc.revision, 'scope_version': doc.version,
        'payment_terms_days': body.payment_terms_days, 'delivery_days': body.delivery_days, 'warranty': body.warranty, 'deviations': body.deviations})


def save_quote(ctx, ident, body):
    lock(ctx)
    doc = package_doc(ctx, ident, 'rfq.write')
    require_version(doc, body.package_version)
    if doc.status != 'published':
        raise InvalidState('Receive quotes against published scope only')
    partner = partner_snapshot(ctx.db, body.partner_id, 'supplier')
    basis = normalize(ctx, doc, body)
    latest = ctx.db.execute(select(func.max(Quote.round)).where(Quote.package_id == ident, Quote.partner_id == body.partner_id)).scalar_one() or 0
    row = Quote(package_id=ident, partner_id=body.partner_id, partner=jsonable_encoder(partner), round=latest + 1, valid_until=body.valid_until,
        raw=jsonable_encoder(body.model_dump()), comparison=basis)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'RFQ', 'quote.receive', doc.code, entity='rfq.quote', entity_id=row.id, detail={'partner_id': body.partner_id, 'round': row.round})
    return quote_out(row)


def quote_out(row):
    return {key: getattr(row, key) for key in ('id', 'package_id', 'partner_id', 'partner', 'round', 'valid_until', 'raw', 'comparison')}


def quote_rows(ctx, doc):
    rows = ctx.db.execute(select(Quote).where(Quote.package_id == doc.id).order_by(Quote.id)).scalars().all()
    latest = {}
    for row in rows:
        latest[row.partner_id] = row.id
    return rows, latest


def comparison(ctx, doc):
    rows, latest = quote_rows(ctx, doc)
    estimates = ctx.db.execute(select(Estimate).where(Estimate.package_id == doc.id).order_by(Estimate.id)).scalars().all()
    fill = {line['key']: {'estimate_id': row.id, 'unit_amount': line['base_unit_amount']} for row in estimates if row.status == 'approved' for line in row.lines}
    quotes = []
    for row in rows:
        value = {**quote_out(row), **row.comparison, 'latest': latest[row.partner_id] == row.id, 'expired': row.valid_until < clock.today()}
        value['estimate_sources'] = []
        total, complete = ZERO, not (row.raw.get('deviations') or '').strip() and row.comparison['fees_amount'] is not None
        for line in row.comparison['lines']:
            if line['complete']:
                total += Decimal(line['amount'])
            elif line['qty'] == '0' and line['key'] in fill:
                source = fill[line['key']]
                qty = next(Decimal(scope['qty']) for scope in doc.lines if scope['key'] == line['key'])
                total += Decimal(source['unit_amount']) * qty
                value['estimate_sources'].append({'key': line['key'], **source})
            else:
                complete = False
        value['estimated_total_amount'] = total + Decimal(row.comparison['fees_amount']) if complete else None
        quotes.append(value)
    awards = ctx.db.execute(select(Award).where(Award.package_id == doc.id).order_by(Award.id)).scalars().all()
    return {'package': package_out(ctx, doc), 'quotes': quotes, 'awards': [award_out(ctx, row) for row in awards],
        'estimates': [estimate_out(row) for row in estimates], 'qualification': 'Current valid complete mapped lines only; estimates are not supplier commitments'}


def save_estimate(ctx, ident, body):
    lock(ctx)
    doc = package_doc(ctx, ident, 'rfq.write')
    require_version(doc, body.package_version)
    if doc.status != 'published':
        raise InvalidState('Estimate a published scope only')
    unique(body.lines, 'key', 'lines')
    currency_decimals(ctx.db, body.currency_code)
    if body.currency_code == doc.base_currency and body.exchange_rate not in (None, Decimal(1)):
        raise DomainError('exchange_rate', 'Base currency exchange rate must be one', field='exchange_rate')
    rate = Decimal(1) if body.currency_code == doc.base_currency else body.exchange_rate
    if rate is None:
        raise DomainError('rfq_estimate_rate', 'Comparison estimate requires an explicit exchange rate')
    scope = {line['key']: line for line in doc.lines}
    lines = []
    for line in body.lines:
        if line.key not in scope:
            raise DomainError('rfq_unknown_scope', 'Estimate refers to an unknown scope line')
        lines.append(jsonable_encoder({**line.model_dump(), 'base_unit_amount': line.unit_amount * rate}))
    row = Estimate(package_id=ident, lines=lines, reason=body.reason, basis=jsonable_encoder({'currency_code': body.currency_code,
        'exchange_rate': rate, 'base_currency': doc.base_currency, 'scope_revision': doc.revision, 'scope_version': doc.version}),
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'RFQ', 'estimate.save', doc.code, entity='rfq.estimate', entity_id=row.id, detail={'reason': body.reason})
    return estimate_out(row)


def estimate_doc(ctx, ident, perm='rfq.read'):
    row = ctx.get(Estimate, ident)
    check_scope(row, ctx.user, perm)
    package_doc(ctx, row.package_id, perm)
    return row


def estimate_out(row):
    return {key: getattr(row, key) for key in ('id', 'package_id', 'lines', 'basis', 'status', 'reason', 'version')}


def submit_estimate(ctx, ident, body):
    lock(ctx)
    row = estimate_doc(ctx, ident, 'rfq.write')
    ctx.db.refresh(row)
    check_version(row, body.version)
    if row.status not in ('draft', 'rejected'):
        raise InvalidState('Submit a draft estimate')
    row.status = 'pending'
    doc = package_doc(ctx, row.package_id)
    amount = sum((Decimal(line['base_unit_amount']) * next(Decimal(scope['qty']) for scope in doc.lines if scope['key'] == line['key']) for line in row.lines), ZERO)
    approvals.submit(ctx, 'rfq.estimate', ident, f'RFQ-ESTIMATE-{ident}', 'Missing-scope comparison estimate', amount, doc.base_currency, row.department_id)
    return estimate_out(row)


def approve_estimate(ctx, ident):
    ctx.require('rfq.approve', 'field.quote')
    row = estimate_doc(ctx, ident, 'rfq.approve')
    if row.status != 'pending':
        raise InvalidState('Estimate is not pending approval')
    row.status, row.version = 'approved', row.version + 1
    audit(ctx, 'RFQ', 'estimate.approve', f'RFQ-ESTIMATE-{ident}', entity='rfq.estimate', entity_id=ident)


def reject_estimate(ctx, ident, reason):
    row = ctx.get(Estimate, ident)
    row.status, row.version = 'rejected', row.version + 1


def attachment_owner(ctx, ident, write):
    perm = 'rfq.write' if write else 'rfq.read'
    ctx.require(perm)
    lock(ctx) if write else None
    doc = package_doc(ctx, ident, perm)
    ctx.db.refresh(doc)
    if write and doc.status != 'draft':
        raise InvalidState('Published technical attachments are immutable; derive a new scope')


def qualified(ctx, doc, quote):
    if quote.package_id != doc.id:
        raise DomainError('rfq_quote_scope', 'Quote belongs to another scope')
    _, latest = quote_rows(ctx, doc)
    if quote.valid_until < clock.today() or latest.get(quote.partner_id) != quote.id:
        raise Conflict('rfq_quote_not_current', 'Use the latest unexpired supplier quote')
    if (quote.raw.get('deviations') or '').strip():
        raise Conflict('rfq_deviation_unresolved', 'Resolve technical or commercial deviations in a new supplier round')
    return {line['key']: line for line in quote.comparison['lines']}


def save_award(ctx, ident, body):
    lock(ctx)
    doc = package_doc(ctx, ident, 'rfq.write')
    require_version(doc, body.package_version)
    if doc.status != 'published':
        raise InvalidState('Select against published scope')
    bid = ctx.get(Quote, body.quote_id)
    lines = qualified(ctx, doc, bid)
    unique(body.lines, 'key', 'lines')
    rows, latest = quote_rows(ctx, doc)
    chosen = []
    non_lowest = False
    for target in body.lines:
        line = lines.get(target.key)
        if not line or not line['complete']:
            raise Conflict('rfq_scope_incomplete', 'Missing or unqualified supplier coverage cannot be awarded')
        if target.qty > Decimal(line['qty']):
            raise DomainError('rfq_award_qty', 'Award exceeds supplier scope', field='qty')
        item = next(row['product'] for row in doc.lines if row['key'] == target.key)
        if round_qty(target.qty, item['uom_decimals']) != target.qty:
            raise DomainError('qty_precision', 'Award quantity exceeds product unit precision', field='qty')
        candidates = [Decimal(entry['amount']) for row in rows if latest[row.partner_id] == row.id and row.valid_until >= clock.today() and not (row.raw.get('deviations') or '').strip()
            for entry in row.comparison['lines'] if entry['key'] == target.key and entry['complete']]
        non_lowest = non_lowest or Decimal(line['amount']) > min(candidates)
        chosen.append(jsonable_encoder({**target.model_dump(), 'product': item, 'unit_amount': Decimal(line['amount']) / Decimal(line['qty']), 'supplier_line': line}))
    if non_lowest and not body.reason.strip():
        raise DomainError('rfq_non_lowest_reason', 'Non-lowest supplier selection requires a reason', field='reason')
    total = sum((Decimal(row['qty']) * Decimal(row['unit_amount']) for row in chosen), ZERO)
    quoted_total = sum((Decimal(row['amount']) for row in bid.comparison['lines'] if row['complete']), ZERO)
    if bid.comparison['fees'] and quoted_total == 0:
        raise DomainError('rfq_fee_allocation', 'Nonzero quote value is required for proportional extra-fee allocation')
    share = total / quoted_total if quoted_total else ZERO
    basis = jsonable_encoder({'quote': quote_out(bid), 'non_lowest': non_lowest, 'amount': total,
        'fees_share': share, 'fees_amount': Decimal(bid.comparison['fees_amount']) * share, 'base_currency': doc.base_currency,
        'scope_revision': doc.revision, 'scope_version': doc.version})
    row = Award(package_id=ident, quote_id=bid.id, lines=chosen, basis=basis, reason=body.reason, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'RFQ', 'award.select', doc.code, entity='rfq.award', entity_id=row.id, detail={'reason': body.reason, 'non_lowest': non_lowest})
    return award_out(ctx, row)


def award_doc(ctx, ident, perm='rfq.read'):
    row = ctx.get(Award, ident)
    check_scope(row, ctx.user, perm)
    package_doc(ctx, row.package_id, perm)
    return row


def award_out(ctx, row):
    result = {key: getattr(row, key) for key in ('id', 'package_id', 'quote_id', 'basis', 'reason', 'status', 'version', 'contract_id', 'order_id')}
    result['lines'] = [{**line, 'product': mask(deepcopy(line['product']), ctx.user, {'standard_cost': 'field.cost', 'sales_price': 'field.sales_price'})} for line in row.lines]
    return result


def reserve(ctx, row, perm='rfq.write'):
    doc = package_doc(ctx, row.package_id, perm)
    bid = ctx.get(Quote, row.quote_id)
    qualified(ctx, doc, bid)
    scope = {line['key']: Decimal(line['qty']) for line in doc.lines}
    others = ctx.db.execute(select(Award).where(Award.package_id == doc.id, Award.id != row.id, Award.status.in_(('pending', 'approved', 'converted')))).scalars().all()
    used = {key: ZERO for key in scope}
    for selected in [*others, row]:
        for line in selected.lines:
            used[line['key']] += Decimal(line['qty'])
    if any(used[key] > scope[key] for key in scope):
        raise Conflict('rfq_scope_committed', 'Another pending or approved award already reserves this scope quantity')


def submit_award(ctx, ident, body):
    lock(ctx)
    row = award_doc(ctx, ident, 'rfq.write')
    ctx.db.refresh(row)
    check_version(row, body.version)
    if row.status not in ('draft', 'rejected'):
        raise InvalidState('Submit a draft or rejected supplier award')
    reserve(ctx, row)
    row.status = 'pending'
    approvals.submit(ctx, 'rfq.award', ident, f'RFQ-AWARD-{ident}', 'Supplier award', Decimal(row.basis['amount']) + Decimal(row.basis['fees_amount']), row.basis['base_currency'], row.department_id)
    return award_out(ctx, row)


def approve(ctx, ident):
    ctx.require('rfq.approve', 'field.quote')
    lock(ctx)
    row = award_doc(ctx, ident, 'rfq.approve')
    if row.status != 'pending':
        raise InvalidState('Award is not pending approval')
    reserve(ctx, row, 'rfq.approve')
    row.status, row.version = 'approved', row.version + 1
    audit(ctx, 'RFQ', 'award.approve', f'RFQ-AWARD-{ident}', entity='rfq.award', entity_id=ident)


def reject(ctx, ident, reason):
    lock(ctx)
    row = ctx.get(Award, ident)
    row.status, row.version = 'rejected', row.version + 1


def convert_award(ctx, ident, body):
    lock(ctx)
    row = award_doc(ctx, ident, 'rfq.write')
    ctx.db.refresh(row)
    check_version(row, body.version)
    if row.status != 'approved':
        raise InvalidState('Convert an approved award once only')
    if not registry.get('PURCHASE') or not registry.get('TRADE'):
        raise InvalidState('Purchase and trade modules are required for controlled draft conversion')
    if get_setting(ctx, 'company.base_currency') != row.basis['base_currency']:
        raise Conflict('rfq_currency_basis_changed', 'Company base currency differs from the frozen supplier selection basis')
    bid = row.basis['quote']
    if clock.today().isoformat() > bid['valid_until']:
        raise Conflict('rfq_quote_expired', 'Selected supplier quote has expired')
    lines = []
    for line in row.lines:
        for source in line['supplier_line']['sources']:
            qty = Decimal(source['qty']) * Decimal(line['qty']) / Decimal(line['supplier_line']['qty'])
            price = Decimal(source['unit_price']) * Decimal(source['basis']['uom_factor'])
            if round_qty(qty, line['product']['uom_decimals']) != qty or price.quantize(Q6) != price:
                raise DomainError('rfq_conversion_precision', 'Split supplier quantities or normalized prices cannot be represented exactly; obtain a revised supplier quote')
            lines.append({'product_id': line['product']['id'], 'qty': qty, 'unit_price': price, 'tax_id': source['tax_id']})
    for fee in bid['comparison']['fees']:
        amount = Decimal(fee['amount']) * Decimal(row.basis['fees_share'])
        if not amount:
            continue
        if not fee['product_id'] or amount.quantize(Q6) != amount:
            raise DomainError('rfq_fee_mapping_required', 'Extra fees need service-product mapping and exactly representable allocation before conversion')
        lines.append({'product_id': fee['product_id'], 'qty': Decimal(1), 'unit_price': amount, 'tax_id': None})
    terms = bid['raw']
    from ..trade.contracts import create_contract_draft
    from ..purchase.contracts import create_awarded_order
    contract = create_contract_draft(ctx, {'kind': 'purchase', 'partner_id': bid['partner_id'], 'title': f'RFQ award {ident}', 'currency_code': terms['currency_code'],
        'payment_terms_days': terms['payment_terms_days'], 'terms': f'RFQ award {ident}; scope revision {row.basis["scope_revision"]}. ' + body.reason})
    order = create_awarded_order(ctx, {'partner_id': bid['partner_id'], 'currency_code': terms['currency_code'], 'exchange_rate': bid['comparison']['exchange_rate'],
        'payment_terms_days': terms['payment_terms_days'], 'supplier_reference': f'RFQ-AWARD-{ident}',
        'note': f'RFQ award {ident}; contract draft {contract["id"]}; no external commitment. ' + body.reason, 'lines': lines})
    row.contract_id, row.order_id, row.status = contract['id'], order['id'], 'converted'
    audit(ctx, 'RFQ', 'award.convert', f'RFQ-AWARD-{ident}', entity='rfq.award', entity_id=ident,
        detail={'contract_id': row.contract_id, 'order_id': row.order_id, 'reason': body.reason})
    return award_out(ctx, row)
