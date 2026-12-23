import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from tests.test_master import owner, product, uoms
from tests.test_stock import locations


def body(p, material, **kw):
    return {'code': 'B-' + uuid.uuid4().hex[:10], 'product_id': p['id'], 'base_qty': '100',
            'uom_id': p['uom_id'], 'lines': [{'key': 'material', 'product_id': material['id'], 'qty': '20'}], **kw}


def create(api, p, material, **kw):
    return api.post('/bom', json=body(p, material, **kw))


def publish(api, doc):
    return api.post(f"/bom/revisions/{doc['id']}/submit", json={'version': doc['version']}, key=uuid.uuid4().hex)


def expand(api, doc, qty='100', **kw):
    return api.get(f"/bom/revisions/{doc['id']}/expand", params={'qty': qty, **kw})


def test_bom_activity_snapshot_counts_simulation_comparison_and_export(owner, uoms, locations):
    from tests.test_stock import transfer
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms, standard_cost='2')
    doc = publish(owner, create(owner, p, material))
    revised = owner.post(f"/bom/revisions/{doc['id']}/derive", json={'version': doc['version'], 'reason': 'Dashboard revision'})
    transfer(owner, locations, material, 5, 2)
    params = {'bom_id': doc['bom_id'], 'revision_id': doc['id'], 'qty': '100', 'batches': 1,
              'other_id': revised['id'], 'location_id': locations['MAIN']}
    data = owner.get('/bom/activity', params=params)
    assert data['consistency'] == 'repeatable_read' and data['cutoff']
    assert data['summary'] == {'products': 1, 'revisions': 2, 'published': 1, 'pending': 0, 'draft': 1, 'inactive': 0, 'rejected': 0, 'published_in_period': 1}
    assert Decimal(data['simulation']['cost_total']) == 40
    assert Decimal(data['simulation']['materials'][0]['reference_gap']) == 15
    assert data['comparison']['from_id'] == revised['id']
    assert data['mrp']['state'] == 'not_calculated' and data['mrp']['risk_materials'] is None
    assert any(row['action'] == 'revision.publish' for row in data['activities']['items'])
    assert all('detail' not in row and 'login' not in row and 'summary' not in row for row in data['activities']['items'])
    csv = owner.get('/bom/activity/export', params=params).content.decode('utf-8-sig')
    assert 'published_standard_cost_snapshot' in csv and material['code'] in csv
    assert 'reference_gap' in csv
    assert 'bom' in {row['id'] for row in owner.get('/analytics/themes')['items']}
    assert any(row['key'] == 'bom.published' for row in owner.get('/analytics/overview', params={'theme': 'bom'})['metrics'])


def test_bom_activity_cost_permissions_and_period_do_not_change_current_state(owner, make_user, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms, standard_cost='9')
    doc = publish(owner, create(owner, p, material))
    reader = make_user('engineering')
    data = reader.get('/bom/activity', params={'bom_id': doc['bom_id'], 'revision_id': doc['id'], 'start_date': '2000-01-01', 'end_date': '2000-01-31'})
    assert data['summary']['published'] == 1 and data['summary']['published_in_period'] == 0
    assert data['activities']['total'] == 0
    assert data['simulation']['cost_total'] is None and data['simulation']['completeness'] == 'restricted'
    assert data['simulation']['materials'][0]['unit_cost'] is None
    reader.get('/bom/activity/export', expect=403)
    make_user('warehouse').get('/bom/activity', expect=403)
    owner.get('/bom/activity', params={'start_date': '2027-02-01', 'end_date': '2027-01-01'}, expect=422)
    owner.get('/bom/activity', params={'qty': '-1'}, expect=422)


def test_bom_activity_mrp_matching_freshness_and_locked_production(owner, uoms, locations):
    from tests.test_plan import demand, run
    from tests.test_mfg import order
    from tests.test_stock import transfer
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material, base_qty='1', lines=[{'key': 'material', 'product_id': material['id'], 'qty': '2'}]))
    production = order(owner, doc, locations['MAIN'])
    owner.post('/plan/policies', json={'product_id': p['id'], 'location_id': locations['MAIN'], 'supply_kind': 'manufacture', 'bom_revision_id': doc['id']})
    demand(owner, p, locations['MAIN'], qty='100')
    batch = run(owner, locations['MAIN'])
    params = {'bom_id': doc['bom_id'], 'revision_id': doc['id'], 'location_id': locations['MAIN'], 'start_date': '2027-01-01', 'end_date': '2027-01-31'}
    data = owner.get('/bom/activity', params=params)
    assert data['mrp']['state'] == 'current' and data['mrp']['run_id'] == batch['id']
    assert data['mrp']['risk_materials'] == 1
    assert sum(Decimal(row['net_qty']) for row in data['mrp']['items']) == 200
    assert data['production']['items'][0]['id'] == production['id']
    assert data['production']['items'][0]['bom_revision_id'] == doc['id']
    assert owner.get('/bom/activity', params={**params, 'end_date': '2027-01-30'})['mrp']['state'] == 'not_calculated'
    transfer(owner, locations, material, 1, 1)
    stale = owner.get('/bom/activity', params=params)['mrp']
    assert stale['state'] == 'stale' and stale['risk_materials'] is None and stale['items'] == []


