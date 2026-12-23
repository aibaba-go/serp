from decimal import Decimal
import uuid

import pytest
from sqlalchemy import text

from tests.test_master import owner, product, uoms
from tests.test_stock import balance, locations, transfer


def standard(api):
    doc = api.post('/quality/standards', json={'code': 'QLT-' + uuid.uuid4().hex[:12], 'name': 'Incoming width inspection',
        'checks': [{'key': 'width', 'name': 'Width', 'minimum': '1.000001', 'maximum': '2.000001'}]})
    return api.post(f"/quality/standards/{doc['id']}/publish", json={'version': doc['version'], 'reason': 'Approved inspection limits'})


def inspection(api, p, locs, qty='5', value='0.9'):
    transfer(api, locs, p, qty, 10)
    held = transfer(api, locs, p, qty, kind='quality', source=locs['MAIN'], target=locs['QUALITY'])
    move = next(row for row in api.get('/stock/moves', params={'product_id': p['id']})['items']
        if row['origin_type'] == 'stock.transfer' and row['origin_id'] == held['id'])
    doc = api.post('/quality/inspections', json={'standard_id': standard(api)['id'], 'source_move_id': move['id'],
        'qty': qty, 'samples': [{'key': 'width', 'value': value}], 'reason': 'Incoming dimensional evidence'})
    return doc


def test_quality_failed_stock_remains_quarantined_and_cannot_bypass_inspection(owner, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    assert doc['result'] == 'fail'
    assert Decimal(balance(owner, p, locations['QUALITY'])[0]['available']) == 0
    attempt = owner.post('/stock/transfers', json={'kind': 'release', 'from_location_id': locations['QUALITY'],
        'to_location_id': locations['MAIN'], 'lines': [{'product_id': p['id'], 'qty': '5'}]})
    error = owner.post(f"/stock/transfers/{attempt['id']}/post", json={'version': attempt['version']}, expect=409)
    assert error['error']['code'] == 'quality_hold'
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Reviewed failure'})
    assert doc['status'] == 'approved' and doc['result'] == 'fail'
    assert Decimal(doc['remaining_qty']) == 5


def test_quality_concession_requires_explicit_authorization_without_rewriting_failed_values(owner, make_user, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirmed nonconformity'})
    quality = make_user('quality')
    quality.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'concession', 'qty': '3',
        'reason': 'Use with customer concession'}, expect=403)
    decision = owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'concession', 'qty': '3',
        'reason': 'Customer accepted reduced width'})
    assert decision['status'] == 'draft'
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 0
    decision = owner.post(f"/quality/dispositions/{decision['id']}/submit", json={'version': decision['version']})
    assert decision['status'] == 'approved'
    current = owner.get(f"/quality/inspections/{doc['id']}")
    assert current['checks'][0]['value'] == '0.9' and current['result'] == 'fail'
    assert current['standard']['checks'][0]['minimum'] == '1.000001'
    assert Decimal(current['remaining_qty']) == 2
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['available']) == 3
    owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'concession', 'qty': '3',
        'reason': 'Over-release'}, expect=409)


def test_quality_pass_releases_only_approved_qty_with_immutable_frozen_standard(owner, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations, value='1.000001')
    assert doc['result'] == 'pass'
    assert Decimal(balance(owner, p, locations['QUALITY'])[0]['available']) == 0
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Reviewed exact limit'})
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['available']) == 5
    assert Decimal(doc['remaining_qty']) == 0
    from app.kernel.db import engine
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE qlt_inspection SET result=:result WHERE id=:id'), {'result': 'fail', 'id': doc['id']})
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE qlt_standard SET checks=:checks WHERE id=:id'), {'checks': '[]', 'id': doc['standard']['id']})


