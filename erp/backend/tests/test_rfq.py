import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import text

from .test_master import code, owner, product, uoms


def supplier(api):
    return api.post('/master/partners', json={'code': code('SUP'), 'name': 'RFQ supplier', 'is_supplier': True})


def package(api, units, **values):
    item = product(api, units)
    body = {'code': code('RFQ'), 'title': 'Materials procurement', 'lines': [{'key': 'a', 'product_id': item['id'], 'qty': '10'}, {'key': 'b', 'product_id': item['id'], 'qty': '5'}], **values}
    draft = api.post('/rfq/packages', json=body)
    return api.post(f"/rfq/packages/{draft['id']}/publish", json={'version': draft['version']}), item


def quote(api, doc, partner, **values):
    body = {'package_version': doc['version'], 'partner_id': partner['id'], 'currency_code': 'THB', 'exchange_rate': '1', 'valid_until': '2027-12-31',
        'payment_terms_days': 30, 'delivery_days': 7, 'warranty': '12 months', 'lines': [{'source_key': 'vendor-a', 'targets': [{'key': 'a', 'qty': '10'}], 'uom_id': doc['lines'][0]['product']['uom_id'], 'unit_price': '2', 'tax_id': None, 'tax_recoverable': False}], **values}
    return api.post(f"/rfq/packages/{doc['id']}/quotes", json=body)


def award(api, doc, bid, qty='10', **values):
    return api.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': bid['id'], 'reason': 'Selected supplier', 'lines': [{'key': 'a', 'qty': qty}], **values})


def test_rfq_keeps_missing_quotes_distinct_from_zero_and_retains_rounds(owner, uoms):
    doc, _ = package(owner, uoms)
    partners = [supplier(owner) for _ in range(3)]
    bids = [quote(owner, doc, row) for row in partners]
    newer = quote(owner, doc, partners[0], lines=[{'source_key': 'v2', 'targets': [{'key': 'a', 'qty': '10'}], 'uom_id': uoms['pcs'], 'unit_price': '0', 'tax_id': None, 'tax_recoverable': False}])
    assert newer['round'] == 2 and bids[0]['round'] == 1
    compared = owner.get(f"/rfq/packages/{doc['id']}/comparison")
    assert len(compared['quotes']) == 4
    latest = next(row for row in compared['quotes'] if row['id'] == newer['id'])
    assert latest['lines'][0]['complete'] and Decimal(latest['lines'][0]['amount']) == 0
    missing = next(row for row in latest['lines'] if row['key'] == 'b')
    assert not missing['complete'] and missing['amount'] is None
    old = next(row for row in compared['quotes'] if row['id'] == bids[0]['id'])
    assert not old['latest'] and Decimal(old['lines'][0]['amount']) == 20


def test_rfq_normalizes_units_currency_tax_and_unique_fees(owner, uoms):
    doc, _ = package(owner, uoms)
    units = owner.get('/master/uoms')['uoms']
    base = next(row for row in units if row['id'] == uoms['pcs'])
    box = owner.post('/master/uoms', json={'code': code('BOX'), 'name': {'zh': '盒', 'en': 'Box', 'th': 'กล่อง'}, 'category_id': base['category_id'], 'factor': '10', 'decimals': 0})
    taxes = owner.get('/master/taxes')
    vat = next(row for row in taxes if row['code'] == 'VAT7')
    bid = quote(owner, doc, supplier(owner), currency_code='USD', exchange_rate='35', lines=[{'source_key': 'box', 'targets': [{'key': 'a', 'qty': '10'}], 'uom_id': box['id'], 'unit_price': '20', 'tax_id': vat['id'], 'tax_recoverable': False}], fees=[{'key': 'freight', 'name': 'Freight', 'amount': '3', 'product_id': None}])
    assert Decimal(bid['comparison']['lines'][0]['amount']) == Decimal('749')
    assert Decimal(bid['comparison']['fees_amount']) == Decimal('105')
    assert bid['comparison']['total_amount'] is None, 'An unquoted scope must not produce a complete total'
    seen = owner.get(f"/rfq/packages/{doc['id']}/comparison")['quotes'][0]
    assert seen['lines'][0]['basis']['uom_factor'] == '0.1'
    assert Decimal(seen['lines'][0]['basis']['exchange_rate']) == 35
    owner.post(f"/rfq/packages/{doc['id']}/quotes", json={'package_version': doc['version'], 'partner_id': supplier(owner)['id'], 'currency_code': 'THB', 'valid_until': '2027-12-31', 'lines': [], 'fees': [{'key': 'same', 'name': 'Fee', 'amount': '1'}, {'key': 'same', 'name': 'Fee', 'amount': '1'}]}, expect=422)


