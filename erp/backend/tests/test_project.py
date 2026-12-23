import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from .test_master import owner, product, uoms
from .test_stock import locations, transfer
from .test_plan import demand, run, suggestions
from .test_boq import body as boq_body, publish as publish_boq


def agreement(api, units, **values):
    partner = api.post('/master/partners', json={'name': 'Engineering acceptance customer', 'is_customer': True, 'currency_code': 'THB'})
    contract = api.post('/trade/contracts', json={'kind': 'sales', 'partner_id': partner['id'], 'currency_code': 'THB',
        'title': 'Approved engineering agreement', 'terms': 'Agreed retention and recovery', 'payment_terms_days': 30})
    contract = api.post(f"/trade/contracts/{contract['id']}/submit", json={'version': contract['version']})
    scope = boq_body(units, direction='income')
    scope['lines'][1]['contract_unit_price'] = '100'
    boq = publish_boq(api, api.post('/boq', json=scope))
    return api.post('/project/projects', json={'code': 'PRJ-' + uuid.uuid4().hex[:10], 'title': 'Building project',
        'boq_revision_id': boq['id'], 'contract_id': contract['id'], 'tasks': [{'key': 'work', 'qty': '8'}],
        'retention_percent': '10', 'advance_recovery_percent': '20', 'advance_cap_amount': '50', **values})


def activate(api, project):
    return api.post(f"/project/projects/{project['id']}/submit", json={'version': project['version']})


def claim(api, project, declared='3', recognized='2', **values):
    doc = api.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Ground floor',
        'reason': 'Measured on site', 'lines': [{'key': 'work', 'declared_qty': declared}], **values})
    doc = api.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']})
    return api.post(f"/project/measurements/{doc['id']}/approve", json={'version': doc['version'],
        'reason': 'Reviewed site evidence', 'lines': [{'key': 'work', 'recognized_qty': recognized}]})


def test_project_materials_enter_mrp_only_after_approval_and_never_follow_measurements(owner, uoms, locations):
    item = product(owner, uoms)
    business = 'project-material-' + uuid.uuid4().hex
    material = {'key': 'concrete', 'product_id': item['id'], 'location_id': locations['MAIN'],
        'qty': '200', 'due_date': '2027-01-15', 'business_key': business}
    draft = agreement(owner, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [material]}])
    assert draft['tasks'][0]['materials'][0]['product']['code'] == item['code']
    assert suggestions(run(owner, locations['MAIN'], include_project=True), item) == []
    project = activate(owner, draft)
    transfer(owner, locations, item, 50, 1)
    assert suggestions(run(owner, locations['MAIN']), item) == []
    calculated = run(owner, locations['MAIN'], include_project=True)
    assert calculated['include_project'] is True
    assert sum(Decimal(row['qty']) for row in suggestions(calculated, item)) == 150
    source = next(row for row in calculated['snapshot']['demands'] if row.get('project_id') == project['id'])
    assert source['source_key'] == f"project:{project['id']}:concrete"
    assert source['task_key'] == 'work' and source['qty'] == '200' and source['delivered_qty'] == '0'
    assert 'unit_price' not in source
    claim(owner, project)
    assert sum(Decimal(row['qty']) for row in suggestions(run(owner, locations['MAIN'], include_project=True), item)) == 150
    demand(owner, item, locations['MAIN'], business_key=business, qty='200',
        customer_key=str(project['contract']['partner_id']), forecast_group='sales')
    assert sum(Decimal(row['qty']) for row in suggestions(run(owner, locations['MAIN'], include_project=True), item)) == 150
    owner.put(f"/project/projects/{project['id']}", json={'version': project['version'], 'title': project['title'],
        'tasks': [{'key': 'work', 'qty': '8', 'materials': [{**material, 'qty': '201'}]}]}, expect=409)


