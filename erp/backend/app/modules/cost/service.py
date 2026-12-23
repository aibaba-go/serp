from decimal import Decimal, ROUND_DOWN

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text

from ...kernel import approvals
from ...kernel.context import check_scope, check_version
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.plugin import registry
from ...kernel.services import audit, get_setting
from ..master.contracts import currency_decimals, product_snapshot, tax_rate
from . import engine
from .models import CostObject, Fact, Forecast, Snapshot

ZERO = Decimal(0)
Q6 = Decimal('0.000001')


def lock(ctx):
    ctx.db.execute(text('SELECT pg_advisory_xact_lock(734200035)'))


def unique(rows, key):
    if len({getattr(row, key) for row in rows}) != len(rows):
        raise DomainError('cost_duplicate', 'Cost identities must be unique', field=key)


def object_doc(ctx, ident, perm='cost.read'):
    row = ctx.get(CostObject, ident)
    check_scope(row, ctx.user, perm)
    return row


def writing(ctx, ident, body):
    lock(ctx)
    row = object_doc(ctx, ident, 'cost.write')
    ctx.db.refresh(row)
    check_version(row, body.version)
    return row


def object_summary(row):
    return {key: getattr(row, key) for key in ('id', 'code', 'title', 'base_currency', 'lines', 'version')}


def fact_out(row):
    return {key: getattr(row, key) for key in ('id', 'object_id', 'key', 'source_key', 'kind', 'qty', 'amount', 'currency_code',
        'reason', 'basis', 'reverses_id', 'adjusts_id', 'expense_id', 'created_at')}


def snapshot_out(row):
    return {key: getattr(row, key) for key in ('id', 'object_id', 'kind', 'basis', 'reason', 'status', 'version', 'created_at')}


def forecast_out(row):
    return {key: getattr(row, key) for key in ('id', 'object_id', 'reason', 'basis', 'created_at')}


def facts(ctx, ident):
    return list(ctx.db.execute(select(Fact).where(Fact.object_id == ident).order_by(Fact.id)).scalars())


def snapshots(ctx, ident):
    return list(ctx.db.execute(select(Snapshot).where(Snapshot.object_id == ident).order_by(Snapshot.id)).scalars())


def budgets(rows):
    original = next((Decimal(row.basis['total_amount']) for row in rows if row.kind == 'budget' and row.status == 'approved'), None)
    current = original + sum((Decimal(row.basis['total_amount']) for row in rows if row.kind == 'change' and row.status == 'approved'), ZERO) if original is not None else None
    return original, current


def object_out(ctx, row):
    result = object_summary(row)
    entries, versions = facts(ctx, row.id), snapshots(ctx, row.id)
    result['facts'], result['snapshots'] = [fact_out(fact) for fact in entries], [snapshot_out(value) for value in versions]
    result['forecasts'] = [forecast_out(value) for value in ctx.db.execute(select(Forecast).where(Forecast.object_id == row.id).order_by(Forecast.id)).scalars()]
    actual = [value for value in entries if value.key is not None]
    result['actual_amount'] = sum((value.amount for value in actual), ZERO) if all(value.amount is not None for value in actual) else None
    result['known_actual_amount'] = sum((value.amount for value in actual if value.amount is not None), ZERO)
    unallocated = sum((value.amount for value in entries if value.key is None and value.amount is not None), ZERO) - sum((value.amount for value in entries if value.expense_id is not None and value.amount is not None), ZERO)
    result['unallocated_amount'] = unallocated
    result['original_budget'], result['approved_budget'] = budgets(versions)
    result['over_budget'] = result['approved_budget'] is not None and result['known_actual_amount'] > result['approved_budget']
    return result


def create(ctx, body):
    unique(body.lines, 'key')
    base = get_setting(ctx, 'company.base_currency')
    currency_decimals(ctx.db, base)
    for line in body.lines:
        if line.product_id:
            product_snapshot(ctx.db, line.product_id, mark_used=True)
    row = CostObject(code=body.code, title=body.title, lines=jsonable_encoder(body.lines), base_currency=base,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'object.create', row.code, entity='cost.object', entity_id=row.id)
    return object_out(ctx, row)