def test_rfq_unknown_tax_currency_and_deviations_block_unqualified_awards(owner, uoms):
    doc, _ = package(owner, uoms)
    partner = supplier(owner)
    bid = quote(owner, doc, partner, currency_code='USD', exchange_rate=None)
    assert bid['comparison']['lines'][0]['amount'] is None
    owner.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': bid['id'], 'reason': 'Unknown currency', 'lines': [{'key': 'a', 'qty': '10'}]}, expect=409)
    unknown = quote(owner, doc, partner, lines=[{'source_key': 'x', 'targets': [{'key': 'a', 'qty': '10'}], 'uom_id': uoms['pcs'], 'unit_price': '2', 'tax_recoverable': None}])
    assert not unknown['comparison']['lines'][0]['complete']
    deviation = quote(owner, doc, partner, deviations='Alternative material requires technical clarification')
    owner.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': deviation['id'], 'reason': 'Selection', 'lines': [{'key': 'a', 'qty': '10'}]}, expect=409)


def test_rfq_rejects_inconsistent_base_currency_exchange_rate(owner, uoms):
    doc, _ = package(owner, uoms)
    body = {'package_version': doc['version'], 'partner_id': supplier(owner)['id'], 'currency_code': doc['base_currency'],
        'exchange_rate': '2', 'valid_until': '2027-12-31', 'lines': []}
    owner.post(f"/rfq/packages/{doc['id']}/quotes", json=body, expect=422)
    owner.post(f"/rfq/packages/{doc['id']}/estimates", json={'package_version': doc['version'], 'currency_code': doc['base_currency'],
        'exchange_rate': '2', 'reason': 'Cannot silently replace submitted rate', 'lines': [{'key': 'b', 'unit_amount': '3'}]}, expect=422)


def test_rfq_conversion_does_not_reinterpret_a_frozen_currency_basis(owner, uoms, monkeypatch):
    from app.modules.rfq import service
    doc, _ = package(owner, uoms)
    selected = award(owner, doc, quote(owner, doc, supplier(owner)))
    selected = owner.post(f"/rfq/awards/{selected['id']}/submit", json={'version': selected['version']})
    monkeypatch.setattr(service, 'get_setting', lambda ctx, key: 'USD')
    owner.post(f"/rfq/awards/{selected['id']}/convert", json={'version': selected['version'], 'reason': 'Preserve frozen conversion basis'}, expect=409)
    assert owner.get(f"/rfq/awards/{selected['id']}")['status'] == 'approved'


def test_rfq_published_scope_and_original_quotes_are_immutable(owner, uoms):
    from app.kernel.db import engine
    doc, _ = package(owner, uoms)
    bid = quote(owner, doc, supplier(owner))
    owner.put(f"/rfq/packages/{doc['id']}", json={'version': doc['version'], 'title': 'Changed scope', 'lines': [{'key': line['key'], 'product_id': line['product_id'], 'qty': line['qty']} for line in doc['lines']]}, expect=409)
    derived = owner.post(f"/rfq/packages/{doc['id']}/derive", json={'version': doc['version'], 'reason': 'New quantity baseline'})
    assert derived['revision'] == 2 and derived['source_id'] == doc['id'] and derived['status'] == 'draft'
    assert owner.get(f"/rfq/packages/{derived['id']}/comparison")['quotes'] == []
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text("UPDATE rfq_quote SET raw='{}' WHERE id=:id"), {'id': bid['id']})
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text("UPDATE rfq_package SET lines='[]' WHERE id=:id"), {'id': doc['id']})


def test_rfq_split_awards_reserve_scope_and_require_non_lowest_reason(owner, uoms):
    doc, _ = package(owner, uoms)
    cheap = quote(owner, doc, supplier(owner))
    dear = quote(owner, doc, supplier(owner), lines=[{'source_key': 'high', 'targets': [{'key': 'a', 'qty': '10'}], 'uom_id': uoms['pcs'], 'unit_price': '3', 'tax_recoverable': False}])
    owner.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': dear['id'], 'reason': '', 'lines': [{'key': 'a', 'qty': '6'}]}, expect=422)
    selected = award(owner, doc, dear, '6', reason='Earlier delivery justifies higher price')
    approved = owner.post(f"/rfq/awards/{selected['id']}/submit", json={'version': selected['version']})
    assert approved['status'] == 'approved'
    remaining = award(owner, doc, cheap, '4')
    owner.post(f"/rfq/awards/{remaining['id']}/submit", json={'version': remaining['version']})
    extra = award(owner, doc, cheap, '1')
    owner.post(f"/rfq/awards/{extra['id']}/submit", json={'version': extra['version']}, expect=409)