def test_project_material_mapping_validates_physical_scope_and_unique_identities(owner, uoms, locations):
    item = product(owner, uoms)
    service = product(owner, uoms, kind='service')
    material = {'key': 'raw', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}
    for bad in ([material, material], [{**material, 'product_id': service['id']}],
            [{**material, 'location_id': locations['QUALITY']}], [{**material, 'qty': '1.000001'}]):
        draft = agreement(owner, uoms)
        owner.put(f"/project/projects/{draft['id']}", json={'version': draft['version'], 'title': draft['title'],
            'tasks': [{'key': 'work', 'qty': '8', 'materials': bad}]}, expect=422)
        assert owner.get(f"/project/projects/{draft['id']}")['tasks'][0]['materials'] == []


def test_project_mrp_source_cannot_be_forged_or_read_without_project_access(owner, make_user, uoms, locations):
    item = product(owner, uoms)
    project = activate(owner, agreement(owner, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {'key': 'raw', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}]}]))
    planner = make_user('planning')
    count = planner.get('/plan/runs')['total']
    planner.post('/plan/runs', json={'location_id': locations['MAIN'], 'start_date': '2027-01-01',
        'end_date': '2027-01-31', 'include_project': True}, expect=403)
    assert planner.get('/plan/runs')['total'] == count
    owner.post('/plan/demands', json={'source_key': f"project:{project['id']}:raw", 'kind': 'project',
        'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}, expect=422)


@pytest.mark.parametrize('scope', ['own', 'department'])
def test_project_scoped_sources_cannot_leak_through_saved_mrp_runs(owner, admin, make_user, role_ids, uoms, locations, scope):
    item = product(owner, uoms)
    project = activate(owner, agreement(owner, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {'key': 'scoped', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}]}]))
    calculated = run(owner, locations['MAIN'], include_project=True)
    code = 'prj_scope_' + uuid.uuid4().hex[:8]
    role = admin.post('/core/roles', json={'code': code, 'name': {'en': 'Scoped project planning'},
        'permissions': ['project.read'], 'scope': scope, 'reason': 'Source scope regression'})
    role_ids[code] = role['id']
    reader = make_user('planning', code)
    reader.get(f"/project/projects/{project['id']}", expect=404)
    isolated = run(reader, locations['MAIN'], include_project=True)
    assert not any(row.get('project_id') == project['id'] for row in isolated['snapshot']['demands'])
    reader.get(f"/plan/runs/{calculated['id']}", expect=404)
    make_user('planning').get(f"/plan/runs/{calculated['id']}", expect=403)


def test_project_mrp_replay_rechecks_original_source_scope(admin, make_user, uoms, locations):
    from app.kernel.db import new_session
    from app.kernel.models import Role
    from sqlalchemy import select
    item = product(admin, uoms)
    activate(admin, agreement(admin, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {'key': 'replay', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}]}]))
    body = {'location_id': locations['MAIN'], 'start_date': '2027-01-01', 'end_date': '2027-01-31', 'include_project': True}
    planner = make_user('owner', 'planning')
    key = uuid.uuid4().hex
    calculated = planner.post('/plan/runs', json=body, key=key)
    assert planner.post('/plan/runs', json=body, key=key) == calculated
    with new_session() as db:
        role = db.execute(select(Role).where(Role.code == 'owner')).scalar_one()
        original = role.scope
        role.scope = 'own'
        db.commit()
    try:
        assert planner.get('/auth/me')['scopes']['project.read'] == 'own'
        planner.post('/plan/runs', json=body, key=key, expect=404)
    finally:
        with new_session() as db:
            db.execute(select(Role).where(Role.code == 'owner')).scalar_one().scope = original
            db.commit()