def from_bom(ctx, body):
    if not registry.get('BOM'):
        raise InvalidState('BOM is not installed')
    from hashlib import sha256
    import json
    from ..bom.contracts import material_requirements, technical_snapshot
    from .api import ObjectIn
    snapshot = technical_snapshot(ctx, body.revision_id)
    expanded = material_requirements(snapshot, body.qty, batches=body.batches)
    if not expanded['leaves'] or len(expanded['leaves']) > 200:
        raise DomainError('cost_bom_size', 'A cost object requires one to 200 expanded material lines')
    rows = [{**line, 'cost_key': sha256(json.dumps(line['path']).encode()).hexdigest()[:60]} for line in expanded['leaves']]
    scopes = [{'key': line['cost_key'], 'name': line['name'], 'category': 'material', 'qty': line['qty'], 'product_id': line['product_id']} for line in rows]
    prices = [{'key': line['cost_key'], 'qty': line['qty'], 'category': 'material', 'unit_price': line['unit_cost'],
        'exchange_rate': Decimal(1), 'tax_recoverable': True, 'price_source': f'bom.revision:{body.revision_id}',
        'price_version': str(snapshot['revision']), 'path': line['path']} for line in rows]
    route = None
    if body.route_revision_id:
        if not registry.get('ROUTE'):
            raise InvalidState('Routing is not installed')
        from ..route.contracts import technical_snapshot as routing_snapshot
        route = routing_snapshot(ctx, body.route_revision_id)
        if route['product_id'] != snapshot['product']['id']:
            raise DomainError('cost_route_product', 'Routing and BOM must refer to the same output product')
        for operation in route['operations']:
            minutes = (Decimal(operation['setup_minutes']) * body.batches + Decimal(operation['unit_minutes']) * body.qty).quantize(Q6)
            if not minutes:
                continue
            key = sha256(f'route:{route["revision_id"]}:{operation["key"]}'.encode()).hexdigest()[:60]
            scopes.append({'key': key, 'name': operation['name'], 'category': 'labor', 'qty': minutes})
            prices.append({'key': key, 'qty': minutes, 'category': 'labor',
                'unit_price': Decimal(operation['hourly_rate']) / 60 if operation['hourly_rate'] is not None else None,
                'exchange_rate': Decimal(1), 'tax_recoverable': True, 'price_source': f'route.revision:{route["revision_id"]}',
                'price_version': str(route['revision']), 'quantity_unit': 'minute', 'operation_key': operation['key']})
    doc = create(ctx, ObjectIn.model_validate({'code': body.code, 'title': body.title, 'lines': scopes}))
    basis = engine.estimate([{**line, 'currency_code': doc['base_currency']} for line in prices])
    if route:
        basis['route_basis'] = route
    basis.update(base_currency=doc['base_currency'], scope_version=doc['version'], bom_basis={
        'revision_id': body.revision_id, 'qty': body.qty, 'batches': body.batches, 'cost_basis': expanded['cost_basis']})
    saved = Snapshot(object_id=doc['id'], kind='estimate', basis=jsonable_encoder(basis), reason=body.reason)
    ctx.db.add(saved)
    ctx.db.flush()
    audit(ctx, 'COST', 'bom.estimate', doc['code'], entity='cost.snapshot', entity_id=saved.id,
        detail={'revision_id': body.revision_id, 'reason': body.reason})
    return object_out(ctx, object_doc(ctx, doc['id']))