def test_rfq_award_replay_conversion_is_draft_only_and_scope_guarded(owner, uoms, make_user):
    doc, _ = package(owner, uoms)
    bid = quote(owner, doc, supplier(owner))
    selected = award(owner, doc, bid, '4')
    selected = owner.post(f"/rfq/awards/{selected['id']}/submit", json={'version': selected['version']})
    key = uuid.uuid4().hex
    body = {'version': selected['version'], 'reason': 'Create controlled supplier draft'}
    result = owner.post(f"/rfq/awards/{selected['id']}/convert", json=body, key=key)
    again = owner.post(f"/rfq/awards/{selected['id']}/convert", json=body, key=key)
    assert result['order_id'] == again['order_id'] and result['contract_id'] == again['contract_id']
    order = owner.get(f"/purchase/orders/{result['order_id']}")
    contract = owner.get(f"/trade/contracts/{result['contract_id']}")
    assert order['status'] == contract['status'] == 'draft'
    assert Decimal(order['lines'][0]['qty']) == 4 and Decimal(order['lines'][0]['unit_price']) == 2
    owner.post(f"/rfq/awards/{selected['id']}/convert", json={**body, 'reason': 'Changed'}, key=key, expect=409)
    warehouse = make_user('warehouse')
    warehouse.get(f"/rfq/packages/{doc['id']}", expect=403)
    warehouse.post(f"/rfq/awards/{selected['id']}/convert", json=body, key=key, expect=403)


def test_rfq_concurrent_awards_cannot_commit_the_same_scope_twice(owner, uoms):
    doc, _ = package(owner, uoms)
    bid = quote(owner, doc, supplier(owner))
    awards = [award(owner, doc, bid) for _ in range(2)]
    def submit(row):
        return owner.client.post(f"/api/v1/rfq/awards/{row['id']}/submit", json={'version': row['version']}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, awards)) == [200, 409]


def test_rfq_approval_uses_approver_scope_without_requiring_writer_permission(owner, uoms):
    from app.kernel.context import Ctx, Principal
    from app.kernel.db import new_session
    from app.modules.rfq import service
    from app.modules.rfq.models import Award
    doc, _ = package(owner, uoms)
    selected = award(owner, doc, quote(owner, doc, supplier(owner)))
    principal = Principal(user_id=1, login='test-approver', name='Test approver', department_id=None, roles=[], perms={'rfq.read': 'all', 'rfq.approve': 'all', 'field.quote': 'all'})
    with new_session() as db:
        row = db.get(Award, selected['id'])
        row.status = 'pending'
        db.flush()
        service.approve(Ctx(db, principal), row.id)
        assert row.status == 'approved'
        db.rollback()


def test_rfq_expiry_invalid_mappings_and_stale_versions_are_guarded(owner, uoms):
    doc, _ = package(owner, uoms)
    expired = quote(owner, doc, supplier(owner), valid_until='2020-01-01')
    owner.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': expired['id'], 'lines': [{'key': 'a', 'qty': '1'}]}, expect=409)
    for targets in ([{'key': 'not-in-scope', 'qty': '1'}], [{'key': 'a', 'qty': '11'}], [{'key': 'a', 'qty': '1'}, {'key': 'a', 'qty': '1'}]):
        owner.post(f"/rfq/packages/{doc['id']}/quotes", json={'package_version': doc['version'], 'partner_id': supplier(owner)['id'], 'currency_code': 'CNY', 'valid_until': '2027-12-31', 'lines': [{'source_key': 'bad', 'targets': targets, 'uom_id': uoms['pcs'], 'unit_price': '1', 'tax_recoverable': True}]}, expect=422)
    owner.post(f"/rfq/packages/{doc['id']}/derive", json={'version': doc['version'] - 1, 'reason': 'Stale editor'}, expect=409)
    bid = quote(owner, doc, supplier(owner))
    selected = award(owner, doc, bid)
    newer = quote(owner, doc, {'id': bid['partner_id']})
    assert newer['round'] == 2
    owner.post(f"/rfq/awards/{selected['id']}/submit", json={'version': selected['version']}, expect=409)


def test_rfq_fee_conversion_requires_mapping_and_never_loses_allocations(owner, uoms):
    doc, _ = package(owner, uoms)
    fee_item = product(owner, uoms, kind='service')
    bid = quote(owner, doc, supplier(owner), fees=[{'key': 'freight', 'name': 'Freight', 'amount': '5', 'product_id': fee_item['id']}])
    selected = award(owner, doc, bid, '4')
    selected = owner.post(f"/rfq/awards/{selected['id']}/submit", json={'version': selected['version']})
    assert Decimal(selected['basis']['fees_amount']) == 2
    converted = owner.post(f"/rfq/awards/{selected['id']}/convert", json={'version': selected['version'], 'reason': 'Include allocated freight only'})
    lines = owner.get(f"/purchase/orders/{converted['order_id']}")['lines']
    assert Decimal(next(line for line in lines if line['product_id'] == fee_item['id'])['unit_price']) == 2


