from decimal import Decimal
import uuid

import pytest

from tests.test_master import owner, product, uoms
from tests.test_stock import locations, transfer, balance


def key():
    return uuid.uuid4().hex


@pytest.fixture(scope='session')
def customer(owner):
    return owner.post('/master/partners', json={'name': 'บริษัท ลูกค้าทดสอบ จำกัด', 'is_customer': True, 'currency_code': 'THB'})


def order(api, p, customer, qty=100, kind='order', **kw):
    body = {'kind': kind, 'partner_id': customer['id'], 'currency_code': 'THB', 'lines': [
        {'product_id': p['id'], 'qty': str(qty), 'unit_price': '30'}], **kw}
    return api.post('/trade/sales', json=body, key=key())


def confirm(api, doc):
    return api.post(f"/trade/sales/{doc['id']}/submit", json={'version': doc['version']}, key=key())


def delivery(api, doc, loc, qty):
    record = api.post(f"/trade/sales/{doc['id']}/deliveries", json={'version': doc['version'], 'location_id': loc,
        'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': str(qty)}]}, key=key())
    return record


def test_sales_delivery_return_close_and_cancel_remaining(owner, uoms, locations, customer):
    p = product(owner, uoms, kind='finished')
    transfer(owner, locations, p, 100, 10)
    doc = confirm(owner, order(owner, p, customer))
    assert doc['status'] == 'confirmed' and Decimal(doc['lines'][0]['reserved_qty']) == 100
    delivered = delivery(owner, doc, locations['MAIN'], 40)
    returned = owner.post(f"/trade/deliveries/{delivered['id']}/returns", json={
        'reason': 'Customer returned ten; no replacement', 'disposition': 'close',
        'lines': [{'delivery_line_id': delivered['lines'][0]['id'], 'qty': '10'}]}, key=key())
    assert returned['status'] == 'done'
    doc = owner.get(f"/trade/sales/{doc['id']}")
    assert Decimal(doc['lines'][0]['remaining_qty']) == 60
    doc = owner.post(f"/trade/sales/{doc['id']}/cancel-remaining", json={'version': doc['version'], 'reason': 'Customer cancelled balance'}, key=key())
    row = doc['lines'][0]
    assert Decimal(row['delivered_qty']) == 40 and Decimal(row['returned_qty']) == 10
    assert Decimal(row['return_closed_qty']) == 10 and Decimal(row['cancelled_qty']) == 60
    assert Decimal(row['remaining_qty']) == 0 and Decimal(row['reserved_qty']) == 0
    assert doc['status'] == 'closed'
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 70
    from app.kernel.db import new_session
    from app.kernel.models import Event
    from sqlalchemy import select
    with new_session() as db:
        events = db.execute(select(Event).where(Event.type == 'settlement.source.confirmed', Event.module == 'TRADE')).scalars().all()
        records = [e for e in events if e.payload['source_id'] in [delivered['id'], returned['id']] and e.payload['lines'][0]['product_id'] == p['id']]
        assert sum(Decimal(e.payload['lines'][0]['gross_amount']) for e in records) == 900


def test_sales_return_for_replacement_reopens_demand(owner, uoms, locations, customer):
    p = product(owner, uoms, kind='finished')
    transfer(owner, locations, p, 10, 10)
    doc = confirm(owner, order(owner, p, customer, qty=10))
    shipped = delivery(owner, doc, locations['MAIN'], 10)
    owner.post(f"/trade/deliveries/{shipped['id']}/returns", json={'reason': 'Replacement requested', 'disposition': 'replace',
              'lines': [{'delivery_line_id': shipped['lines'][0]['id'], 'qty': '2'}]}, key=key())
    doc = owner.get(f"/trade/sales/{doc['id']}")
    assert Decimal(doc['lines'][0]['remaining_qty']) == 2
    assert Decimal(doc['lines'][0]['reserved_qty']) == 2
    delivery(owner, doc, locations['MAIN'], 2)
    assert owner.get(f"/trade/sales/{doc['id']}")['status'] == 'done'
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 0


def test_quote_conversion_keeps_snapshots_and_is_idempotent(owner, uoms, locations, customer):
    p = product(owner, uoms, kind='finished')
    quote = confirm(owner, order(owner, p, customer, qty=5, kind='quote'))
    conversion_key = key()
    first = owner.post(f"/trade/sales/{quote['id']}/convert", json={'version': quote['version']}, key=conversion_key)
    second = owner.post(f"/trade/sales/{quote['id']}/convert", json={'version': quote['version']}, key=conversion_key)
    assert first['id'] == second['id'] and first['kind'] == 'order' and first['status'] == 'draft'
    owner.put(f"/master/products/{p['id']}", json={'code': p['code'], 'name': 'Renamed item', 'kind': 'finished', 'uom_id': uoms['pcs'], 'version': p['version']})
    assert owner.get(f"/trade/sales/{first['id']}")['lines'][0]['product_name'] == 'Test item'


