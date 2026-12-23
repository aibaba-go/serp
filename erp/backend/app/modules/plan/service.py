import hashlib
import json
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text

from ...kernel.context import check_scope, check_version, scoped
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.plugin import registry
from ...kernel.services import audit
from ..bom.contracts import technical_snapshot
from ..master.contracts import product_snapshot, stock_targets
from ..stock.contracts import location_snapshot, lock_stock, planning_stock
from .engine import calculate
from .models import Demand, Policy, Run, Suggestion

DEMAND_FIELDS = ('source_key', 'source_version', 'kind', 'product_id', 'location_id', 'due_date', 'qty', 'delivered_qty',
                 'customer_key', 'forecast_group', 'business_key', 'active')
POLICY_FIELDS = ('product_id', 'location_id', 'supply_kind', 'strategy', 'bom_revision_id', 'min_qty', 'max_qty',
                 'min_lot_qty', 'multiple_qty', 'batch_qty', 'lead_days', 'weekdays')


def lock(ctx):
    ctx.db.execute(text('SELECT pg_advisory_xact_lock(734200026)'))


def digest(value):
    return hashlib.sha256(json.dumps(jsonable_encoder(value, custom_encoder={Decimal: lambda number: format(number.normalize(), 'f')}), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def physical(ctx, product_id, location_id):
    item = product_snapshot(ctx.db, product_id)
    location = location_snapshot(ctx.db, location_id)
    if item['is_service'] or not location['active'] or not location['usable'] or location['kind'] != 'internal':
        raise DomainError('plan_physical_scope', 'Planning requires active physical products and a usable internal location')
    return {key: item[key] for key in ('id', 'code', 'name', 'spec', 'kind', 'uom_id', 'uom_code', 'uom_decimals')}


def demand_out(row):
    return {key: getattr(row, key) for key in (*DEMAND_FIELDS, 'id', 'version', 'history')}


def save_demand(ctx, body):
    lock(ctx)
    physical(ctx, body.product_id, body.location_id)
    values = body.model_dump()
    if values['source_key'].startswith(('sales:', 'purchase:', 'component:', 'project:')):
        raise DomainError('plan_reserved_source', 'This source namespace is reserved for business adapters')
    row = ctx.db.execute(select(Demand).where(Demand.source_key == body.source_key).with_for_update()).scalar_one_or_none()
    if row:
        check_scope(row, ctx.user, 'plan.write')
        current = {key: getattr(row, key) for key in DEMAND_FIELDS}
        if body.source_version == row.source_version:
            if digest(values) != digest(current):
                raise Conflict('plan_source_version_conflict', 'The same source version has different content')
            return demand_out(row)
        if body.source_version < row.source_version:
            raise Conflict('plan_source_outdated', 'An older source version cannot replace current demand')
        if (body.product_id, body.location_id, body.kind) != (row.product_id, row.location_id, row.kind) or body.delivered_qty < row.delivered_qty:
            raise Conflict('plan_source_history', 'Source identity and fulfilled history cannot be overwritten')
        row.history = [*row.history, jsonable_encoder(current)]
        row.version += 1
    else:
        row = Demand(owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    ctx.db.flush()
    audit(ctx, 'PLAN', 'demand.save', row.source_key, entity='plan.demand', entity_id=row.id)
    return demand_out(row)


def policy_out(row):
    return {key: getattr(row, key) for key in (*POLICY_FIELDS, 'id', 'version')}


def save_policy(ctx, body):
    lock(ctx)
    physical(ctx, body.product_id, body.location_id)
    if body.supply_kind == 'manufacture':
        tree = technical_snapshot(ctx, body.bom_revision_id)
        if tree['product']['id'] != body.product_id:
            raise DomainError('plan_bom_product', 'Planning BOM must produce the policy product')
    row = ctx.db.execute(select(Policy).where(Policy.product_id == body.product_id, Policy.location_id == body.location_id).with_for_update()).scalar_one_or_none()
    if row:
        check_scope(row, ctx.user, 'plan.write')
        if body.version is None:
            raise DomainError('version_required', 'A policy version is required to update it')
        check_version(row, body.version)
    else:
        row = Policy(owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(row)
    for key in POLICY_FIELDS:
        setattr(row, key, getattr(body, key))
    ctx.db.flush()
    audit(ctx, 'PLAN', 'policy.save', str(row.product_id), entity='plan.policy', entity_id=row.id)
    return policy_out(row)


def inputs(ctx, params):
    location = location_snapshot(ctx.db, params.location_id)
    if not location['active'] or not location['usable'] or location['kind'] != 'internal':
        raise DomainError('plan_location', 'Planning requires a usable internal location')
    rows = list(ctx.db.execute(scoped(select(Demand), Demand, ctx.user, 'plan.read').where(
        Demand.location_id == params.location_id, Demand.due_date <= params.end_date).order_by(Demand.id).limit(1001)).scalars())
    policies = list(ctx.db.execute(scoped(select(Policy), Policy, ctx.user, 'plan.read').where(
        Policy.location_id == params.location_id).order_by(Policy.id).limit(1001)).scalars())
    if len(rows) > 1000 or len(policies) > 1000:
        raise DomainError('plan_size_limit', 'Planning is limited to 1,000 demand lines and policies per run')
    demands = [{key: getattr(row, key) for key in DEMAND_FIELDS} for row in rows]
    origins, supplies = {}, []
    if params.include_sales:
        if not registry.get('TRADE'):
            raise InvalidState('TRADE is not installed')
        from ..trade.contracts import planning_demands
        imported = planning_demands(ctx, params.location_id, params.end_date)
        for row in imported:
            origins[row['source_key']] = row.pop('origin')
        demands.extend(imported)
    if params.include_project:
        if not registry.get('PROJECT'):
            raise InvalidState('PROJECT is not installed')
        from ..project.contracts import planning_demands
        imported = planning_demands(ctx, params.location_id, params.end_date)
        for row in imported:
            origins[row['source_key']] = row.pop('origin')
        demands.extend(imported)
    if params.include_purchase:
        if not registry.get('PURCHASE'):
            raise InvalidState('PURCHASE is not installed')
        from ..purchase.contracts import planning_supplies
        supplies.extend(planning_supplies(ctx, params.location_id, params.end_date))
    if registry.get('MFG'):
        from ..mfg.contracts import planning_inputs
        manufacturing = planning_inputs(ctx, params.location_id, params.end_date)
        demands.extend(manufacturing['demands'])
        supplies.extend(manufacturing['supplies'])
        origins.update(manufacturing['origins'])
    policy_rows = [policy_out(row) for row in policies]
    explicit = {row.product_id for row in policies}
    for target in stock_targets(ctx.db):
        if target['product_id'] not in explicit:
            policy_rows.append(target)
    trees, products = [], {}

    def collect(tree):
        for product in [tree['product'], *(line['product'] for line in tree['lines'])]:
            products[product['id']] = physical(ctx, product['id'], params.location_id)
            product.pop('standard_cost', None)
        for line in tree['lines']:
            if line['child']:
                collect(line['child'])
    for row in policy_rows:
        if row.get('bom_revision_id'):
            tree = technical_snapshot(ctx, row['bom_revision_id'])
            collect(tree)
            trees.append(tree)
    for row in [*demands, *policy_rows, *supplies]:
        if row['product_id'] not in products:
            products[row['product_id']] = physical(ctx, row['product_id'], params.location_id)
    if len(products) > 1000:
        raise DomainError('plan_size_limit', 'Planning is limited to 1,000 products per run')
    converted = ctx.db.execute(scoped(select(Suggestion).join(Run, Run.id == Suggestion.run_id), Suggestion, ctx.user, 'plan.read').where(
        Run.location_id == params.location_id, Suggestion.status == 'converted').order_by(Suggestion.id).limit(1001)).scalars().all()
    if len(converted) > 1000:
        raise DomainError('plan_size_limit', 'More than 1,000 active planned drafts require review')
    for row in converted:
        if row.supply_kind == 'manufacture':
            if not registry.get('MFG'):
                raise InvalidState('MFG is required to recalculate converted manufacturing suggestions')
            from ..mfg.contracts import planned_order as manufacturing_order
            manufacturing_order(ctx, row.manufacturing_order_id)
            continue
        from ..purchase.contracts import planned_order
        order = planned_order(ctx, row.purchase_order_id)
        if order['status'] in ('draft', 'rejected', 'pending'):
            if order['version'] != row.purchase_order_version:
                raise Conflict('plan_draft_changed', 'A planned purchase draft changed; release its planning relationship before recalculating')
            supplies.append({'source_key': f'draft:{row.id}', 'product_id': row.product_id, 'qty': row.qty,
                             'due_date': row.due_date.isoformat(), 'pending': True, 'order_id': order['id'], 'version': order['version']})
            products.setdefault(row.product_id, physical(ctx, row.product_id, params.location_id))
        elif not params.include_purchase and order['status'] in ('confirmed', 'partial'):
            raise InvalidState('Include confirmed purchase supply before recalculating converted suggestions')
    stock = {str(pid): planning_stock(ctx.db, pid, params.location_id, origins) for pid in sorted(products)}
    return jsonable_encoder({'location_id': params.location_id, 'start_date': params.start_date, 'end_date': params.end_date,
                             'demands': demands, 'policies': policy_rows, 'products': list(products.values()), 'boms': trees,
                             'stock': stock, 'supplies': supplies, 'include_sales': params.include_sales, 'include_purchase': params.include_purchase, 'include_project': params.include_project})


def suggestion_out(row):
    return {key: getattr(row, key) for key in ('id', 'run_id', 'product_id', 'supply_kind', 'due_date', 'release_date', 'qty', 'net_qty',
        'excess_qty', 'bom_revision_id', 'sources', 'status', 'purchase_order_id', 'manufacturing_order_id', 'version')}


def check_project_sources(ctx, snapshot):
    if snapshot.get('include_project'):
        if not registry.get('PROJECT'):
            raise InvalidState('PROJECT is not installed')
        from ..project.contracts import check_planning_access
        check_planning_access(ctx, {source['project_id'] for source in snapshot['demands'] if source.get('project_id')})


def run_out(ctx, row):
    check_project_sources(ctx, row.snapshot)
    result = {key: getattr(row, key) for key in ('id', 'location_id', 'start_date', 'end_date', 'include_sales', 'include_purchase', 'include_project',
        'status', 'snapshot', 'result', 'version', 'created_at')}
    result['suggestions'] = [suggestion_out(item) for item in ctx.db.execute(select(Suggestion).where(Suggestion.run_id == row.id).order_by(Suggestion.id)).scalars()]
    return result


def create_run(ctx, body):
    lock(ctx)
    snapshot = inputs(ctx, body)
    result = calculate(snapshot)
    previous = list(ctx.db.execute(scoped(select(Run), Run, ctx.user, 'plan.run').where(
        Run.location_id == body.location_id, Run.status == 'success').with_for_update()).scalars())
    for row in previous:
        row.status = 'superseded'
        row.version += 1
    row = Run(**body.model_dump(), input_hash=digest(snapshot), snapshot=snapshot, result=jsonable_encoder(result),
              owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    for item in result['suggestions']:
        ctx.db.add(Suggestion(**item, run_id=row.id, owner_id=ctx.user.user_id, department_id=ctx.user.department_id))
    ctx.db.flush()
    audit(ctx, 'PLAN', 'run.calculate', f'Run {row.id}', entity='plan.run', entity_id=row.id)
    return run_out(ctx, row)


def conversion_scope(ctx, ident):
    row = ctx.get(Suggestion, ident, entity='plan.suggestion')
    check_scope(row, ctx.user, 'plan.convert')
    check_project_sources(ctx, ctx.get(Run, row.run_id).snapshot)
    return row


def convert(ctx, ident, body):
    from .api import RunIn
    from ..purchase.contracts import create_planned_order
    lock(ctx)
    row = ctx.get(Suggestion, ident, lock=True)
    check_scope(row, ctx.user, 'plan.convert')
    doc = ctx.get(Run, row.run_id, lock=True)
    if doc.status != 'success' or row.status != 'proposed':
        raise InvalidState('Only current unconverted suggestions can be transferred')
    check_version(row, body.version)
    if row.supply_kind != 'purchase':
        raise InvalidState('Manufacturing suggestions require the MFG execution module')
    lock_stock(ctx.db, [int(item['id']) for item in doc.snapshot['products']])
    current = inputs(ctx, RunIn(**{key: getattr(doc, key) for key in ('location_id', 'start_date', 'end_date', 'include_sales', 'include_purchase', 'include_project')}))
    if digest(current) != doc.input_hash:
        raise Conflict('plan_stale', 'Planning inputs changed; recalculate before transferring this suggestion')
    order = create_planned_order(ctx, {'partner_id': body.partner_id, 'currency_code': body.currency_code,
        'exchange_rate': body.exchange_rate, 'requested_date': row.due_date, 'note': f'MRP run {doc.id}; suggestion {row.id}',
        'lines': [{'product_id': row.product_id, 'qty': row.qty, 'unit_price': body.unit_price, 'tax_id': body.tax_id}]})
    row.status, row.purchase_order_id, row.purchase_order_version = 'converted', order['id'], order['version']
    doc.input_hash = digest(inputs(ctx, RunIn(**{key: getattr(doc, key) for key in ('location_id', 'start_date', 'end_date', 'include_sales', 'include_purchase', 'include_project')})))
    audit(ctx, 'PLAN', 'suggestion.convert', str(row.id), entity='plan.suggestion', entity_id=row.id, detail={'order_id': order['id']})
    return suggestion_out(row)


def manufacture(ctx, ident, body):
    from .api import RunIn
    if not registry.get('MFG'):
        raise InvalidState('MFG is not installed')
    from ..mfg.contracts import create_planned_order
    lock(ctx)
    row = ctx.get(Suggestion, ident, lock=True)
    check_scope(row, ctx.user, 'plan.convert')
    doc = ctx.get(Run, row.run_id, lock=True)
    if doc.status != 'success' or row.status != 'proposed' or row.supply_kind != 'manufacture':
        raise InvalidState('Only current unconverted manufacturing suggestions can be transferred')
    check_version(row, body.version)
    lock_stock(ctx.db, [int(item['id']) for item in doc.snapshot['products']])
    params = RunIn(**{key: getattr(doc, key) for key in ('location_id', 'start_date', 'end_date', 'include_sales', 'include_purchase', 'include_project')})
    if digest(inputs(ctx, params)) != doc.input_hash:
        raise Conflict('plan_stale', 'Planning inputs changed; recalculate before transferring this suggestion')
    batch_qty = next((Decimal(p.get('batch_qty', '0')) for p in doc.snapshot['policies'] if p['product_id'] == row.product_id), Decimal(0))
    from decimal import ROUND_CEILING
    batches = int((row.qty / batch_qty).to_integral_value(rounding=ROUND_CEILING)) if batch_qty else 1
    order = create_planned_order(ctx, {'plan_suggestion_id': row.id, 'bom_revision_id': row.bom_revision_id, 'qty': row.qty,
        'batches': batches, 'location_id': doc.location_id, 'start_date': row.release_date, 'due_date': row.due_date,
        'note': f'MRP run {doc.id}; suggestion {row.id}'})
    row.status, row.manufacturing_order_id = 'converted', order['id']
    doc.input_hash = digest(inputs(ctx, params))
    audit(ctx, 'PLAN', 'suggestion.manufacture', str(row.id), entity='plan.suggestion', entity_id=row.id, detail={'order_id': order['id']})
    return suggestion_out(row)


def release(ctx, ident, body):
    from ..purchase.contracts import planned_order
    lock(ctx)
    row = ctx.get(Suggestion, ident, lock=True)
    check_scope(row, ctx.user, 'plan.convert')
    check_version(row, body.version)
    if row.status != 'converted':
        raise InvalidState('Only converted suggestions have a planning relationship to release')
    if row.supply_kind == 'manufacture':
        if not registry.get('MFG'):
            raise InvalidState('MFG is not installed')
        from ..mfg.contracts import planned_order as manufacturing_order
        order = manufacturing_order(ctx, row.manufacturing_order_id)
    else:
        ctx.require('purchase.read')
        order = planned_order(ctx, row.purchase_order_id)
    if order['status'] != 'cancelled':
        raise InvalidState('Cancel the unexecuted order before releasing its planning relationship')
    row.status = 'released'
    audit(ctx, 'PLAN', 'suggestion.release', str(row.id), entity='plan.suggestion', entity_id=row.id, detail={'reason': body.reason})
    return suggestion_out(row)
