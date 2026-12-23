import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from .test_master import owner, uoms
from .test_stock import locations


def cost_object(api, **values):
    return api.post('/cost/objects', json={'code': 'CST-' + uuid.uuid4().hex[:12], 'title': 'Manufacturing cost',
        'lines': [{'key': 'material', 'name': 'Steel', 'category': 'material', 'qty': '10'}], **values})


def snapshot(api, doc, kind='estimate', amount='2', **values):
    expected = values.pop('expect', 200)
    return api.post(f"/cost/objects/{doc['id']}/snapshots", expect=expected, json={'version': doc['version'], 'kind': kind,
        'reason': 'Controlled cost basis', 'lines': [{'key': 'material', 'unit_price': amount, 'currency_code': doc['base_currency'], 'tax_recoverable': True}], **values})


def fact(api, doc, source='service-1', **values):
    expected = values.pop('expect', 200)
    return api.post(f"/cost/objects/{doc['id']}/facts", expect=expected, json={'version': doc['version'], 'key': 'material',
        'source_key': source, 'kind': 'accrual', 'qty': '2', 'amount': '4', 'reason': 'Accepted service', **values})


def test_cost_snapshots_preserve_original_budget_and_approved_changes(owner):
    doc = cost_object(owner)
    original = snapshot(owner, doc, 'budget')
    approved = owner.post(f"/cost/snapshots/{original['id']}/submit", json={'version': original['version']})
    assert approved['status'] == 'approved'
    doc = owner.get(f"/cost/objects/{doc['id']}")
    change = snapshot(owner, doc, 'change', amount='1')
    owner.post(f"/cost/snapshots/{change['id']}/submit", json={'version': change['version']})
    seen = owner.get(f"/cost/objects/{doc['id']}")
    assert Decimal(seen['original_budget']) == 20 and Decimal(seen['approved_budget']) == 30
    assert len(seen['snapshots']) == 2
    snapshot(owner, seen, 'budget', amount='5', expect=409)


def test_cost_actuals_are_append_only_idempotent_and_adjust_only_differences(owner):
    from app.kernel.db import engine
    doc = cost_object(owner)
    entry = fact(owner, doc)
    doc = owner.get(f"/cost/objects/{doc['id']}")
    fact(owner, doc, amount='4', expect=409)
    adjustment = fact(owner, doc, source='invoice-adjustment-1', kind='adjustment', qty='0', amount='1', adjusts_id=entry['id'])
    seen = owner.get(f"/cost/objects/{doc['id']}")
    assert Decimal(seen['actual_amount']) == 5
    assert adjustment['adjusts_id'] == entry['id']
    fact(owner, seen, source='payment-1', kind='payment', expect=422)
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE cost_fact SET amount=100 WHERE id=:id'), {'id': entry['id']})
    reverse = owner.post(f"/cost/facts/{entry['id']}/reverse", json={'version': seen['version'], 'reason': 'Incorrect service acceptance'})
    assert Decimal(reverse['amount']) == -4
    current = owner.get(f"/cost/objects/{doc['id']}")
    owner.post(f"/cost/facts/{entry['id']}/reverse", json={'version': current['version'], 'reason': 'Repeated reversal'}, expect=409)


