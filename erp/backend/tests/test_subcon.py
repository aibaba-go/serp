import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.kernel.db import new_session
from tests.test_master import owner, product, uoms
from tests.test_purchase import order, supplier
from tests.test_stock import locations, transfer


def task(api, units, locs, supplier, *, supplier_owned=False):
    raw, finished, fee = product(api, units), product(api, units), product(api, units, kind='service')
    purchase = order(api, fee, supplier, qty=10, price='3')
    payload = {'partner_id': supplier['id'], 'product_id': finished['id'], 'qty': '10', 'location_id': locs['MAIN'],
        'due_date': dt.date.today().isoformat(), 'purchase_order_id': purchase['id'],
        'purchase_order_line_id': purchase['lines'][0]['id'], 'service_qty': '10', 'reference': 'Original processing demand',
        'materials': [{'product_id': raw['id'], 'qty': '20', 'ownership': 'supplier' if supplier_owned else 'company'}]}
    doc = api.post('/subcon/tasks', json=payload)
    return raw, finished, purchase, doc, payload


def release(api, doc):
    return api.post(f"/subcon/tasks/{doc['id']}/submit", json={'version': doc['version']})


def send(api, doc, qty):
    return api.post(f"/subcon/tasks/{doc['id']}/send", json={'version': doc['version'],
        'material_id': doc['materials'][0]['id'], 'qty': str(qty)})


def receive(api, doc, purchase, qty, consumed, **overrides):
    payload = {'version': doc['version'], 'purchase_version': purchase['version'], 'qty': str(qty),
        'consumption': [{'material_id': doc['materials'][0]['id'], 'qty': str(consumed)}],
        'reason': 'Actual supplier processing receipt', **overrides}
    return api.post(f"/subcon/tasks/{doc['id']}/receive", json=payload)


def valuation(api, item):
    rows = api.get('/stock/valuations', params={'product_id': item['id']})['items']
    return {key: Decimal(rows[0][key]) for key in ('qty', 'value')} if rows else {'qty': Decimal(0), 'value': Decimal(0)}


def test_subcontract_supply_partial_receipts_and_unused_return_have_single_cost_and_ap(admin, uoms, locations, supplier):
    raw, finished, purchase, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 30, 2)
    doc = release(admin, doc)
    assert doc['status'] == 'released'
    doc = send(admin, doc, 20)
    assert Decimal(doc['materials'][0]['at_supplier_qty']) == 20
    assert valuation(admin, raw) == {'qty': 30, 'value': 60}
    custody = admin.get('/stock/balances', params={'product_id': raw['id'], 'location_id': doc['custody_location_id']})['items'][0]
    assert Decimal(custody['available']) == 0
    doc = receive(admin, doc, purchase, 4, 8)
    assert doc['status'] == 'partial'
    assert Decimal(doc['receipts'][0]['material_value']) == 16
    assert Decimal(doc['receipts'][0]['fee_value']) == 12
    purchase = admin.get(f"/purchase/orders/{purchase['id']}")
    doc = receive(admin, doc, purchase, 6, 10)
    assert doc['status'] == 'done' and Decimal(doc['completed_qty']) == 10
    assert valuation(admin, finished) == {'qty': 10, 'value': 66}
    doc = admin.post(f"/subcon/tasks/{doc['id']}/return-material", json={'version': doc['version'],
        'send_id': doc['movements'][0]['id'], 'qty': '2', 'reason': 'Return unused company material'})
    assert Decimal(doc['materials'][0]['at_supplier_qty']) == 0
    assert valuation(admin, raw) == {'qty': 12, 'value': 24}
    actual = admin.get(f"/purchase/orders/{purchase['id']}")
    assert actual['status'] == 'done' and Decimal(actual['lines'][0]['received_qty']) == 10
    assert admin.get('/purchase/receipts', params={'order_id': purchase['id']})['total'] == 2
    from app.kernel.models import Event
    with new_session() as db:
        events = list(db.execute(select(Event).where(Event.module == 'PURCHASE', Event.type == 'settlement.source.confirmed')).scalars())
    events = [row for row in events if any(line['order_id'] == purchase['id'] for line in row.payload['lines'])]
    assert len(events) == 2 and sum(Decimal(row.payload['lines'][0]['net_amount']) for row in events) == 30


