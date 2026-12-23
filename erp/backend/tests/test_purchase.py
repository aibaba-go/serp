from decimal import Decimal
import uuid

import pytest
from sqlalchemy import select

from tests.test_master import owner, product, uoms
from tests.test_stock import locations, balance


def key():
    return uuid.uuid4().hex


@pytest.fixture(scope='session')
def supplier(owner):
    return owner.post('/master/partners', json={'name': 'บริษัท ผู้ขายทดสอบ จำกัด', 'is_supplier': True, 'currency_code': 'THB'})


def order(api, p, supplier, qty=100, price='30'):
    doc = api.post('/purchase/orders', json={'partner_id': supplier['id'], 'currency_code': 'THB', 'exchange_rate': '1',
        'lines': [{'product_id': p['id'], 'qty': str(qty), 'unit_price': price}]}, key=key())
    return api.post(f"/purchase/orders/{doc['id']}/submit", json={'version': doc['version']}, key=key())


def receipt(api, doc, loc, qty):
    return api.post(f"/purchase/orders/{doc['id']}/receipts", json={'version': doc['version'], 'location_id': loc,
        'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': str(qty)}]}, key=key())


def test_purchase_receive_60_return_10_receive_50(owner, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier)
    first = receipt(owner, doc, locations['MAIN'], 60)
    returned = owner.post(f"/purchase/receipts/{first['id']}/returns", json={'reason': 'Ten rejected by supplier',
                    'lines': [{'receipt_line_id': first['lines'][0]['id'], 'qty': '10'}]}, key=key())
    doc = owner.get(f"/purchase/orders/{doc['id']}")
    assert Decimal(doc['lines'][0]['open_qty']) == 50
    last = receipt(owner, doc, locations['MAIN'], 50)
    doc = owner.get(f"/purchase/orders/{doc['id']}")
    assert doc['status'] == 'done'
    assert Decimal(doc['lines'][0]['received_qty']) == 110 and Decimal(doc['lines'][0]['returned_qty']) == 10
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 100
    assert Decimal(owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]['value']) == 3000
    from app.kernel.db import new_session
    from app.kernel.models import Event
    with new_session() as db:
        events = db.execute(select(Event).where(Event.type == 'settlement.source.confirmed', Event.module == 'PURCHASE')).scalars()
        matching = [e for e in events if e.payload['lines'][0]['product_id'] == p['id']]
        assert len(matching) == 3
        assert sum(Decimal(e.payload['lines'][0]['gross_amount']) for e in matching) == 3000


def test_purchase_service_receipt_creates_no_stock(owner, uoms, locations, supplier):
    p = product(owner, uoms, kind='service')
    doc = order(owner, p, supplier, qty=1)
    row = receipt(owner, doc, locations['MAIN'], 1)
    assert row['lines'][0]['move_id'] is None
    assert owner.get('/stock/moves', params={'product_id': p['id']})['total'] == 0


def test_purchase_masks_prices_for_receiver(owner, make_user, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier, qty=5)
    warehouse = make_user('warehouse')
    seen = warehouse.get(f"/purchase/orders/{doc['id']}")
    assert seen['gross_amount'] is None and seen['lines'][0]['unit_price'] is None
    received = receipt(warehouse, doc, locations['MAIN'], 5)
    assert received['lines'][0]['gross_amount'] is None
    warehouse.post('/purchase/orders', expect=403, json={'partner_id': supplier['id'], 'currency_code': 'THB',
                   'lines': [{'product_id': p['id'], 'qty': '1', 'unit_price': '1'}]})


def test_purchase_overreceipt_version_and_replay(owner, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier, qty=5)
    owner.post(f"/purchase/orders/{doc['id']}/receipts", expect=409, json={'version': doc['version'], 'location_id': locations['MAIN'],
              'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': '6'}]})
    payload = {'version': doc['version'], 'location_id': locations['MAIN'], 'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': '5'}]}
    k = key()
    first = owner.post(f"/purchase/orders/{doc['id']}/receipts", json=payload, key=k)
    assert owner.post(f"/purchase/orders/{doc['id']}/receipts", json=payload, key=k) == first
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 5