def test_cost_forecast_freezes_exclusive_remaining_scope_and_missing_data(owner):
    doc = cost_object(owner)
    fact(owner, doc)
    doc = owner.get(f"/cost/objects/{doc['id']}")
    body = {'version': doc['version'], 'reason': 'Remaining uncommitted scope', 'remaining': [
        {'key': 'material', 'source_key': 'estimate-1', 'kind': 'uncommitted', 'qty': '8', 'amount': '24'}]}
    key = uuid.uuid4().hex
    saved = owner.post(f"/cost/objects/{doc['id']}/forecasts", json=body, key=key)
    assert owner.post(f"/cost/objects/{doc['id']}/forecasts", json=body, key=key) == saved
    assert Decimal(saved['basis']['eac']) == 28 and saved['basis']['completeness'] == 'complete'
    doc = owner.get(f"/cost/objects/{doc['id']}")
    owner.post(f"/cost/objects/{doc['id']}/forecasts", json={**body, 'version': doc['version'], 'remaining': [
        {'key': 'material', 'source_key': 'estimate-1', 'kind': 'uncommitted', 'qty': '10', 'amount': '30'}]}, expect=422)
    current = owner.post(f"/cost/objects/{doc['id']}/forecasts", json={**body, 'version': doc['version'], 'remaining': []})
    assert current['basis']['eac'] is None and current['basis']['completeness'] == 'partial'
    assert owner.get(f"/cost/objects/{doc['id']}")['forecasts'][0]['basis']['eac'] == saved['basis']['eac']


def test_cost_permissions_scope_stale_versions_and_sensitive_amounts(owner, make_user, admin, role_ids):
    doc = cost_object(owner)
    technical = make_user('engineering')
    technical.get(f"/cost/objects/{doc['id']}", expect=403)
    role_code = 'cost_own_' + uuid.uuid4().hex[:10]
    own_role = admin.post('/core/roles', json={'code': role_code, 'name': {'en': 'Own cost scope'}, 'scope': 'own',
        'permissions': ['cost.read', 'cost.write', 'field.cost'], 'reason': 'Isolated own-scope acceptance role'})
    role_ids[role_code] = own_role['id']
    another = make_user(role_code)
    another.get(f"/cost/objects/{doc['id']}", expect=404)
    assert another.get('/cost/objects')['items'] == []
    fact(owner, doc)
    snapshot(owner, doc, expect=409)


def test_cost_quote_estimate_preserves_unknown_price_and_exact_foreign_basis(owner):
    doc = cost_object(owner)
    seen = snapshot(owner, doc, lines=[{'key': 'material', 'currency_code': 'USD', 'exchange_rate': None, 'unit_price': None, 'tax_recoverable': None}])
    assert seen['basis']['total_amount'] is None
    doc = owner.get(f"/cost/objects/{doc['id']}")
    snapshot(owner, doc, lines=[{'key': 'material', 'currency_code': doc['base_currency'], 'exchange_rate': '2', 'unit_price': '1', 'tax_recoverable': True}], expect=422)


def test_cost_allocation_drivers_leave_no_lost_fee_and_reject_duplicate_recipients(owner):
    doc = cost_object(owner, lines=[{'key': 'material', 'name': 'Steel', 'category': 'material', 'qty': '10'},
        {'key': 'labor', 'name': 'Assembly', 'category': 'labor', 'qty': '2'}])
    fee = fact(owner, doc, key=None, kind='expense', qty='0', amount='10')
    doc = owner.get(f"/cost/objects/{doc['id']}")
    result = owner.post(f"/cost/facts/{fee['id']}/allocate", json={'version': doc['version'], 'reason': 'Allocate transport by quantity',
        'method': 'quantity', 'drivers': [{'key': 'material', 'weight': '3'}, {'key': 'labor', 'weight': '1'}]})
    assert sum(Decimal(row['amount']) for row in result['allocations']) == 10
    assert sorted(Decimal(row['amount']) for row in result['allocations']) == [Decimal('2.5'), Decimal('7.5')]
    current = owner.get(f"/cost/objects/{doc['id']}")
    assert Decimal(current['unallocated_amount']) == 0 and Decimal(current['actual_amount']) == 10