def test_subcontract_supplier_owned_material_never_creates_company_raw_inventory(admin, uoms, locations, supplier):
    raw, finished, purchase, doc, _ = task(admin, uoms, locations, supplier, supplier_owned=True)
    doc = release(admin, doc)
    admin.post(f"/subcon/tasks/{doc['id']}/send", expect=422, json={'version': doc['version'],
        'material_id': doc['materials'][0]['id'], 'qty': '1'})
    doc = receive(admin, doc, purchase, 10, 20)
    assert doc['status'] == 'done'
    assert admin.get('/stock/moves', params={'product_id': raw['id']})['total'] == 0
    assert valuation(admin, finished) == {'qty': 10, 'value': 30}
    assert Decimal(doc['receipts'][0]['material_value']) == 0


def test_subcontract_receipt_rejects_overclaim_and_stale_purchase_atomically(admin, uoms, locations, supplier):
    raw, finished, purchase, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 20)
    body = {'version': doc['version'], 'purchase_version': purchase['version'], 'qty': '11',
        'consumption': [{'material_id': doc['materials'][0]['id'], 'qty': '20'}], 'reason': 'Invalid over receipt'}
    error = admin.post(f"/subcon/tasks/{doc['id']}/receive", expect=409, json=body)
    assert error['error']['code'] == 'subcon_over_receipt'
    error = admin.post(f"/subcon/tasks/{doc['id']}/receive", expect=409,
        json={**body, 'qty': '1', 'purchase_version': purchase['version'] - 1})
    assert error['error']['code'] == 'version_conflict'
    current = admin.get(f"/subcon/tasks/{doc['id']}")
    assert current['version'] == doc['version'] and not current['receipts']
    assert valuation(admin, raw) == {'qty': 20, 'value': 40}
    assert valuation(admin, finished) == {'qty': 0, 'value': 0}
    assert admin.get('/purchase/receipts', params={'order_id': purchase['id']})['total'] == 0


def test_subcontract_loss_is_a_separate_real_fact_not_duplicate_receipt_cost(admin, uoms, locations, supplier):
    raw, finished, purchase, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 20)
    doc = admin.post(f"/subcon/tasks/{doc['id']}/loss", json={'version': doc['version'],
        'material_id': doc['materials'][0]['id'], 'qty': '2', 'reason': 'Supplier handling loss'})
    assert Decimal(doc['movements'][-1]['value']) == 4
    doc = receive(admin, doc, purchase, 10, 18)
    assert valuation(admin, finished) == {'qty': 10, 'value': 66}
    assert Decimal(doc['materials'][0]['lost_qty']) == 2


def test_subcontract_quarantine_receipt_is_scoped_and_requires_quality_release(admin, make_user, uoms, locations, supplier):
    _, finished, purchase, doc, _ = task(admin, uoms, locations, supplier, supplier_owned=True)
    doc = receive(admin, release(admin, doc), purchase, 10, 20, to_location_id=locations['QUALITY'])
    receipt = doc['receipts'][0]
    standard = admin.post('/quality/standards', json={'code': 'SUB-' + uuid.uuid4().hex[:10],
        'name': 'Processed output inspection', 'checks': [{'key': 'width', 'name': 'Width', 'minimum': '1', 'maximum': '2'}]})
    standard = admin.post(f"/quality/standards/{standard['id']}/publish", json={'version': standard['version'], 'reason': 'Approved output standard'})
    inspection = admin.post('/quality/inspections', json={'standard_id': standard['id'], 'source_move_id': receipt['stock_move_id'],
        'qty': '10', 'samples': [{'key': 'width', 'value': '1.5'}], 'reason': 'Actual subcontract receipt inspection'})
    assert inspection['source']['origin_module'] == 'SUBCON'
    seen = admin.get('/stock/balances', params={'product_id': finished['id'], 'location_id': locations['QUALITY']})['items'][0]
    assert Decimal(seen['available']) == 0
    inspection = admin.post(f"/quality/inspections/{inspection['id']}/submit", json={'version': inspection['version']})
    inspection = admin.post(f"/quality/inspections/{inspection['id']}/approve", json={'version': inspection['version'], 'reason': 'Reviewed processed output'})
    assert inspection['status'] == 'approved'
    assert valuation(admin, finished) == {'qty': 10, 'value': 30}


