import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.test_master import owner, product, uoms
from tests.test_stock import balance, locations, transfer
from tests.test_bom import create, publish
from tests.test_plan import demand, run, suggestions


def order(api, bom, location, **values):
    return api.post('/mfg/orders', json={'bom_revision_id': bom['id'], 'qty': '10', 'location_id': location,
        'start_date': '2027-01-10', 'due_date': '2027-01-15', 'batches': 1, **values}, key=uuid.uuid4().hex)


def action(api, doc, name, **values):
    return api.post(f"/mfg/orders/{doc['id']}/{name}", json={'version': doc['version'], **values}, key=uuid.uuid4().hex)


def setup(api, uoms, location):
    finished = product(api, uoms, kind='finished')
    raw = product(api, uoms, standard_cost='2')
    bom = publish(api, create(api, finished, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '2'}]))
    return finished, raw, bom, order(api, bom, location)


def test_mfg_partial_receipts_returns_and_exact_material_valuation(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    assert doc['status'] == 'draft' and doc['consumption_mode'] == 'issue_consumes'
    assert Decimal(doc['materials'][0]['planned_qty']) == 20
    transfer(admin, locations, raw, 30, 2)
    doc = action(admin, doc, 'submit')
    assert doc['status'] == 'released' and doc['snapshot']['revision_id'] == bom['id']
    doc = action(admin, doc, 'reserve')
    assert Decimal(doc['materials'][0]['reserved_qty']) == 20
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='12')
    first_issue = doc['movements'][0]
    assert Decimal(doc['materials'][0]['issued_qty']) == 12
    doc = action(admin, doc, 'finish', qty='4')
    assert Decimal(doc['completed_qty']) == 4 and doc['status'] == 'partial'
    assert Decimal(doc['receipts'][0]['material_value']) == 16
    doc = action(admin, doc, 'return', issue_id=first_issue['id'], qty='4', reason='Unused material')
    assert Decimal(doc['materials'][0]['issued_qty']) == 8
    admin.post(f"/mfg/orders/{doc['id']}/finish", json={'version': doc['version'], 'qty': '6'}, expect=409)
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='12')
    doc = action(admin, doc, 'finish', qty='6')
    assert doc['status'] == 'done' and Decimal(doc['completed_qty']) == 10
    assert Decimal(balance(admin, finished, locations['MAIN'])[0]['on_hand']) == 10
    assert Decimal(balance(admin, raw, locations['MAIN'])[0]['on_hand']) == 10
    assert sum(Decimal(row['material_value']) for row in doc['receipts']) == 40
    assert sum(Decimal(row['stock_value']) for row in doc['receipts']) == 40
    assert Decimal(doc['unallocated_material_value']) == 0
    assert doc['cost_completeness'] == 'material_only'


def test_mfg_uses_direct_semifinished_components_and_frozen_tree(admin, uoms, locations):
    top, semi, raw = [product(admin, uoms, kind=k) for k in ('finished', 'semi', 'raw')]
    child = publish(admin, create(admin, semi, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '2'}]))
    parent = publish(admin, create(admin, top, semi, base_qty='1', lines=[{'key': 'semi', 'product_id': semi['id'], 'qty': '1', 'child_revision_id': child['id']}]))
    doc = action(admin, order(admin, parent, locations['MAIN']), 'submit')
    before = doc['snapshot']
    assert [m['product_id'] for m in doc['materials']] == [semi['id']]
    newer = admin.post(f"/bom/revisions/{child['id']}/derive", json={'version': child['version'], 'reason': 'Change child'})
    newer = admin.put(f"/bom/revisions/{newer['id']}", json={'version': newer['version'], 'base_qty': '1', 'uom_id': semi['uom_id'],
        'lines': [{'key': 'raw', 'product_id': raw['id'], 'qty': '5'}]})
    publish(admin, newer)
    assert admin.get(f"/mfg/orders/{doc['id']}")['snapshot'] == before