def test_cost_mfg_import_counts_net_issues_not_completion_capitalization(owner, uoms, locations):
    from .test_mfg import action, setup
    from .test_stock import transfer
    _, raw, _, order = setup(owner, uoms, locations['MAIN'])
    transfer(owner, locations, raw, 20, 2)
    order = action(owner, order, 'submit')
    order = action(owner, order, 'issue', material_id=order['materials'][0]['id'], qty='12')
    order = action(owner, order, 'finish', qty='4')
    order = action(owner, order, 'return', issue_id=order['movements'][0]['id'], qty='4', reason='Unused materials')
    doc = cost_object(owner, lines=[{'key': 'material', 'name': 'Steel', 'category': 'material', 'qty': '20'}])
    result = owner.post(f"/cost/objects/{doc['id']}/import-manufacturing", json={'version': doc['version'], 'order_id': order['id'],
        'mappings': [{'material_id': order['materials'][0]['id'], 'key': 'material'}], 'reason': 'Net issued consumption only'})
    assert Decimal(result['actual_amount']) == 16
    result = owner.post(f"/cost/objects/{doc['id']}/import-manufacturing", json={'version': result['version'], 'order_id': order['id'],
        'mappings': [{'material_id': order['materials'][0]['id'], 'key': 'material'}], 'reason': 'Synchronize without double counting'})
    assert Decimal(result['actual_amount']) == 16 and len(result['facts']) == 2


def test_cost_budget_decrease_preserves_original_and_cannot_make_budget_negative(owner):
    doc = cost_object(owner)
    original = snapshot(owner, doc, 'budget')
    owner.post(f"/cost/snapshots/{original['id']}/submit", json={'version': original['version']})
    doc = owner.get(f"/cost/objects/{doc['id']}")
    change = snapshot(owner, doc, 'change', amount='0.5', direction='decrease')
    owner.post(f"/cost/snapshots/{change['id']}/submit", json={'version': change['version']})
    doc = owner.get(f"/cost/objects/{doc['id']}")
    assert Decimal(doc['original_budget']) == 20 and Decimal(doc['approved_budget']) == 15
    excessive = snapshot(owner, doc, 'change', amount='2', direction='decrease')
    owner.post(f"/cost/snapshots/{excessive['id']}/submit", json={'version': excessive['version']}, expect=422)
    assert Decimal(owner.get(f"/cost/objects/{doc['id']}")['approved_budget']) == 15


def test_cost_fee_rounding_never_creates_negative_allocation_and_allows_full_reversal(owner):
    doc = cost_object(owner, lines=[{'key': str(index), 'name': str(index), 'category': 'direct', 'qty': '1'} for index in range(5)])
    fee = fact(owner, doc, key=None, kind='expense', qty='0', amount='0.000003')
    doc = owner.get(f"/cost/objects/{doc['id']}")
    result = owner.post(f"/cost/facts/{fee['id']}/allocate", json={'version': doc['version'], 'reason': 'Exact residual allocation',
        'method': 'manual', 'drivers': [{'key': str(index), 'weight': '1'} for index in range(5)]})
    assert sum(Decimal(row['amount']) for row in result['allocations']) == Decimal('0.000003')
    assert all(Decimal(row['amount']) >= 0 for row in result['allocations'])
    doc = owner.get(f"/cost/objects/{doc['id']}")
    owner.post(f"/cost/facts/{fee['id']}/reverse", json={'version': doc['version'], 'reason': 'Allocations still active'}, expect=409)
    for allocation in result['allocations']:
        doc = owner.get(f"/cost/objects/{doc['id']}")
        owner.post(f"/cost/facts/{allocation['id']}/reverse", json={'version': doc['version'], 'reason': 'Undo allocation'})
    doc = owner.get(f"/cost/objects/{doc['id']}")
    owner.post(f"/cost/facts/{fee['id']}/reverse", json={'version': doc['version'], 'reason': 'Undo original fee'})
    doc = owner.get(f"/cost/objects/{doc['id']}")
    assert Decimal(doc['actual_amount']) == 0 and Decimal(doc['unallocated_amount']) == 0


