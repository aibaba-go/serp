import uuid
from decimal import Decimal

import pytest

from tests.test_master import owner, product, uoms
from tests.test_stock import locations, transfer
from tests.test_bom import create, publish
from tests.test_purchase import supplier
from tests.test_trade import customer


def demand(api, item, location, **values):
    return api.post('/plan/demands', json={'source_key': uuid.uuid4().hex, 'kind': 'firm', 'product_id': item['id'],
        'location_id': location, 'due_date': '2027-01-15', 'qty': '100', 'customer_key': 'C1', 'forecast_group': 'G1', **values})


def run(api, location, **values):
    return api.post('/plan/runs', json={'location_id': location, 'start_date': '2027-01-01', 'end_date': '2027-01-31',
        'include_sales': False, 'include_purchase': False, **values}, key=uuid.uuid4().hex)


def suggestions(doc, item):
    return [row for row in doc['suggestions'] if row['product_id'] == item['id']]


def test_plan_forecast_consumption_keeps_delivered_basis(owner, uoms, locations):
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'], kind='forecast', qty='1000')
    demand(owner, item, locations['MAIN'], qty='400', delivered_qty='100')
    result = run(owner, locations['MAIN'])
    assert sum(Decimal(row['qty']) for row in suggestions(result, item)) == 900
    assert sum(Decimal(row['consumed_qty']) for row in result['result']['consumption']) == 400


def test_plan_semifinished_stock_is_netted_before_child_expansion(owner, uoms, locations):
    top, semi, raw = [product(owner, uoms, kind=kind) for kind in ('finished', 'semi', 'raw')]
    child = publish(owner, create(owner, semi, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '2'}]))
    parent = publish(owner, create(owner, top, semi, base_qty='1', lines=[{'key': 'semi', 'product_id': semi['id'], 'qty': '1', 'child_revision_id': child['id']}]))
    owner.post('/plan/policies', json={'product_id': top['id'], 'location_id': locations['MAIN'], 'supply_kind': 'manufacture', 'bom_revision_id': parent['id']})
    transfer(owner, locations, semi, 40, 1)
    source = demand(owner, top, locations['MAIN'])
    result = run(owner, locations['MAIN'])
    assert Decimal(suggestions(result, semi)[0]['qty']) == 60
    assert Decimal(suggestions(result, raw)[0]['qty']) == 120
    assert suggestions(result, top)[0]['bom_revision_id'] == parent['id']
    assert suggestions(result, raw)[0]['sources'][0]['parent_sources'][0]['parent_sources'][0]['source_key'] == source['source_key']


def test_plan_minmax_multiple_has_explained_excess(owner, uoms, locations):
    item = product(owner, uoms)
    transfer(owner, locations, item, 30, 1)
    owner.post('/plan/policies', json={'product_id': item['id'], 'location_id': locations['MAIN'], 'min_qty': '50', 'max_qty': '100', 'multiple_qty': '20'})
    result = run(owner, locations['MAIN'])
    row = suggestions(result, item)[0]
    assert Decimal(row['net_qty']) == 70 and Decimal(row['qty']) == 80
    assert Decimal(row['excess_qty']) == 10


def test_plan_source_versions_and_deduplication(owner, uoms, locations):
    item = product(owner, uoms)
    first = demand(owner, item, locations['MAIN'], source_key='stable-' + uuid.uuid4().hex, business_key='one-' + uuid.uuid4().hex)
    body = {key: first[key] for key in ('source_key', 'kind', 'product_id', 'location_id', 'due_date', 'qty', 'customer_key', 'forecast_group', 'business_key', 'source_version')}
    assert owner.post('/plan/demands', json=body)['id'] == first['id']
    owner.post('/plan/demands', json={**body, 'qty': '110'}, expect=409)
    demand(owner, item, locations['MAIN'], kind='schedule', business_key=first['business_key'])
    assert sum(Decimal(row['qty']) for row in suggestions(run(owner, locations['MAIN']), item)) == 100
    changed = owner.post('/plan/demands', json={**body, 'qty': '120', 'source_version': 2})
    assert changed['source_version'] == 2
    owner.post('/plan/demands', json=body, expect=409)


def test_plan_stale_input_and_superseded_runs_block_conversion(owner, uoms, locations):
    item = product(owner, uoms)
    source = demand(owner, item, locations['MAIN'])
    first = run(owner, locations['MAIN'])
    transfer(owner, locations, item, 1, 1)
    row = suggestions(first, item)[0]
    stale = owner.post(f"/plan/suggestions/{row['id']}/convert", json={'version': row['version'], 'partner_id': 1, 'currency_code': 'THB', 'unit_price': '1'}, expect=409)
    assert stale['error']['code'] == 'plan_stale'
    second = run(owner, locations['MAIN'])
    assert owner.get(f"/plan/runs/{first['id']}")['status'] == 'superseded'
    assert Decimal(suggestions(second, item)[0]['qty']) == 99
    owner.post(f"/plan/suggestions/{row['id']}/convert", json={'version': row['version'], 'partner_id': 1, 'currency_code': 'THB', 'unit_price': '1'}, expect=409)