def test_subcontract_replays_recheck_current_source_scope_and_mask_costs(admin, owner, make_user, uoms, locations, supplier):
    raw, _, _, doc, _ = task(owner, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = release(admin, doc)
    payload = {'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '2'}
    key = uuid.uuid4().hex
    updated = admin.post(f"/subcon/tasks/{doc['id']}/send", json=payload, key=key)
    assert admin.post(f"/subcon/tasks/{doc['id']}/send", json=payload, key=key) == updated
    warehouse = make_user('warehouse')
    seen = warehouse.get(f"/subcon/tasks/{doc['id']}")
    assert seen['fee_basis']['unit_price'] is None and seen['movements'][0]['value'] is None
    warehouse.post(f"/subcon/tasks/{doc['id']}/receive", expect=403, json={'version': updated['version'],
        'purchase_version': 1, 'qty': '1', 'consumption': [], 'reason': 'Forbidden fee receipt'})
    with new_session() as db:
        from app.kernel.models import Role
        row = db.execute(select(Role).where(Role.code == 'sysadmin')).scalar_one()
        row.scope = 'own'
        db.commit()
    try:
        admin.post(f"/subcon/tasks/{doc['id']}/send", expect=404, json=payload, key=key)
    finally:
        with new_session() as db:
            row = db.execute(select(Role).where(Role.code == 'sysadmin')).scalar_one()
            row.scope = 'all'
            db.commit()


def test_subcontract_approved_basis_and_facts_are_immutable(admin, uoms, locations, supplier):
    raw, _, _, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 2)
    with new_session() as db:
        with pytest.raises(DBAPIError, match='immutable'):
            db.execute(text('UPDATE sub_task SET qty=11 WHERE id=:id'), {'id': doc['id']})
    with new_session() as db:
        with pytest.raises(DBAPIError, match='immutable'):
            db.execute(text('DELETE FROM sub_movement WHERE task_id=:id'), {'id': doc['id']})


def test_subcontract_service_commitment_cannot_exceed_actual_purchase_line(admin, uoms, locations, supplier):
    _, _, _, doc, payload = task(admin, uoms, locations, supplier, supplier_owned=True)
    first = release(admin, doc)
    second = admin.post('/subcon/tasks', json=payload)
    error = admin.post(f"/subcon/tasks/{second['id']}/submit", expect=409, json={'version': second['version']})
    assert error['error']['code'] == 'subcon_service_overcommit'
    assert admin.get(f"/subcon/tasks/{second['id']}")['status'] == 'draft'
    assert first['status'] == 'released'


def test_subcontract_failed_consumption_rolls_back_service_receipt_and_ap(admin, uoms, locations, supplier):
    raw, finished, purchase, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 2)
    from app.kernel.models import Event
    with new_session() as db:
        before = db.execute(select(Event.id).where(Event.module == 'PURCHASE')).scalars().all()
    response = admin.post(f"/subcon/tasks/{doc['id']}/receive", expect=409, json={'version': doc['version'],
        'purchase_version': purchase['version'], 'qty': '4', 'consumption': [{'material_id': doc['materials'][0]['id'], 'qty': '8'}],
        'reason': 'Insufficient material at supplier'})
    assert response['error']['code'] == 'subcon_material_balance'
    actual = admin.get(f"/purchase/orders/{purchase['id']}")
    assert actual['version'] == purchase['version'] and Decimal(actual['lines'][0]['received_qty']) == 0
    assert admin.get('/purchase/receipts', params={'order_id': purchase['id']})['total'] == 0
    current = admin.get(f"/subcon/tasks/{doc['id']}")
    assert current['version'] == doc['version'] and len(current['movements']) == 1 and not current['receipts']
    assert valuation(admin, raw) == {'qty': 20, 'value': 40}
    assert valuation(admin, finished) == {'qty': 0, 'value': 0}
    with new_session() as db:
        assert db.execute(select(Event.id).where(Event.module == 'PURCHASE')).scalars().all() == before