def save_snapshot(ctx, ident, body):
    doc = writing(ctx, ident, body)
    unique(body.lines, 'key')
    versions = snapshots(ctx, ident)
    if body.kind == 'budget' and any(row.kind == 'budget' and row.status in ('pending', 'approved') for row in versions):
        raise Conflict('cost_original_budget', 'Original approved or pending budget already exists')
    if body.kind == 'change' and budgets(versions)[0] is None:
        raise InvalidState('Approve the original budget before creating changes')
    scope = {line['key']: line for line in doc.lines}
    lines = []
    for value in body.lines:
        if value.key not in scope:
            raise DomainError('cost_scope', 'Price refers to an unknown cost scope')
        currency_decimals(ctx.db, value.currency_code)
        if value.currency_code == doc.base_currency and value.exchange_rate not in (None, Decimal(1)):
            raise DomainError('exchange_rate', 'Base currency exchange rate must be one')
        rate = Decimal(1) if value.currency_code == doc.base_currency else value.exchange_rate
        if len({tier.min_qty for tier in value.tiers}) != len(value.tiers):
            raise DomainError('cost_tiers', 'Tier quantities must be unique')
        lines.append({**scope[value.key], **value.model_dump(), 'exchange_rate': rate, 'tax_rate': tax_rate(ctx.db, value.tax_id)})
    if body.kind != 'change':
        for key, line in scope.items():
            if key not in {value.key for value in body.lines}:
                lines.append({**line, 'unit_price': None})
    basis = engine.estimate(lines)
    if body.direction == 'decrease':
        if body.kind != 'change':
            raise DomainError('cost_budget_direction', 'Only approved-budget changes can decrease costs')
        basis['known_amount'] = -basis['known_amount']
        if basis['total_amount'] is not None:
            basis['total_amount'] = -basis['total_amount']
        for line in basis['lines']:
            if line['amount'] is not None:
                line['amount'] = -line['amount']
    basis = jsonable_encoder({**basis, 'direction': body.direction, 'base_currency': doc.base_currency, 'scope_version': body.version})
    row = Snapshot(object_id=ident, kind=body.kind, basis=basis, reason=body.reason)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'snapshot.save', doc.code, entity='cost.snapshot', entity_id=row.id, detail={'kind': body.kind, 'reason': body.reason})
    return snapshot_out(row)


def snapshot_doc(ctx, ident, perm='cost.read'):
    row = ctx.get(Snapshot, ident)
    object_doc(ctx, row.object_id, perm)
    return row


def submit(ctx, ident, body):
    lock(ctx)
    row = snapshot_doc(ctx, ident, 'cost.write')
    ctx.db.refresh(row)
    check_version(row, body.version)
    if row.kind == 'estimate' or row.status not in ('draft', 'rejected'):
        raise InvalidState('Submit a draft budget or approved-budget change')
    if row.basis['total_amount'] is None:
        raise DomainError('cost_budget_incomplete', 'Budget approval requires known complete cost basis')
    doc = object_doc(ctx, row.object_id, 'cost.write')
    if row.kind == 'budget' and any(other.id != ident and other.kind == 'budget' and other.status in ('pending', 'approved') for other in snapshots(ctx, row.object_id)):
        raise Conflict('cost_original_budget', 'Another budget is already pending or approved')
    if row.kind == 'change' and budgets(snapshots(ctx, row.object_id))[1] + Decimal(row.basis['total_amount']) < 0:
        raise DomainError('cost_budget_negative', 'Approved-budget changes cannot produce a negative budget')
    row.status = 'pending'
    approvals.submit(ctx, 'cost.budget', ident, f'COST-{ident}', doc.title, abs(Decimal(row.basis['total_amount'])), doc.base_currency, doc.department_id)
    return snapshot_out(row)


def approve(ctx, ident):
    ctx.require('cost.approve', 'field.cost')
    lock(ctx)
    row = snapshot_doc(ctx, ident, 'cost.approve')
    ctx.db.refresh(row)
    if row.status != 'pending':
        raise InvalidState('Cost budget is not pending')
    if row.kind == 'change' and budgets(snapshots(ctx, row.object_id))[1] + Decimal(row.basis['total_amount']) < 0:
        raise DomainError('cost_budget_negative', 'Approved-budget changes cannot produce a negative budget')
    row.status, row.version = 'approved', row.version + 1
    audit(ctx, 'COST', 'budget.approve', f'COST-{ident}', entity='cost.snapshot', entity_id=ident)


def reject(ctx, ident, reason):
    row = ctx.get(Snapshot, ident)
    row.status, row.version = 'rejected', row.version + 1


def fact_doc(ctx, ident, perm='cost.read'):
    row = ctx.get(Fact, ident)
    object_doc(ctx, row.object_id, perm)
    return row


