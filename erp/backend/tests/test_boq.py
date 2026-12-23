import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from .test_master import owner, uoms


def body(units, **values):
    return {'code': 'BOQ-' + uuid.uuid4().hex[:10], 'title': 'Building scope', 'project_ref': 'PROJECT-ACCEPTANCE',
        'direction': 'expense', 'currency_code': 'THB', 'tax_basis': 'exclusive',
        'lines': [{'key': 'floor', 'kind': 'group', 'name': 'Ground floor'},
            {'key': 'work', 'kind': 'item', 'parent_key': 'floor', 'name': 'Concrete', 'spec': 'Approved grade',
                'uom_id': units['pcs'], 'qty': '10', 'budget_unit_price': '2', 'contract_unit_price': None,
                'estimate_unit_price': '1.5'}], **values}


def create(api, units, **values):
    return api.post('/boq', json=body(units, **values))


def publish(api, doc):
    return api.post(f"/boq/revisions/{doc['id']}/submit", json={'version': doc['version']})


def test_boq_direction_scope_and_three_price_bases_remain_separate(owner, uoms):
    expense, income = create(owner, uoms), create(owner, uoms, direction='income')
    assert expense['direction'] == 'expense' and income['direction'] == 'income'
    assert Decimal(expense['summary']['budget_amount']) == 20
    assert expense['summary']['contract_amount'] is None
    assert Decimal(expense['summary']['estimate_amount']) == 15
    assert expense['original_revision_id'] is None and expense['effective_revision_id'] is None
    assert owner.get('/boq', params={'q': expense['code']})['total'] == 1
    assert 'profit' not in expense and 'total_qty' not in expense['summary']


def test_boq_published_baseline_and_stable_line_revision_comparison(owner, uoms):
    original = publish(owner, create(owner, uoms))
    assert original['status'] == 'published'
    assert original['original_revision_id'] == original['id'] == original['effective_revision_id']
    draft = owner.post(f"/boq/revisions/{original['id']}/derive", json={'version': original['version'], 'reason': 'Approved scope extension'})
    assert draft['original_revision_id'] == original['id'] == draft['effective_revision_id']
    rows = [{key: value for key, value in line.items() if key != 'uom'} for line in draft['lines']]
    rows[1]['qty'] = '12'
    draft = owner.put(f"/boq/revisions/{draft['id']}", json={'version': draft['version'], 'title': draft['title'], 'lines': rows, 'note': None})
    diff = owner.get(f"/boq/revisions/{draft['id']}/compare", params={'other_id': original['id']})
    changed = next(row for row in diff['lines'] if row['key'] == 'work')
    assert changed['change'] == 'changed' and changed['before']['qty'] == '10' and changed['after']['qty'] == '12'
    current = publish(owner, draft)
    assert current['original_revision_id'] == original['id'] and current['effective_revision_id'] == current['id']
    history = owner.get(f"/boq/revisions/{original['id']}")
    assert history['lines'][1]['qty'] == '10' and Decimal(history['summary']['budget_amount']) == 20
    owner.put(f"/boq/revisions/{original['id']}", json={'version': original['version'], 'title': 'Overwrite', 'lines': rows}, expect=409)


def test_boq_idempotency_stale_version_and_invalid_scope(owner, uoms):
    payload, key = body(uoms), uuid.uuid4().hex
    first = owner.post('/boq', json=payload, key=key)
    assert owner.post('/boq', json=payload, key=key)['id'] == first['id']
    owner.post('/boq', json={**payload, 'title': 'Different'}, key=key, expect=409)
    rows = [{key: value for key, value in line.items() if key != 'uom'} for line in first['lines']]
    edit = {'version': first['version'], 'title': 'Edited', 'lines': rows}
    owner.put(f"/boq/revisions/{first['id']}", json=edit)
    owner.put(f"/boq/revisions/{first['id']}", json=edit, expect=409)
    invalid = body(uoms)
    invalid['lines'][1]['parent_key'] = 'missing'
    owner.post('/boq', json=invalid, expect=422)
    invalid['lines'][1]['parent_key'] = 'floor'
    invalid['lines'][1]['uom_id'] = 999999999
    owner.post('/boq', json=invalid, expect=404)
    owner.post('/boq', json={**body(uoms), 'status': 'published'}, expect=422)