def test_mfg_retries_and_parallel_finish_never_duplicate_stock(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    payload = {'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '20'}
    key = uuid.uuid4().hex
    issued = admin.post(f"/mfg/orders/{doc['id']}/issue", json=payload, key=key)
    assert admin.post(f"/mfg/orders/{doc['id']}/issue", json=payload, key=key) == issued
    admin.post(f"/mfg/orders/{doc['id']}/issue", json={**payload, 'qty': '19'}, key=key, expect=409)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: admin.client.post(f"/api/v1/mfg/orders/{doc['id']}/finish",
            json={'version': issued['version'], 'qty': '10'}, headers={'Idempotency-Key': uuid.uuid4().hex}), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    final = admin.get(f"/mfg/orders/{doc['id']}")
    assert len(final['receipts']) == 1 and Decimal(balance(admin, finished, locations['MAIN'])[0]['on_hand']) == 10


def test_mfg_return_cannot_undo_allocated_material_and_supplement_is_explicit(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 30, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    issue = doc['movements'][0]
    admin.post(f"/mfg/orders/{doc['id']}/issue", json={'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '1'}, expect=409)
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='1', reason='Verified additional consumption', supplemental=True)
    doc = action(admin, doc, 'finish', qty='5')
    admin.post(f"/mfg/orders/{doc['id']}/return", json={'version': doc['version'], 'issue_id': issue['id'], 'qty': '11', 'reason': 'Cannot undo output'}, expect=409)
    doc = action(admin, doc, 'finish', qty='5')
    assert sum(Decimal(r['material_value']) for r in doc['receipts']) == 42


def test_mfg_lot_tracking_and_atomic_failed_receipt(admin, uoms, locations):
    finished = product(admin, uoms, kind='finished', tracking='lot')
    raw = product(admin, uoms, tracking='lot')
    bom = publish(admin, create(admin, finished, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '1'}]))
    transfer(admin, locations, raw, 10, 2, lot='MFG-RAW')
    doc = action(admin, order(admin, bom, locations['MAIN']), 'submit')
    admin.post(f"/mfg/orders/{doc['id']}/issue", json={'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '10'}, expect=422)
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='10', lot_code='MFG-RAW')
    admin.post(f"/mfg/orders/{doc['id']}/finish", json={'version': doc['version'], 'qty': '10'}, expect=422)
    current = admin.get(f"/mfg/orders/{doc['id']}")
    assert current['version'] == doc['version'] and current['receipts'] == []
    doc = action(admin, doc, 'finish', qty='10', lot_code='MFG-FINISHED')
    assert doc['receipts'][0]['lot_code'] == 'MFG-FINISHED'


def test_mfg_permissions_masking_scope_and_admin_new_app(admin, make_user, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    reader = make_user('engineering')
    assert reader.get(f"/mfg/orders/{doc['id']}")['materials'][0]['standard_cost'] is None
    reader.post(f"/mfg/orders/{doc['id']}/submit", json={'version': doc['version']}, expect=403)
    make_user('sales').get('/mfg/orders', expect=403)
    from tests.conftest import Api, USER_PASSWORD
    role = admin.post('/core/roles', json={'code': 'mfg_' + uuid.uuid4().hex[:8], 'name': {'en': 'Own manufacturing'},
        'permissions': ['mfg.read', 'mfg.execute'], 'scope': 'own', 'active': True, 'reason': 'Scope test'})
    login = 'm' + uuid.uuid4().hex[:10]
    admin.post('/core/users', json={'login': login, 'name': login, 'password': USER_PASSWORD, 'role_ids': [role['id']], 'reason': 'Scope test'})
    restricted = Api(admin.client.app).login(login, USER_PASSWORD)
    assert restricted.get('/mfg/orders')['total'] == 0
    restricted.get(f"/mfg/orders/{doc['id']}", expect=404)
    restricted.post(f"/mfg/orders/{doc['id']}/finish", json={'version': doc['version'], 'qty': '1'}, expect=404)
    assert 'mfg' in [app['id'] for app in admin.get('/auth/me')['apps']]


def test_mfg_pending_approval_cannot_issue_and_cancel_releases_reservations(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 20, 2)
    admin.put('/core/approval-policies/mfg.order', json={'name': {'en': 'Manufacturing release'},
        'levels': [{'role_code': 'owner', 'min_amount': '0'}], 'allow_self_approve': False, 'active': True, 'reason': 'Test release'})
    try:
        doc = action(admin, doc, 'submit')
        assert doc['status'] == 'pending'
        admin.post(f"/mfg/orders/{doc['id']}/issue", json={'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '1'}, expect=409)
        doc = action(admin, doc, 'cancel', reason='Cancel pending task')
        assert doc['status'] == 'cancelled'
    finally:
        admin.put('/core/approval-policies/mfg.order', json={'levels': [], 'active': False, 'reason': 'Test cleanup'})
    doc = action(admin, order(admin, bom, locations['MAIN']), 'submit')
    doc = action(admin, doc, 'reserve')
    assert Decimal(doc['materials'][0]['reserved_qty']) == 20
    doc = action(admin, doc, 'cancel', reason='No materials issued')
    assert Decimal(doc['materials'][0]['reserved_qty']) == 0


def test_mfg_history_sql_guards(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    from app.kernel.db import engine
    for sql in (f"UPDATE mfg_order SET qty=11 WHERE id={doc['id']}",
                f"UPDATE mfg_material SET planned_qty=21 WHERE order_id={doc['id']}",
                f"DELETE FROM mfg_movement WHERE order_id={doc['id']}"):
        with pytest.raises(Exception):
            with engine().begin() as conn:
                conn.execute(text(sql))


def test_plan_manufacture_conversion_pending_components_and_execution_feedback(admin, uoms, locations):
    finished, raw, bom, unused = setup(admin, uoms, locations['MAIN'])
    action(admin, unused, 'cancel', reason='Use planned order')
    admin.post('/plan/policies', json={'product_id': finished['id'], 'location_id': locations['MAIN'], 'supply_kind': 'manufacture', 'bom_revision_id': bom['id']})
    demand(admin, finished, locations['MAIN'], qty='10')
    first = run(admin, locations['MAIN'])
    row = suggestions(first, finished)[0]
    key, body = uuid.uuid4().hex, {'version': row['version']}
    converted = admin.post(f"/plan/suggestions/{row['id']}/manufacture", json=body, key=key)
    assert admin.post(f"/plan/suggestions/{row['id']}/manufacture", json=body, key=key) == converted
    doc = admin.get(f"/mfg/orders/{converted['manufacturing_order_id']}")
    assert doc['status'] == 'draft' and Decimal(doc['qty']) == 10 and doc['plan_suggestion_id'] == row['id']
    second = run(admin, locations['MAIN'])
    assert not suggestions(second, finished)
    assert Decimal(suggestions(second, raw)[0]['qty']) == 20
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'reserve')
    third = run(admin, locations['MAIN'])
    assert not suggestions(third, finished) and not suggestions(third, raw)
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    doc = action(admin, doc, 'finish', qty='10')
    fourth = run(admin, locations['MAIN'])
    assert not suggestions(fourth, finished) and not suggestions(fourth, raw)


def test_plan_manufacturing_cancel_release_and_stale_conversion(admin, uoms, locations):
    finished, raw, bom, unused = setup(admin, uoms, locations['MAIN'])
    action(admin, unused, 'cancel', reason='Use MRP')
    admin.post('/plan/policies', json={'product_id': finished['id'], 'location_id': locations['MAIN'], 'supply_kind': 'manufacture', 'bom_revision_id': bom['id']})
    demand(admin, finished, locations['MAIN'], qty='10')
    first = run(admin, locations['MAIN'])
    row = suggestions(first, finished)[0]
    transfer(admin, locations, raw, 1, 2)
    result = admin.post(f"/plan/suggestions/{row['id']}/manufacture", json={'version': row['version']}, expect=409)
    assert result['error']['code'] == 'plan_stale'
    row = suggestions(run(admin, locations['MAIN']), finished)[0]
    converted = admin.post(f"/plan/suggestions/{row['id']}/manufacture", json={'version': row['version']})
    admin.post(f"/plan/suggestions/{row['id']}/release", json={'version': converted['version'], 'reason': 'Not cancelled'}, expect=409)
    doc = admin.get(f"/mfg/orders/{converted['manufacturing_order_id']}")
    action(admin, doc, 'cancel', reason='No longer needed')
    released = admin.post(f"/plan/suggestions/{row['id']}/release", json={'version': converted['version'], 'reason': 'Cancelled task'})
    assert released['status'] == 'released'
    assert Decimal(suggestions(run(admin, locations['MAIN']), finished)[0]['qty']) == 10