def scope_key(doc, key):
    if key not in {line['key'] for line in doc.lines}:
        raise DomainError('cost_scope', 'Unknown cost scope line')


def save_fact(ctx, ident, body):
    doc = writing(ctx, ident, body)
    if body.source_key.startswith(('mfg.', 'route.', 'subcon.', 'allocation:', 'reversal:')):
        raise DomainError('cost_source', 'Business source identities are reserved')
    if any(row.source_key == body.source_key for row in facts(ctx, ident)):
        raise Conflict('cost_source_exists', 'This source already has an immutable cost fact')
    if body.kind == 'expense':
        if body.key is not None or body.qty or body.amount < 0 or body.adjusts_id:
            raise DomainError('cost_expense', 'Pending expenses have no scope, no quantity and nonnegative value')
    else:
        scope_key(doc, body.key)
        if body.kind == 'adjustment':
            source = fact_doc(ctx, body.adjusts_id) if body.adjusts_id else None
            if not source or source.object_id != ident or source.key != body.key or source.kind not in ('accrual', 'manufacturing', 'labor') or body.qty:
                raise DomainError('cost_adjustment', 'Price adjustment requires the original fact and zero added quantity')
            if any(row.reverses_id == source.id for row in facts(ctx, ident)):
                raise InvalidState('Cannot adjust a reversed fact')
        elif body.amount < 0 or body.adjusts_id:
            raise DomainError('cost_accrual', 'Accruals must be nonnegative; use a reversal or price adjustment')
    row = Fact(object_id=ident, key=body.key, source_key=body.source_key, kind=body.kind, qty=body.qty, amount=body.amount,
        adjusts_id=body.adjusts_id, currency_code=doc.base_currency, reason=body.reason, basis={'amount_basis': 'base_currency_excluding_recoverable_tax'})
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'fact.save', doc.code, entity='cost.fact', entity_id=row.id, detail={'reason': body.reason})
    return fact_out(row)


def reverse(ctx, ident, body):
    source = fact_doc(ctx, ident, 'cost.write')
    doc = writing(ctx, source.object_id, body)
    rows = facts(ctx, doc.id)
    if source.kind in ('manufacturing', 'labor', 'subcontract') or source.reverses_id or any(row.reverses_id == ident for row in rows):
        raise InvalidState('Reverse each manual fact once; reverse business facts in their source module')
    if source.key is None and any(row.expense_id == ident and not row.reverses_id and not any(other.reverses_id == row.id for other in rows) for row in rows):
        raise InvalidState('Reverse expense allocations before changing the pending fee')
    row = Fact(object_id=doc.id, key=source.key, source_key=f'reversal:{ident}', kind='reversal', qty=-source.qty,
        amount=-source.amount if source.amount is not None else None, currency_code=doc.base_currency, reason=body.reason,
        reverses_id=ident, expense_id=source.expense_id, basis={'original_fact': ident})
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'fact.reverse', doc.code, entity='cost.fact', entity_id=row.id, detail={'reason': body.reason})
    return fact_out(row)


def allocate(ctx, ident, body):
    source = fact_doc(ctx, ident, 'cost.write')
    doc = writing(ctx, source.object_id, body)
    unique(body.drivers, 'key')
    rows = facts(ctx, doc.id)
    if source.kind != 'expense' or source.amount is None or any(row.expense_id == ident or row.reverses_id == ident for row in rows):
        raise InvalidState('Allocate an unallocated unreversed expense once')
    weight = sum((driver.weight for driver in body.drivers), ZERO)
    shares = [source.amount * driver.weight / weight for driver in body.drivers]
    amounts = [share.quantize(Q6, rounding=ROUND_DOWN) for share in shares]
    residual = int((source.amount - sum(amounts, ZERO)) / Q6)
    ranking = sorted(range(len(shares)), key=lambda i: (-(shares[i] - amounts[i]), body.drivers[i].key))
    for index in ranking[:residual]:
        amounts[index] += Q6
    result = []
    for index, driver in enumerate(body.drivers):
        scope_key(doc, driver.key)
        amount = amounts[index]
        row = Fact(object_id=doc.id, key=driver.key, source_key=f'allocation:{ident}:{driver.key}', kind='allocation', qty=ZERO, amount=amount,
            currency_code=doc.base_currency, reason=body.reason, expense_id=ident,
            basis=jsonable_encoder({'method': body.method, 'weight': driver.weight, 'total_weight': weight, 'expense_id': ident}))
        ctx.db.add(row)
        ctx.db.flush()
        result.append(fact_out(row))
    audit(ctx, 'COST', 'expense.allocate', doc.code, entity='cost.fact', entity_id=ident, detail={'reason': body.reason, 'method': body.method})
    return {'allocations': result}