def test_plan_read_and_write_roles_remain_separate(owner, make_user, admin, uoms, locations):
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'])
    doc = run(owner, locations['MAIN'])
    reader = make_user('engineering')
    assert reader.get(f"/plan/runs/{doc['id']}")['status'] == 'success'
    reader.post('/plan/runs', json={'location_id': locations['MAIN'], 'start_date': '2027-01-01', 'end_date': '2027-01-31'}, expect=403)
    assert admin.get(f"/plan/runs/{doc['id']}")['status'] == 'success'


@pytest.mark.parametrize('values', [{'qty': '0'}, {'qty': '1', 'delivered_qty': '2'}, {'source_version': 0}, {'kind': 'unknown'}])
def test_plan_rejects_invalid_sources(owner, uoms, locations, values):
    item = product(owner, uoms)
    owner.post('/plan/demands', json={'source_key': uuid.uuid4().hex, 'kind': 'firm', 'product_id': item['id'],
        'location_id': locations['MAIN'], 'due_date': '2027-01-15', 'qty': '100', **values}, expect=422)


def test_plan_purchase_conversion_replay_pending_and_cancelled_relationship(owner, uoms, locations, supplier):
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'])
    doc = run(owner, locations['MAIN'])
    row = suggestions(doc, item)[0]
    body = {'version': row['version'], 'partner_id': supplier['id'], 'currency_code': 'THB', 'exchange_rate': '1', 'unit_price': '1.123456'}
    key = uuid.uuid4().hex
    converted = owner.post(f"/plan/suggestions/{row['id']}/convert", json=body, key=key)
    assert owner.post(f"/plan/suggestions/{row['id']}/convert", json=body, key=key) == converted
    order = owner.get(f"/purchase/orders/{converted['purchase_order_id']}")
    assert order['status'] == 'draft' and Decimal(order['lines'][0]['qty']) == 100
    owner.post(f"/plan/suggestions/{row['id']}/release", json={'version': converted['version'], 'reason': 'Not cancelled'}, expect=409)
    rerun = run(owner, locations['MAIN'])
    assert not suggestions(rerun, item)
    bucket = [bucket for bucket in rerun['result']['buckets'] if bucket['product_id'] == item['id']][0]
    assert Decimal(bucket['pending_qty']) == 100 and Decimal(bucket['supply_qty']) == 0
    owner.post(f"/purchase/orders/{order['id']}/cancel", json={'version': order['version'], 'reason': 'Supplier changed'})
    released = owner.post(f"/plan/suggestions/{row['id']}/release", json={'version': converted['version'], 'reason': 'Cancelled draft'})
    assert released['status'] == 'released'
    assert Decimal(suggestions(run(owner, locations['MAIN']), item)[0]['qty']) == 100


def test_plan_future_confirmed_supply_cannot_fill_an_earlier_shortage(owner, uoms, locations, supplier):
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'], qty='20', due_date='2027-01-05')
    order = owner.post('/purchase/orders', json={'partner_id': supplier['id'], 'currency_code': 'THB',
        'exchange_rate': '1', 'requested_date': '2027-01-20', 'lines': [{'product_id': item['id'], 'qty': '20', 'unit_price': '1'}]})
    owner.post(f"/purchase/orders/{order['id']}/submit", json={'version': order['version']})
    doc = run(owner, locations['MAIN'], include_purchase=True)
    row = suggestions(doc, item)[0]
    assert Decimal(row['qty']) == 20 and row['due_date'] == '2027-01-05'
    bucket = [b for b in doc['result']['buckets'] if b['product_id'] == item['id'] and b['date'] == '2027-01-20'][0]
    assert Decimal(bucket['supply_qty']) == 20


def test_plan_selected_sales_reservations_are_paired_not_double_deducted(owner, uoms, locations, customer):
    from tests.test_trade import order, confirm
    item = product(owner, uoms)
    transfer(owner, locations, item, 100, 1)
    confirm(owner, order(owner, item, customer, qty=80, location_id=locations['MAIN'], delivery_date='2027-01-15'))
    doc = run(owner, locations['MAIN'], include_sales=True)
    assert not suggestions(doc, item)
    bucket = [b for b in doc['result']['buckets'] if b['product_id'] == item['id']][0]
    assert Decimal(bucket['paired_qty']) == 80 and Decimal(bucket['closing_qty']) == 20
    demand(owner, item, locations['MAIN'], qty='30')
    assert Decimal(suggestions(run(owner, locations['MAIN']), item)[0]['qty']) == 10


def test_plan_run_snapshot_cannot_be_rewritten(owner, uoms, locations):
    from app.kernel.db import new_session
    from app.modules.plan.models import Run
    from sqlalchemy.exc import DBAPIError
    item = product(owner, uoms)
    demand(owner, item, locations['MAIN'])
    doc = run(owner, locations['MAIN'])
    with new_session() as db:
        with pytest.raises(DBAPIError):
            db.execute(Run.__table__.update().where(Run.id == doc['id']).values(snapshot={}))
    assert owner.get(f"/plan/runs/{doc['id']}")['snapshot'] == doc['snapshot']