@pytest.mark.parametrize('action', ['convert', 'release'])
def test_project_mrp_order_replay_rechecks_original_source_scope(admin, make_user, uoms, locations, action):
    from app.kernel.db import new_session
    from app.kernel.models import Role
    from sqlalchemy import select
    item = product(admin, uoms)
    activate(admin, agreement(admin, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {'key': 'order', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}]}]))
    supplier = admin.post('/master/partners', json={'name': 'Project planning supplier', 'is_supplier': True})
    planner = make_user('owner', 'planning')
    calculated = run(planner, locations['MAIN'], include_project=True)
    suggestion = suggestions(calculated, item)[0]
    body = {'version': suggestion['version'], 'partner_id': supplier['id'], 'currency_code': 'THB', 'exchange_rate': '1', 'unit_price': '1'}
    key = uuid.uuid4().hex
    converted = planner.post(f"/plan/suggestions/{suggestion['id']}/convert", json=body, key=key)
    if action == 'release':
        order = planner.get(f"/purchase/orders/{converted['purchase_order_id']}")
        planner.post(f"/purchase/orders/{order['id']}/cancel", json={'version': order['version'], 'reason': 'Cancelled draft'})
        body = {'version': converted['version'], 'reason': 'Release cancelled project supply'}
        key = uuid.uuid4().hex
        converted = planner.post(f"/plan/suggestions/{suggestion['id']}/release", json=body, key=key)
    path = f"/plan/suggestions/{suggestion['id']}/{action}"
    assert planner.post(path, json=body, key=key) == converted
    with new_session() as db:
        role = db.execute(select(Role).where(Role.code == 'owner')).scalar_one()
        original = role.scope
        role.scope = 'own'
        db.commit()
    try:
        assert planner.get('/auth/me')['scopes']['project.read'] == 'own'
        planner.post(path, json=body, key=key, expect=404)
    finally:
        with new_session() as db:
            db.execute(select(Role).where(Role.code == 'owner')).scalar_one().scope = original
            db.commit()


def test_project_material_window_and_precise_unit_are_not_silently_rounded(owner, uoms, locations):
    unit = owner.post('/master/uoms', json={'code': 'P6-' + uuid.uuid4().hex[:8], 'name': {'en': 'Precise material unit'},
        'category_id': owner.get('/master/uoms')['uoms'][0]['category_id'], 'factor': '1', 'decimals': 6})
    item = product(owner, uoms, uom_id=unit['id'])
    main = next(row for row in owner.get('/stock/locations')['items'] if row['id'] == locations['MAIN'])
    other = owner.post('/stock/locations', json={'code': 'OTHER-' + uuid.uuid4().hex[:8], 'name': 'Other internal location',
        'kind': 'internal', 'warehouse_id': main['warehouse_id']})
    base = {'product_id': item['id'], 'location_id': locations['MAIN'], 'due_date': '2027-01-15'}
    activate(owner, agreement(owner, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {**base, 'key': 'exact', 'qty': '200.123456'}, {**base, 'key': 'later', 'qty': '2', 'due_date': '2027-02-01'},
        {**base, 'key': 'elsewhere', 'qty': '3', 'location_id': other['id']}]}]))
    calculated = run(owner, locations['MAIN'], include_project=True)
    assert sum(Decimal(row['qty']) for row in suggestions(calculated, item)) == Decimal('200.123456')
    assert [row['material_key'] for row in calculated['snapshot']['demands'] if row['product_id'] == item['id']] == ['exact']


def test_project_approval_invalidates_previous_mrp_conversion(owner, uoms, locations):
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'], qty='1')
    draft = agreement(owner, uoms, tasks=[{'key': 'work', 'qty': '8', 'materials': [
        {'key': 'new', 'product_id': item['id'], 'location_id': locations['MAIN'], 'qty': '10', 'due_date': '2027-01-15'}]}])
    calculated = run(owner, locations['MAIN'], include_project=True)
    activate(owner, draft)
    suggestion = suggestions(calculated, item)[0]
    result = owner.post(f"/plan/suggestions/{suggestion['id']}/convert", json={'version': suggestion['version'],
        'partner_id': 1, 'currency_code': 'THB', 'unit_price': '1'}, expect=409)
    assert result['error']['code'] == 'plan_stale'
    assert owner.get(f"/plan/runs/{calculated['id']}")['suggestions'][0]['status'] == 'proposed'