def save_forecast(ctx, ident, body):
    doc = writing(ctx, ident, body)
    actual = [fact_out(row) for row in facts(ctx, ident) if row.key is not None]
    remaining = jsonable_encoder(body.remaining)
    basis = engine.forecast(doc.lines, actual, remaining)
    original, budget = budgets(snapshots(ctx, ident))
    current = object_out(ctx, doc)
    if current['unallocated_amount']:
        basis['eac'], basis['completeness'] = None, 'partial'
    basis.update(actual_facts=actual, remaining=remaining, base_currency=doc.base_currency, scope_version=body.version,
        original_budget=original, approved_budget=budget, budget_variance=basis['eac'] - budget if basis['eac'] is not None and budget is not None else None,
        unallocated_amount=current['unallocated_amount'])
    row = Forecast(object_id=ident, reason=body.reason, basis=jsonable_encoder(basis))
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'forecast.save', doc.code, entity='cost.forecast', entity_id=row.id, detail={'reason': body.reason})
    return forecast_out(row)


def import_manufacturing(ctx, ident, body):
    if not registry.get('MFG'):
        raise InvalidState('Manufacturing is not installed')
    doc = writing(ctx, ident, body)
    if doc.base_currency != get_setting(ctx, 'company.base_currency'):
        raise Conflict('cost_currency_basis', 'Cost object currency differs from the business valuation basis')
    from ..mfg.contracts import planned_order
    order = planned_order(ctx, body.order_id)
    unique(body.mappings, 'material_id')
    materials = {row['id']: row for row in order['materials']}
    mapping = {}
    for value in body.mappings:
        scope_key(doc, value.key)
        scope = next(line for line in doc.lines if line['key'] == value.key)
        if value.material_id not in materials or scope['category'] != 'material' or scope.get('product_id') not in (None, materials[value.material_id]['product_id']):
            raise DomainError('cost_material_mapping', 'Map manufacturing materials to matching material cost scope')
        mapping[value.material_id] = value.key
    for value in order['movements']:
        if value['material_id'] not in mapping:
            continue
        source_key = f'mfg.movement:{value["id"]}'
        existing = ctx.db.execute(select(Fact).where(Fact.source_key == source_key, Fact.kind == 'manufacturing')).scalar_one_or_none()
        if existing:
            if existing.object_id != ident or existing.key != mapping[value['material_id']]:
                raise Conflict('cost_source_allocated', 'Manufacturing fact is already allocated to a different cost scope')
            continue
        sign = 1 if value['kind'] == 'issue' else -1
        row = Fact(object_id=ident, key=mapping[value['material_id']], source_key=source_key, kind='manufacturing',
            qty=Decimal(value['qty']) * sign, amount=Decimal(value['value']) * sign if value['value'] is not None else None,
            currency_code=doc.base_currency, reason=body.reason, basis={'order_id': body.order_id, 'order_version': order['version'],
                'stock_move_id': value['stock_move_id'], 'issue_id': value['issue_id'], 'consumption_mode': 'issue_consumes'})
        ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'COST', 'manufacturing.import', doc.code, entity='cost.object', entity_id=ident, detail={'order_id': body.order_id, 'reason': body.reason})
    return object_out(ctx, doc)