def test_bom_activity_own_scope_excludes_versions_activity_and_comparisons(owner, admin, uoms):
    from app.kernel.context import Ctx, Principal
    from app.kernel.db import new_session
    from app.modules.bom.dashboard import collect
    from app.modules.bom.api import ActivityIn
    from app.kernel.errors import NotFound
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material))
    principal = Principal(admin.get('/auth/me')['user']['id'], 'scope-test', 'Scope test', None, [], {'bom.read': 'own', 'analytics.read': 'all'})
    with new_session() as db:
        result = collect(Ctx(db, principal), ActivityIn())
        assert result['summary']['revisions'] == 0 and result['activities']['total'] == 0
        with pytest.raises(NotFound):
            collect(Ctx(db, principal), ActivityIn(revision_id=doc['id']))


def test_bom_create_publish_and_exact_base_quantity(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = create(owner, p, material)
    assert doc['status'] == 'draft' and doc['revision'] == 1
    doc = publish(owner, doc)
    assert doc['status'] == 'published'
    assert Decimal(expand(owner, doc, '1500')['leaves'][0]['qty']) == 300
    assert owner.get('/bom', params={'q': doc['code']})['total'] == 1


@pytest.mark.parametrize('loss_type,rate,expected', [('addition', '0.05', '315'), ('yield', '0.95', '315.789474')])
def test_bom_loss_models_and_explicit_batch_assumption(owner, uoms, loss_type, rate, expected):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material, lines=[{'key': 'm', 'product_id': material['id'],
        'qty': '20', 'loss_type': loss_type, 'loss_rate': rate, 'fixed_qty': '2'}]))
    result = expand(owner, doc, '1500', batches=3)
    assert Decimal(result['leaves'][0]['qty']) == Decimal(expected) + 6
    assert result['batches'] == 3
    assert Decimal(expand(owner, doc, '0')['leaves'][0]['qty']) == 0


def test_bom_multilevel_reuse_and_frozen_child_versions(owner, uoms):
    top, semi, raw = [product(owner, uoms, kind=k) for k in ('finished', 'semi', 'raw')]
    child = publish(owner, create(owner, semi, raw))
    parent = publish(owner, create(owner, top, semi, base_qty='1', lines=[
        {'key': 'left', 'product_id': semi['id'], 'qty': '1', 'child_revision_id': child['id']},
        {'key': 'right', 'product_id': semi['id'], 'qty': '2', 'child_revision_id': child['id']}]))
    before = expand(owner, parent, '100')
    assert sum(Decimal(l['qty']) for l in before['leaves']) == 60
    revised = owner.post(f"/bom/revisions/{child['id']}/derive", json={'version': child['version'], 'reason': 'New structure'})
    revised = owner.put(f"/bom/revisions/{revised['id']}", json={'version': revised['version'], 'base_qty': '100',
        'uom_id': semi['uom_id'], 'lines': [{'key': 'material', 'product_id': raw['id'], 'qty': '50'}]})
    publish(owner, revised)
    assert expand(owner, parent, '100') == before
    assert owner.get('/bom/where-used', params={'product_id': raw['id']})['total'] >= 2


def test_bom_published_history_and_stable_line_comparison(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material))
    changed = {'version': doc['version'], 'base_qty': '1', 'uom_id': p['uom_id'], 'lines': []}
    owner.put(f"/bom/revisions/{doc['id']}", json=changed, expect=409)
    new = owner.post(f"/bom/revisions/{doc['id']}/derive", json={'version': doc['version'], 'reason': 'Change quantity'})
    assert new['source_revision_id'] == doc['id'] and new['revision'] == 2
    new = owner.put(f"/bom/revisions/{new['id']}", json={'version': new['version'], 'base_qty': '100',
        'uom_id': p['uom_id'], 'lines': [{'key': 'material', 'product_id': material['id'], 'qty': '21'}]})
    diff = owner.get(f"/bom/revisions/{new['id']}/compare", params={'other_id': doc['id']})
    assert diff['lines'][0]['change'] == 'changed' and diff['lines'][0]['key'] == 'material'
    owner.post(f"/bom/revisions/{doc['id']}/retire", json={'version': doc['version'], 'reason': 'Superseded'})
    assert Decimal(expand(owner, doc, '100')['leaves'][0]['qty']) == 20