def test_purchase_close_balance_preserves_receipt(owner, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier)
    receipt(owner, doc, locations['MAIN'], 60)
    doc = owner.get(f"/purchase/orders/{doc['id']}")
    closed = owner.post(f"/purchase/orders/{doc['id']}/close-balance", json={'version': doc['version'], 'reason': 'Supplier cannot supply balance'}, key=key())
    assert closed['status'] == 'closed'
    assert Decimal(closed['lines'][0]['closed_qty']) == 40 and Decimal(closed['lines'][0]['open_qty']) == 0
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 60


def test_purchase_partial_service_receipts_keep_rounding(owner, uoms, locations, supplier):
    p = product(owner, uoms, kind='service')
    doc = order(owner, p, supplier, qty=3, price='0.333333')
    rows = []
    for _ in range(3):
        rows.append(receipt(owner, doc, locations['MAIN'], 1))
        doc = owner.get(f"/purchase/orders/{doc['id']}")
    assert sum(Decimal(r['lines'][0]['gross_amount']) for r in rows) == Decimal(doc['gross_amount'])


def test_purchase_exchange_rate_values_stock_in_base_currency(owner, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = owner.post('/purchase/orders', json={'partner_id': supplier['id'], 'currency_code': 'THB', 'exchange_rate': '2',
                    'lines': [{'product_id': p['id'], 'qty': '10', 'unit_price': '30'}]})
    doc = owner.post(f"/purchase/orders/{doc['id']}/submit", json={'version': doc['version']})
    received = receipt(owner, doc, locations['MAIN'], 10)
    assert Decimal(received['lines'][0]['gross_amount']) == 300
    assert Decimal(owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]['value']) == 600


def test_purchase_revision_uses_old_receipt_price_on_return(owner, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier)
    first = receipt(owner, doc, locations['MAIN'], 60)
    doc = owner.get(f"/purchase/orders/{doc['id']}")
    revised = owner.post(f"/purchase/orders/{doc['id']}/revise", json={'version': doc['version'], 'reason': 'Price change for future deliveries',
                    'lines': [{'id': doc['lines'][0]['id'], 'qty': '100', 'unit_price': '40'}]})
    assert revised['lines'][0]['id'] == doc['lines'][0]['id'] and revised['revision'] == 2
    returned = owner.post(f"/purchase/receipts/{first['id']}/returns", json={'reason': 'Return original lot',
               'lines': [{'receipt_line_id': first['lines'][0]['id'], 'qty': '10'}]})
    assert Decimal(returned['lines'][0]['gross_amount']) == 300
    assert Decimal(owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]['value']) == 1500
    history = owner.get(f"/purchase/orders/{doc['id']}/revisions")['items'][0]
    assert Decimal(history['snapshot']['lines'][0]['unit_price']) == 30


def test_rejected_purchase_revision_can_be_corrected_but_not_bypass_approval(owner, admin, uoms, locations, supplier):
    p = product(owner, uoms)
    doc = order(owner, p, supplier)
    receipt(owner, doc, locations['MAIN'], 10)
    doc = owner.get(f"/purchase/orders/{doc['id']}")
    admin.put('/core/approval-policies/purchase.order', json={'levels': [{'role_code': 'owner', 'min_amount': '0'}],
              'allow_self_approve': True, 'active': True, 'reason': 'Review revisions'})
    revised = owner.post(f"/purchase/orders/{doc['id']}/revise", json={'version': doc['version'], 'reason': 'Proposed increase',
                  'lines': [{'id': doc['lines'][0]['id'], 'qty': '100', 'unit_price': '40'}]})
    assert revised['status'] == 'pending'
    request = [r for r in owner.get('/core/approvals')['items'] if r['doc_type'] == 'purchase.order' and r['doc_id'] == doc['id']][0]
    owner.post(f"/core/approvals/{request['id']}/decide", json={'decision': 'rejected', 'reason': 'Price too high', 'version': request['version']})
    rejected = owner.get(f"/purchase/orders/{doc['id']}")
    corrected = owner.post(f"/purchase/orders/{doc['id']}/revise", json={'version': rejected['version'], 'reason': 'Correct proposal',
                    'lines': [{'id': rejected['lines'][0]['id'], 'qty': '100', 'unit_price': '39'}]})
    assert corrected['status'] == 'pending'
    owner.post(f"/purchase/orders/{doc['id']}/receipts", expect=409, json={'version': corrected['version'], 'location_id': locations['MAIN'],
               'lines': [{'order_line_id': corrected['lines'][0]['id'], 'qty': '1'}]})
    admin.put('/core/approval-policies/purchase.order', json={'levels': [], 'active': True, 'reason': 'Restore test policy'})