def import_labor(ctx, ident, body):
    if not registry.get('ROUTE'):
        raise InvalidState('Routing is not installed')
    doc = writing(ctx, ident, body)
    if doc.base_currency != get_setting(ctx, 'company.base_currency'):
        raise Conflict('cost_currency_basis', 'Cost object currency differs from the business valuation basis')
    scope_key(doc, body.key)
    if next(line for line in doc.lines if line['key'] == body.key)['category'] != 'labor':
        raise DomainError('cost_labor_mapping', 'Map reported labor to a labor cost scope measured in minutes')
    from ..route.contracts import labor_facts
    for value in labor_facts(ctx, body.order_id):
        existing = ctx.db.execute(select(Fact).where(Fact.source_key == value['source_key'], Fact.kind == 'labor')).scalar_one_or_none()
        if existing:
            if existing.object_id != ident or existing.key != body.key:
                raise Conflict('cost_source_allocated', 'Labor fact is already allocated to a different cost scope')
            continue
        original = None
        if value['reverses']:
            original = ctx.db.execute(select(Fact).where(Fact.source_key == value['reverses'], Fact.kind == 'labor')).scalar_one_or_none()
            if not original or original.object_id != ident or original.key != body.key:
                raise Conflict('cost_labor_original', 'Import the original labor fact into the same scope first')
        sign = -1 if original else 1
        row = Fact(object_id=ident, key=body.key, source_key=value['source_key'], kind='labor',
            qty=Decimal(value['qty']) * sign, amount=Decimal(value['amount']) * sign if value['amount'] is not None else None,
            currency_code=doc.base_currency, reason=body.reason, reverses_id=original.id if original else None,
            basis={'order_id': body.order_id, 'quantity_unit': 'minute', 'reverses': value['reverses']})
        ctx.db.add(row)
        ctx.db.flush()
    audit(ctx, 'COST', 'labor.import', doc.code, entity='cost.object', entity_id=ident, detail={'order_id': body.order_id, 'reason': body.reason})
    return object_out(ctx, doc)


def subcontract_source(ctx, task_id, *, lock=False):
    if not registry.get('SUBCON'):
        raise InvalidState('Subcontracting is not installed')
    from ..subcon.contracts import cost_facts
    return cost_facts(ctx, task_id, lock=lock)


def import_subcontract(ctx, ident, body):
    doc = writing(ctx, ident, body)
    if doc.base_currency != get_setting(ctx, 'company.base_currency'):
        raise Conflict('cost_currency_basis', 'Cost object currency differs from the business valuation basis')
    source = subcontract_source(ctx, body.task_id, lock=True)
    unique(body.mappings, 'material_id')
    materials = {row['id']: row for row in source['materials']}
    scopes = {line['key']: line for line in doc.lines}
    scope_key(doc, body.processing_key)
    if scopes[body.processing_key]['category'] not in ('processing', 'subcontract'):
        raise DomainError('cost_processing_mapping', 'Map actual processing fees to a processing or subcontract cost scope')
    mapping = {}
    for value in body.mappings:
        scope_key(doc, value.key)
        scope = scopes[value.key]
        if value.material_id not in materials or scope['category'] != 'material' or scope.get('product_id') not in (None, materials[value.material_id]['product_id']):
            raise DomainError('cost_material_mapping', 'Map subcontract materials to matching material cost scope')
        mapping[value.material_id] = value.key
    for value in source['facts']:
        key = body.processing_key if value['material_id'] is None else mapping.get(value['material_id'])
        if key is None:
            continue
        existing = ctx.db.execute(select(Fact).where(Fact.source_key == value['source_key'], Fact.kind == 'subcontract')).scalar_one_or_none()
        if existing:
            if existing.object_id != ident or existing.key != key:
                raise Conflict('cost_source_allocated', 'Subcontract fact is already allocated to a different cost scope')
            continue
        ctx.db.add(Fact(object_id=ident, key=key, source_key=value['source_key'], kind='subcontract', qty=value['qty'],
            amount=value['amount'], currency_code=doc.base_currency, reason=body.reason,
            basis={'task_id': body.task_id, 'task_version': source['version'], 'material_id': value['material_id'], **value['basis']}))
    ctx.db.flush()
    audit(ctx, 'COST', 'subcontract.import', doc.code, entity='cost.object', entity_id=ident,
        detail={'task_id': body.task_id, 'reason': body.reason})
    return object_out(ctx, doc)