def test_cost_approval_link_resolves_snapshot_to_its_actual_object(owner, admin):
    doc = cost_object(owner)
    estimate = snapshot(owner, doc)
    doc = owner.get(f"/cost/objects/{doc['id']}")
    budget = snapshot(owner, doc, 'budget')
    assert budget['id'] != doc['id'] or estimate['id'] != budget['id']
    resolved = owner.get(f"/cost/snapshots/{budget['id']}")
    assert resolved['object_id'] == doc['id'] and resolved['kind'] == 'budget'
    from app.kernel.plugin import registry
    assert registry.approval_handlers['cost.budget'].route == '/cost/snapshots/{id}'


def test_cost_labor_import_applies_signed_reversals_and_minutes_once(owner, uoms, locations):
    from .test_mfg import action, setup
    from .test_route import report, resource, route
    finished, _, _, order = setup(owner, uoms, locations['MAIN'])
    station = resource(owner)
    revision = route(owner, finished, station, operations=[{'key': 'only', 'name': 'Assembly', 'resource_id': station['id'], 'unit_minutes': '1'}])
    revision = owner.post(f"/route/revisions/{revision['id']}/submit", json={'version': revision['version']})
    execution = owner.post(f"/route/executions/{order['id']}/bind", json={'revision_id': revision['id'], 'order_version': order['version']})
    action(owner, order, 'submit')
    execution = report(owner, execution, 'only', good_qty='2', minutes='10')
    doc = cost_object(owner, lines=[{'key': 'labor', 'name': 'Assembly minutes', 'category': 'labor', 'qty': '20'}])
    body = {'version': doc['version'], 'order_id': order['id'], 'key': 'labor', 'reason': 'Frozen labor facts'}
    seen = owner.post(f"/cost/objects/{doc['id']}/import-labor", json=body)
    assert Decimal(seen['actual_amount']) == 2 and Decimal(seen['facts'][0]['qty']) == 10
    execution = owner.post(f"/route/executions/{order['id']}/reverse", json={'version': execution['version'], 'report_id': execution['reports'][0]['id'], 'reason': 'Incorrect time'})
    seen = owner.post(f"/cost/objects/{doc['id']}/import-labor", json={**body, 'version': seen['version']})
    assert Decimal(seen['actual_amount']) == 0 and sum(Decimal(row['qty']) for row in seen['facts']) == 0
    assert seen['facts'][1]['reverses_id'] == seen['facts'][0]['id']
    repeated = owner.post(f"/cost/objects/{doc['id']}/import-labor", json={**body, 'version': seen['version']})
    assert len(repeated['facts']) == 2


def test_cost_bom_order_estimate_freezes_losses_prices_and_source_version(owner, uoms):
    from .test_master import product
    from .test_bom import create, publish
    output = product(owner, uoms, kind='finished')
    raw = product(owner, uoms, standard_cost='2')
    revision = publish(owner, create(owner, output, raw, base_qty='1', lines=[
        {'key': 'raw', 'product_id': raw['id'], 'qty': '2', 'loss_type': 'addition', 'loss_rate': '0.1', 'fixed_qty': '1'}]))
    body = {'code': 'BC-' + uuid.uuid4().hex[:10], 'title': 'Frozen BOM cost', 'revision_id': revision['id'], 'qty': '10',
        'batches': 2, 'reason': 'Order-specific technical cost estimate'}
    seen = owner.post('/cost/from-bom', json=body)
    assert Decimal(seen['lines'][0]['qty']) == 24 and Decimal(seen['snapshots'][0]['basis']['total_amount']) == 48
    assert seen['snapshots'][0]['basis']['bom_basis']['revision_id'] == revision['id']
    assert seen['snapshots'][0]['basis']['bom_basis']['batches'] == 2
    owner.put(f"/master/products/{raw['id']}", json={**raw, 'standard_cost': '9'})
    assert Decimal(owner.get(f"/cost/objects/{seen['id']}")['snapshots'][0]['basis']['total_amount']) == 48
    partial = product(owner, uoms, standard_cost=None)
    missing = publish(owner, create(owner, output, partial))
    seen = owner.post('/cost/from-bom', json={**body, 'code': 'BC-' + uuid.uuid4().hex[:10], 'revision_id': missing['id']})
    assert seen['snapshots'][0]['basis']['total_amount'] is None
    assert seen['snapshots'][0]['basis']['completeness'] == 'partial'