def test_sales_scope_and_price_masking(owner, make_user, uoms, locations, customer):
    p = product(owner, uoms)
    salesperson = make_user('sales')
    doc = order(salesperson, p, customer, qty=1)
    other = make_user('sales')
    other.get(f"/trade/sales/{doc['id']}", expect=404)
    assert not any(r['id'] == doc['id'] for r in other.get('/trade/sales')['items'])
    warehouse = make_user('warehouse')
    seen = warehouse.get(f"/trade/sales/{doc['id']}")
    assert seen['gross_amount'] is None and seen['lines'][0]['unit_price'] is None
    assert 'unit_price' in seen['lines'][0]['masked']
    warehouse.post('/trade/sales', expect=403, json={'kind': 'order', 'partner_id': customer['id'], 'currency_code': 'THB',
                 'lines': [{'product_id': p['id'], 'qty': '1', 'unit_price': '1'}]})


def test_sales_overship_and_duplicate_delivery_are_blocked(owner, uoms, locations, customer):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 2)
    doc = confirm(owner, order(owner, p, customer, qty=5))
    owner.post(f"/trade/sales/{doc['id']}/deliveries", expect=409, json={'version': doc['version'], 'location_id': locations['MAIN'],
               'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': '6'}]}, key=key())
    payload = {'version': doc['version'], 'location_id': locations['MAIN'], 'lines': [{'order_line_id': doc['lines'][0]['id'], 'qty': '5'}]}
    k = key()
    first = owner.post(f"/trade/sales/{doc['id']}/deliveries", json=payload, key=k)
    assert owner.post(f"/trade/sales/{doc['id']}/deliveries", json=payload, key=k) == first
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 5
    owner.post(f"/trade/deliveries/{first['id']}/returns", expect=409,
               json={'reason': 'Too many', 'disposition': 'close', 'lines': [{'delivery_line_id': first['lines'][0]['id'], 'qty': '6'}]})


def test_sales_service_delivery_has_no_inventory(owner, uoms, locations, customer):
    p = product(owner, uoms, kind='service')
    doc = confirm(owner, order(owner, p, customer, qty=1))
    shipped = delivery(owner, doc, locations['MAIN'], 1)
    assert shipped['lines'][0]['move_ids'] == []
    assert owner.get('/stock/moves', params={'product_id': p['id']})['total'] == 0


def test_contract_public_snapshot_validates_supplier(owner, customer):
    supplier = owner.post('/master/partners', json={'name': 'Supplier for contract', 'is_supplier': True, 'currency_code': 'THB'})
    doc = owner.post('/trade/contracts', json={'kind': 'purchase', 'partner_id': supplier['id'], 'currency_code': 'THB',
                    'title': 'Annual procurement agreement', 'terms': 'Net 30', 'payment_terms_days': 30})
    doc = owner.post(f"/trade/contracts/{doc['id']}/submit", json={'version': doc['version']}, key=key())
    assert doc['status'] == 'confirmed'
    from app.kernel.db import new_session
    from app.kernel.errors import DomainError
    from app.modules.trade.contracts import contract_snapshot
    with new_session() as db:
        snap = contract_snapshot(db, doc['id'], partner_id=supplier['id'], kind='purchase')
        assert snap['terms'] == 'Net 30'
        with pytest.raises(DomainError):
            contract_snapshot(db, doc['id'], partner_id=customer['id'], kind='purchase')


def test_delivery_releases_reservation_when_picking_another_bin(owner, uoms, locations, customer):
    p = product(owner, uoms)
    transfer(owner, locations, p, 5, 10)
    extra = owner.post('/stock/locations', json={'code': 'SHIP-' + key()[:8], 'name': 'Shipping bin', 'kind': 'internal', 'warehouse_id': 1})
    transfer(owner, locations, p, 5, 10, target=extra['id'])
    doc = confirm(owner, order(owner, p, customer, qty=5))
    delivery(owner, doc, extra['id'], 5)
    line = owner.get(f"/trade/sales/{doc['id']}")['lines'][0]
    assert Decimal(line['reserved_qty']) == 0
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['available']) == 5


def test_partial_deliveries_preserve_currency_rounding(owner, uoms, locations, customer):
    p = product(owner, uoms, kind='service')
    doc = owner.post('/trade/sales', json={'kind': 'order', 'partner_id': customer['id'], 'currency_code': 'THB',
                    'lines': [{'product_id': p['id'], 'qty': '3', 'unit_price': '0.333333'}]})
    doc = confirm(owner, doc)
    posted = []
    for _ in range(3):
        posted.append(delivery(owner, doc, locations['MAIN'], 1))
        doc = owner.get(f"/trade/sales/{doc['id']}")
    assert sum(Decimal(r['lines'][0]['gross_amount']) for r in posted) == Decimal(doc['gross_amount'])


def test_contract_terms_are_hidden_from_warehouse(owner, make_user, customer):
    contract = owner.post('/trade/contracts', json={'kind': 'sales', 'partner_id': customer['id'], 'currency_code': 'THB',
                          'title': 'Sales agreement', 'terms': 'Confidential unit price THB 30', 'payment_terms_days': 30})
    warehouse = make_user('warehouse')
    seen = warehouse.get(f"/trade/contracts/{contract['id']}")
    assert seen['terms'] is None and 'terms' in seen['masked']