def test_quality_source_claim_cannot_be_duplicated_or_overclaimed(owner, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    body = {'standard_id': doc['standard']['id'], 'source_move_id': doc['source_move_id'], 'qty': '1',
        'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Duplicate quantity assignment'}
    error = owner.post('/quality/inspections', json=body, expect=409)
    assert error['error']['code'] == 'quality_source_overclaimed'


def test_quality_pending_inspection_values_and_idempotency_are_guarded(owner, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    from app.kernel.db import engine
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE qlt_inspection SET checks=:checks WHERE id=:id'), {'checks': '[]', 'id': doc['id']})
    body = {'version': doc['version'], 'reason': 'Reviewed failed evidence'}
    key = uuid.uuid4().hex
    first = owner.post(f"/quality/inspections/{doc['id']}/approve", json=body, key=key)
    assert owner.post(f"/quality/inspections/{doc['id']}/approve", json=body, key=key) == first
    owner.post(f"/quality/inspections/{doc['id']}/approve", json=body, expect=409)


def test_quality_rejected_inspection_evidence_is_immutable(owner, uoms, locations):
    from app.kernel.db import engine
    from sqlalchemy.exc import DBAPIError
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/reject", json={'version': doc['version'], 'reason': 'Sampling evidence requires replacement'})
    assert doc['status'] == 'rejected' and doc['checks'][0]['value'] == '0.9'
    with pytest.raises(DBAPIError, match='Submitted quality evidence is immutable'), engine().begin() as conn:
        conn.execute(text('UPDATE qlt_inspection SET checks=:checks WHERE id=:id'), {'checks': '[]', 'id': doc['id']})
    assert owner.get(f"/quality/inspections/{doc['id']}")['checks'][0]['value'] == '0.9'


@pytest.mark.parametrize('reason', ['Return failed supplier goods', 'R' * 2000], ids=['normal-reason', 'maximum-reason'])
def test_quality_supplier_return_updates_authoritative_receipt_and_settlement(owner, uoms, locations, reason):
    from tests.test_purchase import order, receipt
    p = product(owner, uoms)
    supplier = owner.post('/master/partners', json={'name': 'Quality return supplier', 'is_supplier': True, 'currency_code': 'THB'})
    purchase = order(owner, p, supplier, qty=5, price='10')
    received = receipt(owner, purchase, locations['QUALITY'], 5)
    doc = owner.post('/quality/inspections', json={'standard_id': standard(owner)['id'], 'source_move_id': received['lines'][0]['move_id'],
        'qty': '5', 'samples': [{'key': 'width', 'value': '0.9'}], 'reason': 'Supplier nonconforming dimensions'})
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirmed failed receipt'})
    decision = owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'return', 'qty': '2', 'reason': reason})
    decision = owner.post(f"/quality/dispositions/{decision['id']}/submit", json={'version': decision['version']})
    assert decision['status'] == 'approved' and decision['move_id']
    purchase = owner.get(f"/purchase/orders/{purchase['id']}")
    assert Decimal(purchase['lines'][0]['returned_qty']) == 2 and Decimal(purchase['lines'][0]['open_qty']) == 2
    assert Decimal(balance(owner, p, locations['QUALITY'])[0]['on_hand']) == 3
    sources = owner.get('/settle/sources')['items']
    assert sum(Decimal(row['gross_amount']) for row in sources if row['source_type'] == 'purchase.return' and row['partner_id'] == supplier['id']) == -20


def test_quality_policy_requires_independent_disposition_approval(owner, make_user, admin, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirm failed evidence'})
    policy = admin.put('/core/approval-policies/quality.disposition', json={'levels': [{'role_code': 'owner', 'min_amount': '0'}],
        'allow_self_approve': False, 'active': True, 'reason': 'Independent quality decision'})
    try:
        decision = owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'concession', 'qty': '2', 'reason': 'Explicit customer concession'})
        decision = owner.post(f"/quality/dispositions/{decision['id']}/submit", json={'version': decision['version']})
        assert decision['status'] == 'pending'
        request = next(row for row in owner.get('/core/approvals?box=mine')['items'] if row['doc_type'] == 'quality.disposition' and row['doc_id'] == decision['id'])
        owner.post(f"/core/approvals/{request['id']}/decide", json={'version': request['version'], 'decision': 'approved'}, expect=403)
        assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 0
        reviewer = make_user('owner')
        reviewer.post(f"/core/approvals/{request['id']}/decide", json={'version': request['version'], 'decision': 'approved'})
        assert Decimal(balance(owner, p, locations['MAIN'])[0]['available']) == 2
        assert owner.get(f"/quality/inspections/{doc['id']}")['result'] == 'fail'
    finally:
        admin.put('/core/approval-policies/quality.disposition', json={'version': policy['version'], 'levels': [], 'active': False, 'reason': 'Restore isolated policy'})