def test_cost_bom_estimate_includes_frozen_routing_setup_per_batch(owner, uoms):
    from .test_master import product
    from .test_bom import create, publish
    output, raw = product(owner, uoms, kind='finished'), product(owner, uoms, standard_cost='2')
    bom = publish(owner, create(owner, output, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '2'}]))
    resource = owner.post('/route/resources', json={'code': 'RC-' + uuid.uuid4().hex[:10], 'name': 'Assembly labor', 'daily_minutes': '480', 'hourly_rate': '12'})
    route = owner.post('/route/revisions', json={'code': 'CR-' + uuid.uuid4().hex[:10], 'product_id': output['id'],
        'operations': [{'key': 'assembly', 'name': 'Assembly', 'resource_id': resource['id'], 'setup_minutes': '2', 'unit_minutes': '3'}]})
    route = owner.post(f"/route/revisions/{route['id']}/submit", json={'version': route['version']})
    body = {'code': 'BCR-' + uuid.uuid4().hex[:10], 'title': 'Materials and labor', 'revision_id': bom['id'], 'route_revision_id': route['id'],
        'qty': '10', 'batches': 2, 'reason': 'Order-specific materials and labor'}
    seen = owner.post('/cost/from-bom', json=body)
    labor = next(line for line in seen['lines'] if line['category'] == 'labor')
    assert Decimal(labor['qty']) == 34
    assert Decimal(seen['snapshots'][0]['basis']['total_amount']) == Decimal('46.8')
    assert seen['snapshots'][0]['basis']['route_basis']['revision_id'] == route['id']
    owner.put(f"/route/resources/{resource['id']}", json={**{key: value for key, value in resource.items() if key != 'id'}, 'hourly_rate': '60'})
    frozen = owner.get(f"/cost/objects/{seen['id']}")
    assert Decimal(frozen['snapshots'][0]['basis']['total_amount']) == Decimal('46.8')
    mismatched = product(owner, uoms, kind='finished')
    wrong = publish(owner, create(owner, mismatched, raw))
    owner.post('/cost/from-bom', json={**body, 'code': 'Mismatch-' + uuid.uuid4().hex[:10], 'revision_id': wrong['id']}, expect=422)


def test_cost_pending_decreases_recheck_budget_at_approval(owner, admin):
    doc = cost_object(owner)
    budget = snapshot(owner, doc, 'budget')
    owner.post(f"/cost/snapshots/{budget['id']}/submit", json={'version': budget['version']})
    policy = admin.put('/core/approval-policies/cost.budget', json={'levels': [{'role_code': 'owner', 'min_amount': '0'}],
        'active': True, 'allow_self_approve': True, 'reason': 'Controlled budget changes'})
    try:
        changes = []
        for index in range(2):
            current = owner.get(f"/cost/objects/{doc['id']}")
            changes.append(snapshot(owner, current, 'change', amount='1.5', direction='decrease'))
        for change in changes:
            owner.post(f"/cost/snapshots/{change['id']}/submit", json={'version': change['version']})
        pending = [request for request in owner.get('/core/approvals?box=mine')['items'] if request['doc_id'] in [change['id'] for change in changes] and request['doc_type'] == 'cost.budget']
        assert len(pending) == 2
        owner.post(f"/core/approvals/{pending[0]['id']}/decide", json={'version': pending[0]['version'], 'decision': 'approved'})
        owner.post(f"/core/approvals/{pending[1]['id']}/decide", json={'version': pending[1]['version'], 'decision': 'approved'}, expect=422)
        assert Decimal(owner.get(f"/cost/objects/{doc['id']}")['approved_budget']) == 5
    finally:
        admin.put('/core/approval-policies/cost.budget', json={'version': policy['version'], 'levels': [], 'active': False, 'reason': 'Restore isolated policy'})