def test_subcontract_partial_receipt_accepts_explicit_zero_for_unconsumed_material(admin, uoms, locations, supplier):
    _, _, purchase, _, payload = task(admin, uoms, locations, supplier, supplier_owned=True)
    second = product(admin, uoms)
    payload['materials'].append({'product_id': second['id'], 'qty': '5', 'ownership': 'company'})
    doc = release(admin, admin.post('/subcon/tasks', json=payload))
    body = {'version': doc['version'], 'purchase_version': purchase['version'], 'qty': '4', 'reason': 'No second material used in this batch',
        'consumption': [{'material_id': doc['materials'][0]['id'], 'qty': '8'}, {'material_id': doc['materials'][1]['id'], 'qty': '0'}]}
    doc = admin.post(f"/subcon/tasks/{doc['id']}/receive", json=body)
    assert doc['status'] == 'partial' and len(doc['movements']) == 1
    assert Decimal(doc['materials'][1]['consumed_qty']) == 0
    assert admin.get('/stock/moves', params={'product_id': second['id']})['total'] == 0
    assert Decimal(doc['receipts'][0]['fee_value']) == 12


@pytest.mark.parametrize('bad_lines', ['missing', 'duplicate', 'foreign', 'negative'])
def test_subcontract_rejects_invalid_consumption_before_business_facts(admin, uoms, locations, supplier, bad_lines):
    _, _, purchase, doc, _ = task(admin, uoms, locations, supplier, supplier_owned=True)
    doc = release(admin, doc)
    valid = {'material_id': doc['materials'][0]['id'], 'qty': '2'}
    lines = {'missing': [], 'duplicate': [valid, valid], 'foreign': [{**valid, 'material_id': 9999999}], 'negative': [{**valid, 'qty': '-1'}]}[bad_lines]
    admin.post(f"/subcon/tasks/{doc['id']}/receive", expect=422, json={'version': doc['version'], 'purchase_version': purchase['version'],
        'qty': '1', 'consumption': lines, 'reason': 'Invalid consumption evidence'})
    assert admin.get(f"/subcon/tasks/{doc['id']}")['version'] == doc['version']
    assert admin.get('/purchase/receipts', params={'order_id': purchase['id']})['total'] == 0


def test_subcontract_closure_preserves_unused_supply_until_returned(admin, uoms, locations, supplier):
    raw, _, _, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 2)
    response = admin.post(f"/subcon/tasks/{doc['id']}/close", expect=409, json={'version': doc['version'], 'reason': 'Close unused balance'})
    assert response['error']['code'] == 'subcon_material_remains'
    doc = admin.post(f"/subcon/tasks/{doc['id']}/return-material", json={'version': doc['version'], 'send_id': doc['movements'][0]['id'], 'qty': '2', 'reason': 'Original supply unused'})
    doc = admin.post(f"/subcon/tasks/{doc['id']}/close", json={'version': doc['version'], 'reason': 'No further processing required'})
    assert doc['status'] == 'closed' and len(doc['movements']) == 2
    assert valuation(admin, raw) == {'qty': 20, 'value': 40}