def test_rfq_estimate_fill_is_approved_comparison_only_not_supplier_commitment(owner, uoms):
    doc, _ = package(owner, uoms)
    bid = quote(owner, doc, supplier(owner))
    estimated = owner.post(f"/rfq/packages/{doc['id']}/estimates", json={'package_version': doc['version'], 'currency_code': 'CNY', 'lines': [{'key': 'b', 'unit_amount': '3'}], 'reason': 'Approved estimate for missing material'})
    before = owner.get(f"/rfq/packages/{doc['id']}/comparison")
    assert before['quotes'][0]['estimated_total_amount'] is None
    owner.post(f"/rfq/estimates/{estimated['id']}/submit", json={'version': estimated['version']})
    seen = owner.get(f"/rfq/packages/{doc['id']}/comparison")
    assert seen['estimates'][0]['status'] == 'approved'
    assert Decimal(seen['quotes'][0]['estimated_total_amount']) == 35
    assert seen['quotes'][0]['total_amount'] is None
    owner.post(f"/rfq/packages/{doc['id']}/awards", json={'package_version': doc['version'], 'quote_id': bid['id'], 'reason': 'Estimate is not supplier price', 'lines': [{'key': 'b', 'qty': '5'}]}, expect=409)


def test_rfq_scope_attachments_freeze_at_publication_and_sensitive_quotes_are_guarded(owner, uoms, make_user):
    item = product(owner, uoms)
    draft = owner.post('/rfq/packages', json={'code': code('RFQ'), 'title': 'Technical scope', 'lines': [{'key': 'a', 'product_id': item['id'], 'qty': '1'}]})
    attached = owner.post('/core/attachments', data={'owner_type': 'rfq.package', 'owner_id': str(draft['id'])}, files={'file': ('scope.txt', b'Technical scope', 'text/plain')})
    assert attached['id']
    doc = owner.post(f"/rfq/packages/{draft['id']}/publish", json={'version': draft['version']})
    owner.post('/core/attachments', data={'owner_type': 'rfq.package', 'owner_id': str(doc['id'])}, files={'file': ('scope.txt', b'Changed scope', 'text/plain')}, expect=409)
    technical = make_user('engineering')
    technical.get(f"/rfq/packages/{doc['id']}/comparison", expect=403)
    assert technical.get(f"/rfq/packages/{doc['id']}")['lines'][0]['product']['standard_cost'] is None


def test_rfq_awards_do_not_leak_hidden_product_costs_to_buyers(owner, uoms, make_user):
    buyer = make_user('purchasing')
    item = product(owner, uoms, standard_cost='45', sales_price='60')
    draft = buyer.post('/rfq/packages', json={'code': code('RFQ'), 'title': 'Buyer scope', 'lines': [{'key': 'a', 'product_id': item['id'], 'qty': '10'}]})
    doc = buyer.post(f"/rfq/packages/{draft['id']}/publish", json={'version': draft['version']})
    selected = award(buyer, doc, quote(buyer, doc, supplier(owner)))
    for seen in (selected, buyer.get(f"/rfq/awards/{selected['id']}"), buyer.get(f"/rfq/packages/{doc['id']}/comparison")['awards'][0]):
        assert seen['lines'][0]['product']['standard_cost'] is None
        assert seen['lines'][0]['product']['sales_price'] is None
    assert Decimal(owner.get(f"/rfq/awards/{selected['id']}")['lines'][0]['product']['standard_cost']) == 45


def test_rfq_split_and_merged_supplier_lines_preserve_scope_allocations(owner, uoms):
    doc, _ = package(owner, uoms)
    bid = quote(owner, doc, supplier(owner), lines=[{'source_key': 'merged', 'targets': [{'key': 'a', 'qty': '6'}, {'key': 'b', 'qty': '5'}], 'uom_id': uoms['pcs'], 'unit_price': '2', 'tax_recoverable': False}, {'source_key': 'split', 'targets': [{'key': 'a', 'qty': '4'}], 'uom_id': uoms['pcs'], 'unit_price': '3', 'tax_recoverable': False}])
    a, b = bid['comparison']['lines']
    assert a['complete'] and b['complete']
    assert Decimal(a['amount']) == 24 and Decimal(b['amount']) == 10
    assert len(a['sources']) == 2 and len(b['sources']) == 1
    assert Decimal(bid['comparison']['total_amount']) == 34