def test_project_adapter_is_optional_to_planning(owner, uoms, locations, monkeypatch):
    from app.modules.plan import service
    original = service.registry.get
    monkeypatch.setattr(service.registry, 'get', lambda module: None if module == 'PROJECT' else original(module))
    assert run(owner, locations['MAIN'])['status'] == 'success'
    owner.post('/plan/runs', json={'location_id': locations['MAIN'], 'start_date': '2027-01-01',
        'end_date': '2027-01-31', 'include_project': True}, expect=409)


def test_project_contract_scope_is_approved_and_frozen(owner, uoms):
    draft = agreement(owner, uoms)
    assert draft['status'] == 'draft' and draft['contract']['terms'] == 'Agreed retention and recovery'
    active = activate(owner, draft)
    assert active['status'] == 'active' and active['tasks'][0]['unit_price'] == '100'
    assert Decimal(active['tasks'][0]['qty']) == 8
    owner.put(f"/project/projects/{active['id']}", json={'version': active['version'], 'title': 'Overwrite', 'tasks': [{'key': 'work', 'qty': '9'}]}, expect=409)
    assert owner.get(f"/project/projects/{active['id']}")['title'] == active['title']


def test_project_declared_recognized_disputed_and_settlement_basis_are_separate(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    payment_count = owner.get('/settle/payments')['total']
    doc = claim(owner, project, deduction_amount='5')
    assert doc['status'] == 'approved'
    row = doc['lines'][0]
    assert Decimal(row['declared_qty']) == 3 and Decimal(row['recognized_qty']) == 2 and Decimal(row['disputed_qty']) == 1
    assert Decimal(doc['gross_work_amount']) == 200
    assert Decimal(doc['retention_amount']) == 20 and Decimal(doc['advance_recovery_amount']) == 40
    assert Decimal(doc['payable_amount']) == 135
    sources = owner.get('/settle/sources', params={'source_type': 'project.measurement', 'source_id': doc['id']})['items']
    source = next(item for item in sources if item['source_type'] == 'project.measurement' and item['source_id'] == doc['id'])
    assert Decimal(source['gross_amount']) == 135
    assert sum(Decimal(item['qty']) for item in source['lines']) == 2
    assert owner.get('/settle/payments')['total'] == payment_count
    current = owner.get(f"/project/projects/{project['id']}")
    assert Decimal(current['progress']['work']['recognized_qty']) == 2


def test_project_cumulative_limits_and_historical_corrections(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    first = claim(owner, project, declared='6', recognized='6')
    correction = claim(owner, project, declared='4', recognized='4', correction_of_id=first['id'])
    assert Decimal(correction['delta_qty']['work']) == -2
    assert Decimal(correction['advance_recovery_amount']) <= 0
    assert owner.get(f"/project/measurements/{first['id']}")['lines'][0]['recognized_qty'] == '6'
    assert Decimal(owner.get(f"/project/projects/{project['id']}")['progress']['work']['recognized_qty']) == 4
    duplicate = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Site',
        'reason': 'Duplicate correction', 'correction_of_id': first['id'], 'lines': [{'key': 'work', 'declared_qty': '3'}]}, expect=409)
    assert duplicate['error']['code'] == 'project_correction_conflict'
    claim(owner, project, declared='4', recognized='4')
    pending = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2027-01', 'location': 'Site',
        'reason': 'Additional claim', 'lines': [{'key': 'work', 'declared_qty': '1'}]})
    pending = owner.post(f"/project/measurements/{pending['id']}/submit", json={'version': pending['version']})
    owner.post(f"/project/measurements/{pending['id']}/approve", json={'version': pending['version'], 'reason': 'Over recognized scope',
        'lines': [{'key': 'work', 'recognized_qty': '1'}]}, expect=409)