def test_bom_historical_labels_and_missing_cost_stay_explicit(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material))
    owner.put(f"/master/products/{material['id']}", json={**material, 'name': 'Renamed material', 'active': False})
    result = expand(owner, doc)
    assert result['leaves'][0]['name'] == 'Test item'
    assert result['cost_total'] is None and result['completeness'] == 'missing'
    assert result['leaves'][0]['unit_cost'] is None


def test_bom_permissions_scopes_and_cost_masking(owner, make_user, uoms, admin):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms, standard_cost='2')
    doc = publish(owner, create(owner, p, material))
    engineering = make_user('engineering')
    result = expand(engineering, doc)
    assert result['cost_total'] is None and 'cost_total' in result['masked']
    assert result['leaves'][0]['unit_cost'] is None
    engineering.post(f"/bom/revisions/{doc['id']}/retire", json={'version': doc['version'], 'reason': 'Unauthorized'}, expect=403)
    assert admin.get(f"/bom/revisions/{doc['id']}/expand")['cost_total'] is not None
    role = admin.post('/core/roles', json={'code': 'bom_' + uuid.uuid4().hex[:8], 'name': {'en': 'Own BOM'},
        'permissions': ['bom.read'], 'scope': 'own', 'active': True, 'reason': 'Scope test'})
    from tests.conftest import Api, USER_PASSWORD
    login = 'b' + uuid.uuid4().hex[:10]
    admin.post('/core/users', json={'login': login, 'name': login, 'password': USER_PASSWORD, 'role_ids': [role['id']], 'reason': 'Scope test'})
    restricted = Api(admin.client.app).login(login, USER_PASSWORD)
    assert restricted.get('/bom')['total'] == 0
    restricted.get(f"/bom/revisions/{doc['id']}", expect=404)
    restricted.get(f"/bom/revisions/{doc['id']}/expand", expect=404)
    assert restricted.get('/bom/where-used', params={'product_id': material['id']})['total'] == 0


def test_bom_self_reference_cycle_and_invalid_child_are_rejected(owner, uoms):
    p, semi, material = [product(owner, uoms, kind=k) for k in ('finished', 'semi', 'raw')]
    owner.post('/bom', json=body(p, p), expect=422)
    child = publish(owner, create(owner, semi, p))
    owner.post('/bom', json=body(p, semi, lines=[{'key': 'm', 'product_id': semi['id'], 'qty': '1', 'child_revision_id': child['id']}]), expect=422)
    draft = create(owner, semi, material)
    owner.post('/bom', json=body(p, semi, lines=[{'key': 'm', 'product_id': semi['id'], 'qty': '1', 'child_revision_id': draft['id']}]), expect=409)
    owner.post('/bom', json=body(p, material, lines=[{'key': 'm', 'product_id': material['id'], 'qty': '1', 'child_revision_id': child['id']}]), expect=422)


@pytest.mark.parametrize('change', [{'base_qty': '0'}, {'lines': [{'key': 'm', 'product_id': -1, 'qty': '1'}]},
    {'lines': [{'key': 'm', 'product_id': 1, 'qty': '1', 'loss_type': 'yield', 'loss_rate': '0'}]}])
def test_bom_invalid_quantities_never_persist(owner, uoms, change):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    data = body(p, material, **change)
    owner.post('/bom', json=data, expect=422)
    assert owner.get('/bom', params={'q': data['code']})['total'] == 0


def test_bom_empty_draft_and_duplicate_keys(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = create(owner, p, material, lines=[])
    owner.post(f"/bom/revisions/{doc['id']}/submit", json={'version': doc['version']}, expect=422)
    owner.post('/bom', json=body(p, material, lines=[{'key': 'm', 'product_id': material['id'], 'qty': '1'}] * 2), expect=422)
    service = product(owner, uoms, kind='service')
    owner.post('/bom', json=body(p, service), expect=422)


def test_bom_idempotency_and_optimistic_concurrency(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    data, key = body(p, material), uuid.uuid4().hex
    doc = owner.post('/bom', json=data, key=key)
    assert owner.post('/bom', json=data, key=key) == doc
    owner.post('/bom', json={**data, 'base_qty': '200'}, key=key, expect=409)
    update = {k: data[k] for k in ('base_qty', 'uom_id', 'lines')}
    owner.put(f"/bom/revisions/{doc['id']}", json=update, expect=422)
    owner.put(f"/bom/revisions/{doc['id']}", json={**update, 'version': doc['version']})
    owner.put(f"/bom/revisions/{doc['id']}", json={**update, 'version': doc['version']}, expect=409)


def test_bom_parallel_revision_numbers_are_unique(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material))
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.http import _principal
    from app.modules.bom.api import ActionIn
    from app.modules.bom.service import derive_revision
    from starlette.requests import Request
    cookie = owner.client.cookies.get('erp_session')

    def derive(_):
        with new_session() as db:
            request = Request({'type': 'http', 'headers': [(b'cookie', f'erp_session={cookie}'.encode())]})
            result = derive_revision(Ctx(db, _principal(db, request)), doc['id'], ActionIn(version=doc['version'], reason='Parallel revision'))
            db.commit()
            return result['revision']

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(derive, range(2))) == [2, 3]