def test_quality_manual_evidence_cannot_create_stock(owner, uoms):
    p = product(owner, uoms)
    doc = owner.post('/quality/inspections', json={'standard_id': standard(owner)['id'], 'product_id': p['id'], 'qty': '1',
        'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Manual engineering sample'})
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Reviewed sample without inventory'})
    assert doc['result'] == 'pass' and doc['source_move_id'] is None
    owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'release', 'qty': '1', 'reason': 'Cannot fabricate stock'}, expect=409)
    assert owner.get('/stock/moves', params={'product_id': p['id']})['total'] == 0


def restricted_user(admin, roles):
    from tests.conftest import Api, USER_PASSWORD
    ids = []
    for permissions, scope in roles:
        role = admin.post('/core/roles', json={'code': 'qlt_' + uuid.uuid4().hex[:12], 'name': {'en': 'Quality scope'},
            'permissions': permissions, 'scope': scope, 'active': True, 'reason': 'Quality scope verification'})
        ids.append(role['id'])
    login = 'qlt_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': login, 'password': USER_PASSWORD,
        'role_ids': ids, 'reason': 'Quality scope verification'})
    return Api(admin.client.app).login(login, USER_PASSWORD)


def test_quality_concession_creation_respects_sensitive_scope(owner, admin, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirm nonconformity'})
    user = restricted_user(admin, [(['quality.read', 'quality.write', 'stock.read'], 'all'), (['quality.read', 'quality.concession'], 'own')])
    user.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'concession', 'qty': '1',
        'reason': 'Not authorized for this evidence'}, expect=404)
    assert owner.get(f"/quality/inspections/{doc['id']}/dispositions")['items'] == []