def test_subcontract_cost_import_uses_consumption_loss_and_actual_fee_once(admin, uoms, locations, supplier):
    raw, _, purchase, doc, _ = task(admin, uoms, locations, supplier)
    transfer(admin, locations, raw, 20, 2)
    doc = send(admin, release(admin, doc), 20)
    doc = admin.post(f"/subcon/tasks/{doc['id']}/loss", json={'version': doc['version'], 'material_id': doc['materials'][0]['id'], 'qty': '2', 'reason': 'Separate handling loss'})
    doc = receive(admin, doc, purchase, 10, 18)
    def create_cost():
        return admin.post('/cost/objects', json={'code': 'SUBC-' + uuid.uuid4().hex[:10], 'title': 'Processing actual cost',
            'lines': [{'key': 'raw', 'name': 'Company material including loss', 'category': 'material', 'product_id': raw['id'], 'qty': '20'},
                {'key': 'fee', 'name': 'Processing service', 'category': 'subcontract', 'qty': '10'}]})
    cost = create_cost()
    body = {'version': cost['version'], 'task_id': doc['id'], 'processing_key': 'fee', 'mappings': [{'material_id': doc['materials'][0]['id'], 'key': 'raw'}], 'reason': 'Actual processing cost sources'}
    imported = admin.post(f"/cost/objects/{cost['id']}/import-subcontract", json=body)
    assert len(imported['facts']) == 3
    assert sum(Decimal(row['amount']) for row in imported['facts']) == 70
    assert {row['basis']['source_kind'] for row in imported['facts']} == {'consume', 'loss', 'processing'}
    fee = next(row for row in imported['facts'] if row['basis']['source_kind'] == 'processing')
    assert fee['basis']['purchase_receipt_line_id'] == doc['receipts'][0]['purchase_receipt_line_id']
    replay = admin.post(f"/cost/objects/{cost['id']}/import-subcontract", json={**body, 'version': imported['version']})
    assert len(replay['facts']) == 3
    other = create_cost()
    response = admin.post(f"/cost/objects/{other['id']}/import-subcontract", expect=409, json={**body, 'version': other['version']})
    assert response['error']['code'] == 'cost_source_allocated'
    admin.post(f"/cost/facts/{fee['id']}/reverse", expect=409, json={'version': replay['version'], 'reason': 'Cannot reverse business source in COST'})


def test_subcontract_cost_source_prefix_is_reserved(admin):
    cost = admin.post('/cost/objects', json={'code': 'SUBC-' + uuid.uuid4().hex[:10], 'title': 'Reserved actual source', 'lines': [{'key': 'fee', 'name': 'Processing', 'category': 'subcontract', 'qty': '1'}]})
    error = admin.post(f"/cost/objects/{cost['id']}/facts", expect=422, json={'version': cost['version'], 'key': 'fee', 'source_key': 'subcon.receipt:9999', 'kind': 'accrual', 'qty': '1', 'amount': '3', 'reason': 'Cannot forge external source'})
    assert error['error']['code'] == 'cost_source'


def test_subcontract_cost_replay_rechecks_source_scope_without_quote_access(admin, uoms, locations, supplier, make_user, role_ids):
    _, _, purchase, doc, _ = task(admin, uoms, locations, supplier, supplier_owned=True)
    doc = receive(admin, release(admin, doc), purchase, 4, 8)
    code = 'subcost_' + uuid.uuid4().hex[:10]
    role = admin.post('/core/roles', json={'code': code, 'name': {'en': 'Subcontract cost reviewer'}, 'scope': 'all',
        'permissions': ['cost.read', 'cost.write', 'subcon.read', 'field.cost'], 'reason': 'Scoped cost acceptance'})
    role_ids[code] = role['id']
    user = make_user(code)
    cost = user.post('/cost/objects', json={'code': code, 'title': 'Actual processing', 'lines': [
        {'key': 'raw', 'name': 'Supplier-owned material', 'category': 'material', 'qty': '20'},
        {'key': 'fee', 'name': 'Actual service', 'category': 'subcontract', 'qty': '10'}]})
    body = {'version': cost['version'], 'task_id': doc['id'], 'processing_key': 'fee',
        'mappings': [{'material_id': doc['materials'][0]['id'], 'key': 'raw'}], 'reason': 'Reviewed actual sources'}
    key = uuid.uuid4().hex
    seen = user.post(f"/cost/objects/{cost['id']}/import-subcontract", json=body, key=key)
    assert sum(Decimal(row['amount']) for row in seen['facts']) == 12
    assert all('fee' not in row['basis'] and 'unit_price' not in row['basis'] for row in seen['facts'])
    from app.kernel.models import Role
    try:
        with new_session() as db:
            db.get(Role, role['id']).scope = 'own'
            db.commit()
        user.post(f"/cost/objects/{cost['id']}/import-subcontract", expect=404, json=body, key=key)
        assert len(user.get(f"/cost/objects/{cost['id']}")['facts']) == 2
    finally:
        with new_session() as db:
            db.get(Role, role['id']).scope = 'all'
            db.commit()