def test_project_contract_obligations_block_boq_reduction_at_publication(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    original = owner.get(f"/boq/revisions/{project['boq_revision_id']}")
    draft = owner.post(f"/boq/revisions/{original['id']}/derive", json={'version': original['version'], 'reason': 'Reduce scope'})
    lines = [{key: value for key, value in line.items() if key != 'uom'} for line in draft['lines']]
    lines[1]['qty'] = '7'
    draft = owner.put(f"/boq/revisions/{draft['id']}", json={'version': draft['version'], 'title': draft['title'], 'lines': lines})
    owner.post(f"/boq/revisions/{draft['id']}/submit", json={'version': draft['version']}, expect=422)
    assert owner.get(f"/boq/revisions/{original['id']}")['effective_revision_id'] == original['id']


def test_project_permission_masking_idempotency_and_versions(owner, make_user, uoms):
    project = activate(owner, agreement(owner, uoms))
    reader = make_user('engineering')
    seen = reader.get(f"/project/projects/{project['id']}")
    assert seen['tasks'][0]['unit_price'] is None and seen['contract']['terms'] is None
    reader.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Site',
        'reason': 'No write access', 'lines': [{'key': 'work', 'declared_qty': '1'}]}, expect=403)
    key = uuid.uuid4().hex
    data = {'period': '2026-12', 'location': 'Site', 'reason': 'Idempotent claim', 'lines': [{'key': 'work', 'declared_qty': '1'}]}
    first = owner.post(f"/project/projects/{project['id']}/measurements", json=data, key=key)
    assert owner.post(f"/project/projects/{project['id']}/measurements", json=data, key=key)['id'] == first['id']
    owner.post(f"/project/projects/{project['id']}/measurements", json={**data, 'period': '2027-01'}, key=key, expect=409)
    owner.post(f"/project/measurements/{first['id']}/submit", json={'version': first['version'] + 1}, expect=409)
    make_user('warehouse').get(f"/project/projects/{project['id']}", expect=403)


def test_project_reviewer_cannot_recognize_undeclared_work(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    doc = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Site',
        'reason': 'Site quantity', 'lines': [{'key': 'work', 'declared_qty': '1'}]})
    doc = owner.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']})
    owner.post(f"/project/measurements/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Invalid recognition',
        'lines': [{'key': 'work', 'recognized_qty': '2'}]}, expect=422)
    assert owner.get(f"/project/measurements/{doc['id']}")['status'] == 'pending'


def test_project_corrections_release_only_the_recomputed_advance_cap(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    first = claim(owner, project, declared='6', recognized='6')
    second = claim(owner, project, declared='2', recognized='2')
    assert Decimal(first['advance_recovery_amount']) == 50
    assert Decimal(second['advance_recovery_amount']) == 0
    correction = claim(owner, project, declared='1.5', recognized='1.5', correction_of_id=first['id'])
    assert Decimal(correction['advance_recovery_amount']) == -20
    third = claim(owner, project, declared='4.5', recognized='4.5')
    assert Decimal(third['advance_recovery_amount']) == 20
    assert sum(Decimal(doc['advance_recovery_amount']) for doc in (first, second, correction, third)) == 50


def test_project_competing_corrections_recheck_history_on_recognition(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    first = claim(owner, project, declared='3', recognized='3')
    pending = []
    for qty in ('2', '1'):
        doc = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Site',
            'reason': 'Concurrent review', 'correction_of_id': first['id'], 'lines': [{'key': 'work', 'declared_qty': qty}]})
        pending.append(owner.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']}))
    owner.post(f"/project/measurements/{pending[0]['id']}/approve", json={'version': pending[0]['version'], 'reason': 'First reviewed correction',
        'lines': [{'key': 'work', 'recognized_qty': '2'}]})
    owner.post(f"/project/measurements/{pending[1]['id']}/approve", json={'version': pending[1]['version'], 'reason': 'Stale review',
        'lines': [{'key': 'work', 'recognized_qty': '1'}]}, expect=409)
    assert Decimal(owner.get(f"/project/projects/{project['id']}")['progress']['work']['recognized_qty']) == 2


@pytest.mark.parametrize('change', [
    "lines=jsonb_set(lines::jsonb, '{0,declared_qty}', '\"8\"')",
    "lines=jsonb_set(lines::jsonb, '{0,unit_price}', '\"8\"'), status='approved'",
    "basis='{}'",
    "status='draft'",
])
def test_project_pending_measurement_declared_basis_is_database_immutable(owner, uoms, change):
    from app.kernel.db import engine
    project = activate(owner, agreement(owner, uoms))
    doc = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2026-12', 'location': 'Site',
        'reason': 'Submitted evidence', 'lines': [{'key': 'work', 'declared_qty': '1'}]})
    doc = owner.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']})
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text(f'UPDATE project_measurement SET {change} WHERE id=:id'), {'id': doc['id']})
    assert owner.get(f"/project/measurements/{doc['id']}")['lines'][0]['declared_qty'] == '1'