def test_boq_item_shape_and_currency_are_validated(owner, uoms):
    payload = body(uoms)
    for values in ({'qty': None}, {'uom_id': None}, {'qty': '-1'}, {'budget_unit_price': '-1'}):
        invalid = {**payload, 'lines': [payload['lines'][0], {**payload['lines'][1], **values}]}
        owner.post('/boq', json=invalid, expect=422)
    owner.post('/boq', json={**payload, 'currency_code': 'ZZZ'}, expect=422)
    owner.post('/boq', json={**payload, 'lines': [payload['lines'][0]]}, expect=422)
    owner.post('/boq', json={**payload, 'lines': [{**payload['lines'][0], 'qty': '1'}, payload['lines'][1]]}, expect=422)


def test_boq_read_permissions_and_prices_are_enforced(owner, make_user, uoms):
    doc = create(owner, uoms)
    reader = make_user('engineering')
    seen = reader.get(f"/boq/revisions/{doc['id']}")
    assert seen['lines'][1]['budget_unit_price'] is None
    assert seen['summary']['budget_amount'] is None
    reader.post('/boq', json=body(uoms), expect=403)
    make_user('warehouse').get(f"/boq/revisions/{doc['id']}", expect=403)


def test_boq_price_only_comparison_does_not_disclose_masked_changes(owner, make_user, uoms):
    original = publish(owner, create(owner, uoms))
    draft = owner.post(f"/boq/revisions/{original['id']}/derive", json={'version': original['version'], 'reason': 'Price revision'})
    rows = [{key: value for key, value in line.items() if key != 'uom'} for line in draft['lines']]
    rows[1]['budget_unit_price'] = '3'
    draft = owner.put(f"/boq/revisions/{draft['id']}", json={'version': draft['version'], 'title': draft['title'], 'lines': rows})
    reader = make_user('engineering')
    visible = reader.get(f"/boq/revisions/{draft['id']}/compare", params={'other_id': original['id']})
    item = next(row for row in visible['lines'] if row['key'] == 'work')
    assert item['change'] == 'unchanged'
    assert item['before']['budget_unit_price'] is None and item['after']['budget_unit_price'] is None
    financial = owner.get(f"/boq/revisions/{draft['id']}/compare", params={'other_id': original['id']})
    assert next(row for row in financial['lines'] if row['key'] == 'work')['change'] == 'changed'


def test_boq_published_scope_has_database_history_guard(owner, uoms):
    from app.kernel.db import engine
    doc = publish(owner, create(owner, uoms))
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE boq_revision SET title=:title WHERE id=:id'), {'title': 'History overwrite', 'id': doc['id']})
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('DELETE FROM boq_revision WHERE id=:id'), {'id': doc['id']})
    assert owner.get(f"/boq/revisions/{doc['id']}")['title'] == doc['title']


def test_boq_pending_changes_recheck_effective_baseline_at_decision(owner, admin, uoms):
    original = publish(owner, create(owner, uoms))
    drafts = [owner.post(f"/boq/revisions/{original['id']}/derive", json={'version': original['version'], 'reason': f'Alternative {index}'}) for index in range(2)]
    policy = admin.put('/core/approval-policies/boq.revision', json={'levels': [{'role_code': 'owner', 'min_amount': '0'}],
        'active': True, 'allow_self_approve': True, 'reason': 'Controlled BOQ changes'})
    try:
        for draft in drafts:
            assert publish(owner, draft)['status'] == 'pending'
        pending = [row for row in owner.get('/core/approvals?box=mine')['items'] if row['doc_type'] == 'boq.revision' and row['doc_id'] in {draft['id'] for draft in drafts}]
        assert len(pending) == 2
        owner.post(f"/core/approvals/{pending[0]['id']}/decide", json={'version': pending[0]['version'], 'decision': 'approved'})
        owner.post(f"/core/approvals/{pending[1]['id']}/decide", json={'version': pending[1]['version'], 'decision': 'approved'}, expect=409)
        effective = owner.get(f"/boq/revisions/{original['id']}")['effective_revision_id']
        assert effective == pending[0]['doc_id']
    finally:
        admin.put('/core/approval-policies/boq.revision', json={'version': policy['version'], 'levels': [], 'active': False, 'reason': 'Restore isolated policy'})