def test_quality_source_scope_cannot_be_bypassed_by_broad_quality_access(owner, admin, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    user = restricted_user(admin, [(['quality.read', 'quality.write'], 'all'), (['stock.read'], 'own')])
    user.post('/quality/inspections', json={'standard_id': doc['standard_id'], 'source_move_id': doc['source_move_id'],
        'qty': '1', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Unowned source'}, expect=404)


def test_quality_parallel_dispositions_never_overallocate(owner, uoms, locations):
    from concurrent.futures import ThreadPoolExecutor
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirm failed evidence'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: owner.client.post(f"/api/v1/quality/inspections/{doc['id']}/dispositions",
            json={'kind': 'concession', 'qty': '3', 'reason': 'Concurrent allocation'},
            headers={'Idempotency-Key': uuid.uuid4().hex}), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    decisions = owner.get(f"/quality/inspections/{doc['id']}/dispositions")['items']
    assert len(decisions) == 1 and Decimal(decisions[0]['qty']) == 3
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 0


def test_quality_rework_requires_new_inspection_and_preserves_failed_parent(owner, uoms, locations):
    p = product(owner, uoms)
    doc = inspection(owner, p, locations)
    doc = owner.post(f"/quality/inspections/{doc['id']}/submit", json={'version': doc['version']})
    doc = owner.post(f"/quality/inspections/{doc['id']}/approve", json={'version': doc['version'], 'reason': 'Confirm failure'})
    target = owner.post('/stock/locations', json={'code': 'REWORK-' + uuid.uuid4().hex[:8], 'name': 'Rework quarantine',
        'kind': 'quality', 'warehouse_id': 1, 'usable': False})
    decision = owner.post(f"/quality/inspections/{doc['id']}/dispositions", json={'kind': 'rework', 'qty': '2',
        'to_location_id': target['id'], 'reason': 'Repair before reinspection'})
    decision = owner.post(f"/quality/dispositions/{decision['id']}/submit", json={'version': decision['version']})
    assert Decimal(balance(owner, p, target['id'])[0]['available']) == 0
    child = owner.post('/quality/inspections', json={'standard_id': doc['standard_id'], 'source_move_id': decision['move_id'],
        'qty': '2', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Reworked dimensions'})
    child = owner.post(f"/quality/inspections/{child['id']}/submit", json={'version': child['version']})
    child = owner.post(f"/quality/inspections/{child['id']}/approve", json={'version': child['version'], 'reason': 'Verified repaired goods'})
    assert child['result'] == 'pass' and child['source']['origin_id'] == decision['id']
    assert owner.get(f"/quality/inspections/{doc['id']}")['result'] == 'fail'
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['available']) == 2


def test_quality_master_only_runtime_supports_manual_evidence(owner, uoms):
    import os
    import subprocess
    import sys
    from app.kernel.plugin import registry
    p = product(owner, uoms)
    script = """
from app.main import create_app
from tests.conftest import Api, ADMIN_PASSWORD
from tests.test_quality import standard
api = Api(create_app()).login('admin', ADMIN_PASSWORD)
assert all(not path.startswith('/api/v1/stock') for path in api.client.app.openapi()['paths'])
row = api.post('/quality/inspections', json={'standard_id': standard(api)['id'], 'product_id': PRODUCT_ID,
    'qty': '1', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Manual evidence without inventory plugin'})
row = api.post(f"/quality/inspections/{row['id']}/submit", json={'version': row['version']})
row = api.post(f"/quality/inspections/{row['id']}/approve", json={'version': row['version'], 'reason': 'Approved manual evidence'})
assert row['result'] == 'pass' and row['source_move_id'] is None
api.post('/quality/inspections', json={'standard_id': row['standard_id'], 'source_move_id': 1, 'qty': '1',
    'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Unavailable stock integration'}, expect=422)
"""
    try:
        result = subprocess.run([sys.executable, '-c', f"PRODUCT_ID={p['id']}\n" + script],
            env={**os.environ, 'ERP_MODULES': 'CORE,MASTER,QUALITY'}, capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        registry.install()


def manufacturing_issued(api, units, locs):
    from tests.test_mfg import action, setup
    finished, raw, _, doc = setup(api, units, locs['MAIN'])
    transfer(api, locs, raw, 30, 2)
    doc = action(api, doc, 'submit')
    doc = action(api, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    return finished, raw, doc


def test_quality_manufacturing_completion_remains_quarantined_until_approved(admin, uoms, locations):
    from tests.test_mfg import action
    finished, _, doc = manufacturing_issued(admin, uoms, locations)
    doc = action(admin, doc, 'finish', qty='4', to_location_id=locations['QUALITY'])
    source = doc['receipts'][0]
    assert Decimal(source['stock_value']) == 16
    assert Decimal(balance(admin, finished, locations['QUALITY'])[0]['on_hand']) == 4
    assert Decimal(balance(admin, finished, locations['QUALITY'])[0]['available']) == 0
    assert not balance(admin, finished, locations['MAIN'])
    doc = action(admin, doc, 'finish', qty='6')
    assert doc['status'] == 'done' and Decimal(balance(admin, finished, locations['MAIN'])[0]['on_hand']) == 6
    inspected = admin.post('/quality/inspections', json={'standard_id': standard(admin)['id'],
        'source_move_id': source['stock_move_id'], 'qty': '4', 'samples': [{'key': 'width', 'value': '1.000001'}],
        'reason': 'Reviewed partial manufacturing completion'})
    assert inspected['source']['origin_module'] == 'MFG' and inspected['source']['origin_id'] == doc['id']
    assert 'value' not in inspected['source'] and 'unit_cost' not in inspected['source']
    inspected = admin.post(f"/quality/inspections/{inspected['id']}/submit", json={'version': inspected['version']})
    inspected = admin.post(f"/quality/inspections/{inspected['id']}/approve", json={'version': inspected['version'],
        'reason': 'Approved completion evidence'})
    assert inspected['status'] == 'approved' and Decimal(inspected['remaining_qty']) == 0
    assert Decimal(balance(admin, finished, locations['MAIN'])[0]['on_hand']) == 10
    assert Decimal(balance(admin, finished, locations['QUALITY'])[0]['on_hand']) == 0
    valuation = admin.get('/stock/valuations', params={'product_id': finished['id']})['items'][0]
    assert Decimal(valuation['qty']) == 10 and Decimal(valuation['value']) == 40


@pytest.mark.parametrize('destination', ['TRANSIT', 'SUPPLIER', 'inactive'])
def test_quality_manufacturing_completion_rejects_invalid_destination_atomically(admin, uoms, locations, destination):
    finished, _, doc = manufacturing_issued(admin, uoms, locations)
    if destination == 'inactive':
        target = admin.post('/stock/locations', json={'code': 'QLT-' + uuid.uuid4().hex[:12],
            'name': 'Inactive completion destination', 'kind': 'internal', 'warehouse_id': 1, 'active': False})['id']
    else:
        target = locations[destination]
    error = admin.post(f"/mfg/orders/{doc['id']}/finish", json={'version': doc['version'], 'qty': '4',
        'to_location_id': target}, expect=422)
    assert error['error']['code'] == 'mfg_completion_location'
    current = admin.get(f"/mfg/orders/{doc['id']}")
    assert current['version'] == doc['version'] and current['receipts'] == [] and Decimal(current['completed_qty']) == 0
    assert admin.get('/stock/moves', params={'product_id': finished['id']})['total'] == 0


def test_quality_manufacturing_source_enforces_partial_receipt_quantity_and_order_scope(admin, uoms, locations):
    from tests.test_mfg import action
    _, _, doc = manufacturing_issued(admin, uoms, locations)
    doc = action(admin, doc, 'finish', qty='4', to_location_id=locations['QUALITY'])
    body = {'standard_id': standard(admin)['id'], 'source_move_id': doc['receipts'][0]['stock_move_id'],
        'qty': '2', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Partial completion sample'}
    restricted = restricted_user(admin, [(['quality.read', 'quality.write', 'stock.read'], 'all'), (['mfg.read'], 'own')])
    restricted.post('/quality/inspections', json=body, expect=404)
    first = admin.post('/quality/inspections', json=body)
    assert Decimal(first['qty']) == 2
    error = admin.post('/quality/inspections', json={**body, 'qty': '3'}, expect=409)
    assert error['error']['code'] == 'quality_source_overclaimed'


def test_quality_cached_manufacturing_inspection_rechecks_revoked_source_permission(admin, uoms, locations):
    from tests.conftest import Api, USER_PASSWORD
    from tests.test_mfg import action
    _, _, doc = manufacturing_issued(admin, uoms, locations)
    doc = action(admin, doc, 'finish', qty='4', to_location_id=locations['QUALITY'])
    permissions = ['quality.read', 'quality.write', 'stock.read', 'mfg.read']
    role = admin.post('/core/roles', json={'code': 'mfg_qlt_' + uuid.uuid4().hex[:10], 'name': {'en': 'Manufacturing inspector'},
        'permissions': permissions, 'scope': 'all', 'active': True, 'reason': 'Source permission replay verification'})
    login = 'mfg_qlt_' + uuid.uuid4().hex[:10]
    admin.post('/core/users', json={'login': login, 'name': 'Manufacturing inspector', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Source permission replay verification'})
    user = Api(admin.client.app).login(login, USER_PASSWORD)
    body = {'standard_id': standard(admin)['id'], 'source_move_id': doc['receipts'][0]['stock_move_id'],
        'qty': '1', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Manufacturing source permission verification'}
    key = uuid.uuid4().hex
    first = user.post('/quality/inspections', json=body, key=key)
    assert first['source_move_id'] == body['source_move_id']
    admin.put(f"/core/roles/{role['id']}", json={'version': role['version'], 'name': role['name'],
        'permissions': [permission for permission in permissions if permission != 'mfg.read'],
        'scope': 'all', 'active': True, 'reason': 'Revoke manufacturing source access'})
    user.post('/quality/inspections', json=body, expect=403)
    user.post('/quality/inspections', json=body, key=key, expect=403)


def test_quality_manufacturing_origin_requires_a_real_matching_receipt(admin, uoms, locations):
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.http import load_principal
    from app.kernel.models import User
    from app.modules.stock.contracts import post_stock
    _, raw, doc = manufacturing_issued(admin, uoms, locations)
    with new_session() as db:
        ctx = Ctx(db=db, principal=load_principal(db, db.get(User, admin.get('/auth/me')['user']['id'])))
        move = post_stock(ctx, product_id=raw['id'], qty=Decimal('1'), from_location_id=locations['MAIN'],
            to_location_id=locations['QUALITY'], origin_module='MFG', origin_type='mfg.receipt', origin_id=doc['id'],
            reference='Invalid manufacturing source identity')
        db.commit()
    error = admin.post('/quality/inspections', json={'standard_id': standard(admin)['id'], 'source_move_id': move['id'],
        'qty': '1', 'samples': [{'key': 'width', 'value': '1.1'}], 'reason': 'Reject unmatched manufacturing evidence'}, expect=422)
    assert error['error']['code'] == 'quality_mfg_receipt_source'