def test_project_cumulative_claim_uses_recognized_baseline_only_once(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    claim(owner, project, declared='6', recognized='6')
    doc = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2027-01', 'location': 'Site',
        'reason': 'Cumulative site total', 'lines': [{'key': 'work', 'declared_qty': '8', 'mode': 'cumulative'}]})
    assert Decimal(doc['lines'][0]['declared_qty']) == 2
    assert Decimal(doc['lines'][0]['declared_input_qty']) == 8
    assert Decimal(doc['lines'][0]['prior_recognized_qty']) == 6
    doc = owner.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/project/measurements/{doc['id']}/approve", json={'version': doc['version'],
        'reason': 'Recognize current increment only', 'lines': [{'key': 'work', 'recognized_qty': '1.5'}]})
    assert Decimal(doc['lines'][0]['disputed_qty']) == Decimal('.5')
    assert Decimal(owner.get(f"/project/projects/{project['id']}")['progress']['work']['recognized_qty']) == Decimal('7.5')


def test_project_stale_cumulative_baseline_cannot_double_recognize(owner, uoms):
    project = activate(owner, agreement(owner, uoms))
    claim(owner, project, declared='6', recognized='6')
    doc = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2027-01', 'location': 'Site',
        'reason': 'Cumulative site total', 'lines': [{'key': 'work', 'declared_qty': '8', 'mode': 'cumulative'}]})
    doc = owner.post(f"/project/measurements/{doc['id']}/submit", json={'version': doc['version']})
    claim(owner, project, declared='1', recognized='1')
    result = owner.post(f"/project/measurements/{doc['id']}/approve", json={'version': doc['version'],
        'reason': 'Baseline changed during review', 'lines': [{'key': 'work', 'recognized_qty': '1'}]}, expect=409)
    assert result['error']['code'] == 'project_cumulative_baseline_changed'


@pytest.mark.parametrize('correction', [False, True])
def test_project_invalid_cumulative_declaration_cannot_reinterpret_history(owner, uoms, correction):
    project = activate(owner, agreement(owner, uoms))
    original = claim(owner, project, declared='6', recognized='6')
    result = owner.post(f"/project/projects/{project['id']}/measurements", json={'period': '2027-01', 'location': 'Site',
        'reason': 'Invalid cumulative replacement', 'lines': [{'key': 'work', 'declared_qty': '5', 'mode': 'cumulative'}],
        **({'correction_of_id': original['id']} if correction else {})}, expect=422)
    assert result['error']['code'] == ('project_cumulative_correction' if correction else 'project_cumulative_below_recognized')


def test_project_approved_measurement_has_database_history_guard(owner, uoms):
    from app.kernel.db import engine
    project = activate(owner, agreement(owner, uoms))
    doc = claim(owner, project)
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE project_measurement SET reason=:reason WHERE id=:id'), {'reason': 'Erase history', 'id': doc['id']})
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('DELETE FROM project_measurement WHERE id=:id'), {'id': doc['id']})
    assert owner.get(f"/project/measurements/{doc['id']}")['reason'] == doc['reason']
