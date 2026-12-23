from decimal import Decimal

from tests.test_master import owner, product, uoms
from tests.test_stock import locations, transfer
from tests.test_purchase import supplier
from tests.test_trade import customer, order, confirm
from tests.test_settle import received_source, settle_source, payment, allocate, business_date


def metrics(api, theme=None):
    data = api.get('/analytics/overview', params={'theme': theme} if theme else {})
    return {r['key']: r for r in data['metrics']}, data


def test_dashboard_values_have_source_cutoff_completeness_and_drilldown(owner, uoms, locations):
    before, _ = metrics(owner)
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 5)
    after, data = metrics(owner)
    assert Decimal(after['stock.inventory_value']['value']) - Decimal(before['stock.inventory_value']['value']) == 50
    assert after['stock.inventory_value']['unit'] == 'CNY'
    assert data['consistency'] == 'repeatable_read'
    assert all(r['source'] and r['cutoff'] == data['cutoff'] and r['completeness'] and r['drilldown'] for r in after.values())
    assert 'profit' not in after, 'No profit is fabricated without cost/income attribution'


def test_cash_metrics_separate_currencies_and_payments_do_not_add_cost(owner, uoms, locations, supplier):
    before, _ = metrics(owner, 'cash')
    source, _, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source)['debt']
    after, _ = metrics(owner, 'cash')
    assert Decimal(after['settle.AP.THB.debit_balance']['value']) - Decimal(before.get('settle.AP.THB.debit_balance', {'value': 0})['value']) == 1000
    funds = payment(owner, supplier['id'], 300)
    allocate(owner, debt, funds, 300)
    paid, _ = metrics(owner, 'cash')
    assert Decimal(paid['settle.AP.THB.debit_balance']['value']) == Decimal(after['settle.AP.THB.debit_balance']['value']) - 300
    assert not any('all_currency' in k for k in paid)


def test_warehouse_dashboard_never_exposes_prices_cost_or_cash(make_user):
    warehouse = make_user('warehouse')
    rows, _ = metrics(warehouse)
    assert 'stock.stocked_products' in rows
    assert 'stock.inventory_value' not in rows
    assert not any(k.startswith('settle.') or 'open_amount' in k for k in rows)
    warehouse.get('/analytics/export', expect=403)


def test_sales_dashboard_respects_own_scope(owner, make_user, uoms, customer):
    sales = make_user('sales')
    before, _ = metrics(sales, 'sales')
    p = product(owner, uoms, kind='service')
    confirm(owner, order(owner, p, customer, qty=1))
    others, _ = metrics(sales, 'sales')
    assert others['trade.open_orders']['value'] == before['trade.open_orders']['value']
    confirm(sales, order(sales, p, customer, qty=1))
    own, _ = metrics(sales, 'sales')
    assert own['trade.open_orders']['value'] == before['trade.open_orders']['value'] + 1
    assert own['trade.open_amount.THB']['scope'] == 'own'


def test_dashboard_export_uses_the_same_authorized_providers(owner, admin):
    exported = owner.get('/analytics/export')
    assert 'text/csv' in exported.headers['content-type']
    assert 'stock.inventory_value' in exported.content.decode('utf-8-sig')
    assert admin.get('/analytics/overview')['metrics']