def test_bom_independent_approval_revalidates_and_locks_attachments(owner, admin, make_user, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    editor = make_user('engineering')
    doc = create(editor, p, material)
    admin.put('/core/approval-policies/bom.revision', json={'name': {'en': 'Technical publication'},
        'levels': [{'role_code': 'owner', 'min_amount': '0'}], 'allow_self_approve': False, 'active': True, 'reason': 'Test policy'})
    try:
        doc = publish(editor, doc)
        assert doc['status'] == 'pending'
        editor.put(f"/bom/revisions/{doc['id']}", json={'version': doc['version'], 'base_qty': '1', 'uom_id': p['uom_id'], 'lines': []}, expect=409)
        pending = next(r for r in owner.get('/core/approvals')['items'] if r['doc_type'] == 'bom.revision' and r['doc_id'] == doc['id'])
        owner.post(f"/core/approvals/{pending['id']}/decide", json={'decision': 'approved', 'version': pending['version']})
        assert owner.get(f"/bom/revisions/{doc['id']}")['status'] == 'published'
        editor.post('/core/attachments', expect=409, data={'owner_type': 'bom.revision', 'owner_id': str(doc['id'])},
            files={'file': ('drawing.txt', b'locked drawing', 'text/plain')})
    finally:
        admin.put('/core/approval-policies/bom.revision', json={'name': {'en': 'Technical publication'}, 'levels': [], 'active': True, 'reason': 'Reset policy'})


def test_bom_json_null_draft_remains_editable_and_not_where_used(owner, uoms):
    from sqlalchemy import text
    from app.kernel.db import new_session
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = create(owner, p, material)
    with new_session() as db:
        db.execute(text("UPDATE bom_revision SET snapshot = 'null'::jsonb WHERE id = :id"), {'id': doc['id']})
        db.commit()
    owner.get('/bom/where-used', params={'product_id': material['id']})
    updated = owner.put(f"/bom/revisions/{doc['id']}", json={'version': doc['version'], 'base_qty': '101',
        'uom_id': p['uom_id'], 'lines': [{'key': 'material', 'product_id': material['id'], 'qty': '20'}]})
    assert Decimal(updated['base_qty']) == 101


@pytest.mark.parametrize('statement', ["UPDATE bom_revision SET note = 'altered' WHERE id = :id",
    'DELETE FROM bom_revision WHERE id = :id', 'UPDATE bom_line SET qty = 21 WHERE revision_id = :id'])
def test_bom_database_rejects_published_history_mutation(owner, uoms, statement):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.kernel.db import new_session
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms)
    doc = publish(owner, create(owner, p, material))
    with new_session() as db, pytest.raises(DBAPIError, match='immutable'):
        db.execute(text(statement), {'id': doc['id']})
    assert Decimal(expand(owner, doc)['leaves'][0]['qty']) == 20


def test_bom_zero_cost_is_complete_and_base_unit_conversion_is_exact(owner, uoms):
    p, material = product(owner, uoms, kind='finished'), product(owner, uoms, standard_cost='0')
    doc = publish(owner, create(owner, p, material, base_qty='2', uom_id=uoms['dozen']))
    result = expand(owner, doc, '24')
    assert Decimal(result['leaves'][0]['qty']) == 20
    assert Decimal(result['cost_total']) == 0 and result['completeness'] == 'complete'
    owner.post('/bom', json=body(p, material, uom_id=uoms['kg']), expect=422)


def test_bom_base_does_not_depend_on_business_plugins():
    from app.kernel.config import BASE_MODULES
    from app.kernel.plugin import Registry
    assert 'BOM' not in BASE_MODULES
    assert set(Registry().load(list(BASE_MODULES)).ids) == set(BASE_MODULES)
    assert Registry().load(['CORE', 'MASTER', 'BOM']).ids == ['CORE', 'MASTER', 'BOM']
