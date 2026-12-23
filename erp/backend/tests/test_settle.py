import datetime as dt
from decimal import Decimal
import uuid

import pytest

from tests.test_master import owner, product, uoms
from tests.test_stock import locations
from tests.test_purchase import supplier, order, receipt


@pytest.fixture(autouse=True)
def business_date(monkeypatch):
    from app.kernel import clock
    monkeypatch.setattr(clock, 'today', lambda: dt.date(2026, 12, 11))


def key():
    return uuid.uuid4().hex


def received_source(owner, uoms, locations, supplier, qty=10, price='100'):
    p = product(owner, uoms)
    doc = order(owner, p, supplier, qty=qty, price=price)
    received = receipt(owner, doc, locations['MAIN'], qty)
    rows = owner.get('/settle/sources', params={'source_type': 'purchase.receipt', 'source_id': received['id']})['items']
    assert len(rows) == 1
    return rows[0], received, doc


def settle_source(owner, source, **extra):
    doc = owner.post('/settle/documents', json={'source_line_ids': [r['id'] for r in source['lines']], **extra}, key=key())
    return owner.post(f"/settle/documents/{doc['id']}/submit", json={'version': doc['version']}, key=key())


def payment(owner, partner_id, amount, **extra):
    return owner.post('/settle/payments', json={'side': 'AP', 'partner_id': partner_id, 'currency_code': 'THB',
        'amount': str(amount), 'reference': key(), 'paid_date': '2026-12-10', 'kind': 'payment', 'reason': 'Bank payment', **extra}, key=key())


def allocate(owner, debt, funds, amount):
    return owner.post('/settle/allocations', json={'debt_id': debt['id'], 'payment_id': funds['id'], 'amount': str(amount),
        'allocated_date': '2026-12-11', 'reason': 'Apply payment'}, key=key())


def test_receipt_creates_one_source_draft_not_an_automatic_debt(owner, uoms, locations, supplier):
    source, received, doc = received_source(owner, uoms, locations, supplier)
    assert Decimal(source['gross_amount']) == 1000
    assert Decimal(source['lines'][0]['qty']) == 10
    assert owner.get('/settle/debts', params={'source_id': source['id']})['total'] == 0
    first = settle_source(owner, source)
    assert first['status'] == 'confirmed'
    assert Decimal(first['debt']['amount']) == 1000
    assert first['debt']['kind'] == 'debit'
    owner.post('/settle/documents', expect=409, json={'source_line_ids': [source['lines'][0]['id']]})
    from app.kernel.db import new_session
    from app.kernel.models import Event
    from app.modules.settle.service import consume_source
    from sqlalchemy import select
    with new_session() as db:
        event = db.execute(select(Event).where(Event.type == 'settlement.source.confirmed',
                        Event.dedupe_key == f"purchase.receipt:{received['id']}:settlement")).scalar_one()
        consume_source(db, event)
        db.commit()
    assert owner.get('/settle/sources', params={'source_type': 'purchase.receipt', 'source_id': received['id']})['total'] == 1


def test_partial_payment_allocation_and_reversal_preserve_cash(owner, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = settle_source(owner, source)
    debt = doc['debt']
    first = payment(owner, supplier['id'], 300)
    allocation = allocate(owner, debt, first, 300)
    assert Decimal(owner.get(f"/settle/debts/{debt['id']}")['balance']) == 700
    last = payment(owner, supplier['id'], 700)
    allocate(owner, debt, last, 700)
    assert Decimal(owner.get(f"/settle/debts/{debt['id']}")['balance']) == 0
    owner.post('/settle/allocations', expect=409, json={'debt_id': debt['id'], 'payment_id': first['id'], 'amount': '1',
        'allocated_date': '2026-12-11', 'reason': 'Cannot apply twice'})
    reversed_row = owner.post(f"/settle/allocations/{allocation['id']}/reverse", json={'reason': 'Incorrect allocation'}, key=key())
    assert reversed_row['reversal_id']
    assert Decimal(owner.get(f"/settle/debts/{debt['id']}")['balance']) == 300
    assert Decimal(owner.get(f"/settle/payments/{first['id']}")['unallocated']) == 300
    assert Decimal(owner.get(f"/settle/payments/{first['id']}")['amount']) == 300
    owner.post(f"/settle/allocations/{allocation['id']}/reverse", expect=409, json={'reason': 'Duplicate reversal'})


def test_prepaid_payment_cannot_cross_partner_or_currency(owner, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source)['debt']
    wrong_currency = payment(owner, supplier['id'], 100, currency_code='USD')
    owner.post('/settle/allocations', expect=422, json={'debt_id': debt['id'], 'payment_id': wrong_currency['id'], 'amount': '100',
        'allocated_date': '2026-12-11', 'reason': 'Wrong currency'})
    other = owner.post('/master/partners', json={'name': key(), 'is_supplier': True})
    wrong_partner = payment(owner, other['id'], 100)
    owner.post('/settle/allocations', expect=422, json={'debt_id': debt['id'], 'payment_id': wrong_partner['id'], 'amount': '100',
        'allocated_date': '2026-12-11', 'reason': 'Wrong supplier'})
    advance = payment(owner, supplier['id'], 1000, kind='advance')
    allocate(owner, debt, advance, 1000)
    assert Decimal(owner.get(f"/settle/debts/{debt['id']}")['balance']) == 0


def invoice(owner, doc, source, qty=10, price='100'):
    return owner.put(f"/settle/documents/{doc['id']}/invoice", json={'version': doc['version'], 'number': key(), 'date': '2026-12-11',
        'lines': [{'source_line_id': source['lines'][0]['id'], 'qty': str(qty), 'unit_price': price, 'tax_rate': '0'}]})


def test_three_way_quantity_difference_blocks_settlement(owner, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = owner.post('/settle/documents', json={'source_line_ids': [source['lines'][0]['id']]})
    doc = invoice(owner, doc, source, qty=11)
    assert doc['match']['status'] == 'quantity_mismatch'
    owner.post(f"/settle/documents/{doc['id']}/submit", expect=409, json={'version': doc['version']})
    doc = invoice(owner, doc, source)
    assert doc['match']['status'] == 'matched'
    doc = owner.post(f"/settle/documents/{doc['id']}/submit", json={'version': doc['version']})
    assert Decimal(doc['debt']['amount']) == 1000


def test_price_variance_needs_approval_and_posts_only_difference(owner, admin, make_user, uoms, locations, supplier):
    from app.kernel.db import new_session
    from app.kernel.models import Event
    from sqlalchemy import select
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = owner.post('/settle/documents', json={'source_line_ids': [source['lines'][0]['id']]})
    doc = invoice(owner, doc, source, price='110')
    assert Decimal(doc['variance_amount']) == 100
    owner.post(f"/settle/documents/{doc['id']}/submit", expect=409, json={'version': doc['version']})
    policy = admin.put('/core/approval-policies/settle.variance', json={'levels': [{'min_amount': '0', 'role_code': 'finance'}], 'reason': 'Control invoice variances'})
    try:
        doc = owner.post(f"/settle/documents/{doc['id']}/submit", json={'version': doc['version']})
        assert doc['status'] == 'variance_pending' and doc['debt'] is None
        approver = make_user('finance')
        request = next(r for r in approver.get('/core/approvals')['items'] if r['doc_type'] == 'settle.variance' and r['doc_id'] == doc['id'])
        approver.post(f"/core/approvals/{request['id']}/decide", json={'decision': 'approved', 'version': request['version']})
        doc = owner.get(f"/settle/documents/{doc['id']}")
        assert doc['status'] == 'confirmed' and Decimal(doc['debt']['amount']) == 1100
        with new_session() as db:
            events = db.execute(select(Event).where(Event.type == 'settlement.variance.confirmed')).scalars().all()
            matching = [r for r in events if r.payload['settlement_id'] == doc['id']]
            assert len(matching) == 1 and Decimal(matching[0].payload['net_delta']) == 100
        owner.put(f"/settle/documents/{doc['id']}/invoice", expect=409, json={'version': doc['version'], 'number': key(), 'date': '2026-12-11',
            'lines': [{'source_line_id': source['lines'][0]['id'], 'qty': '10', 'unit_price': '120', 'tax_rate': '0'}]})
    finally:
        admin.put('/core/approval-policies/settle.variance', json={'levels': [], 'active': False, 'version': policy['version'], 'reason': 'Reset test policy'})


def test_return_credit_can_offset_or_refund_without_changing_original_cash(owner, uoms, locations, supplier):
    source, received, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source)['debt']
    returned = owner.post(f"/purchase/receipts/{received['id']}/returns", json={'reason': 'Return five units',
        'lines': [{'receipt_line_id': received['lines'][0]['id'], 'qty': '5'}]})
    returned_source = owner.get('/settle/sources', params={'source_type': 'purchase.return', 'source_id': returned['id']})['items'][0]
    credit = settle_source(owner, returned_source)['debt']
    assert credit['kind'] == 'credit' and Decimal(credit['amount']) == 500
    owner.post('/settle/allocations', json={'debt_id': debt['id'], 'credit_id': credit['id'], 'amount': '200',
        'allocated_date': '2026-12-11', 'reason': 'Offset return credit'})
    refund = payment(owner, supplier['id'], 300, kind='refund')
    allocate(owner, credit, refund, 300)
    assert Decimal(owner.get(f"/settle/debts/{credit['id']}")['balance']) == 0
    assert Decimal(owner.get(f"/settle/debts/{debt['id']}")['balance']) == 800
    owner.post('/settle/allocations', expect=422, json={'debt_id': debt['id'], 'payment_id': refund['id'], 'amount': '1',
        'allocated_date': '2026-12-11', 'reason': 'Cannot use a refund to pay an invoice'})


def test_aging_uses_due_date_and_reversal_effective_date(owner, uoms, locations, supplier, monkeypatch):
    from app.kernel import clock
    monkeypatch.setattr(clock, 'today', lambda: dt.date(2026, 12, 1))
    source, _, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source, due_date='2026-11-01')['debt']
    monkeypatch.setattr(clock, 'today', lambda: dt.date(2026, 12, 11))
    funds = payment(owner, supplier['id'], 300)
    row = allocate(owner, debt, funds, 300)
    monkeypatch.setattr(clock, 'today', lambda: dt.date(2026, 12, 20))
    owner.post(f"/settle/allocations/{row['id']}/reverse", json={'reason': 'Reverse on December 20', 'reversed_date': '2026-12-20'})
    before = owner.get('/settle/aging', params={'as_of': '2026-12-15', 'side': 'AP', 'partner_id': supplier['id'], 'settlement_id': debt['settlement_id']})
    assert before['basis'] == 'due_date' and Decimal(before['items'][0]['days_31_60']) == 700
    after = owner.get('/settle/aging', params={'as_of': '2026-12-21', 'side': 'AP', 'partner_id': supplier['id'], 'settlement_id': debt['settlement_id']})
    assert Decimal(after['items'][0]['days_31_60']) == 1000


def test_concurrent_allocations_cannot_over_apply_payment(owner, uoms, locations, supplier):
    from concurrent.futures import ThreadPoolExecutor
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.errors import Conflict
    from app.kernel.http import load_principal
    from app.kernel.models import User
    from app.modules.settle.api import AllocationIn
    from app.modules.settle.service import create_allocation
    debt_ids = [settle_source(owner, received_source(owner, uoms, locations, supplier)[0])['debt']['id'] for _ in range(2)]
    funds = payment(owner, supplier['id'], 1000)
    user_id = owner.get('/auth/me')['user']['id']

    def attempt(debt_id):
        with new_session() as db:
            ctx = Ctx(db, load_principal(db, db.get(User, user_id)))
            try:
                create_allocation(ctx, AllocationIn(debt_id=debt_id, payment_id=funds['id'], amount='800', allocated_date='2026-12-11', reason='Concurrent payment'))
                db.commit()
                return 'posted'
            except Conflict:
                db.rollback()
                return 'blocked'

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, debt_ids)) == ['blocked', 'posted']
    assert Decimal(owner.get(f"/settle/payments/{funds['id']}")['unallocated']) == 200


def test_refunded_advance_is_not_available_for_allocation(owner, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source)['debt']
    advance = payment(owner, supplier['id'], 1000, kind='advance')
    refund = payment(owner, supplier['id'], 400, kind='refund', refund_of_id=advance['id'])
    assert refund['refund_of_id'] == advance['id']
    assert Decimal(owner.get(f"/settle/payments/{advance['id']}")['unallocated']) == 600
    owner.post('/settle/allocations', expect=409, json={'debt_id': debt['id'], 'payment_id': advance['id'], 'amount': '700',
        'allocated_date': '2026-12-11', 'reason': 'Refunded funds unavailable'})
    allocate(owner, debt, advance, 600)
    owner.post('/settle/payments', expect=409, json={'side': 'AP', 'partner_id': supplier['id'], 'currency_code': 'THB', 'amount': '1',
        'reference': key(), 'paid_date': '2026-12-11', 'kind': 'refund', 'refund_of_id': advance['id'], 'reason': 'Cannot refund allocated funds'})


def test_payment_idempotency_and_duplicate_bank_reference(owner, supplier):
    body = {'side': 'AP', 'partner_id': supplier['id'], 'currency_code': 'THB', 'amount': '300', 'reference': key(),
        'paid_date': '2026-12-10', 'reason': 'Bank transfer'}
    k = key()
    first = owner.post('/settle/payments', json=body, key=k)
    assert owner.post('/settle/payments', json=body, key=k) == first
    owner.post('/settle/payments', expect=409, json=body, key=key())


def test_posted_financial_facts_cannot_be_updated_in_database(owner, uoms, locations, supplier):
    from app.kernel.db import new_session
    from app.modules.settle.models import Debt, Payment, Settlement
    from sqlalchemy import update
    from sqlalchemy.exc import DBAPIError
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = settle_source(owner, source)
    funds = payment(owner, supplier['id'], 300)
    for model, ident in [(Debt, doc['debt']['id']), (Payment, funds['id']), (Settlement, doc['id'])]:
        with new_session() as db:
            with pytest.raises(DBAPIError, match='immutable'):
                db.execute(update(model).where(model.id == ident).values(**({'gross_amount': 1} if model is Settlement else {'amount': 1})))


def test_settlement_without_payment_permission_is_masked(owner, admin, make_user, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = settle_source(owner, source)
    role = admin.post('/core/roles', json={'code': 'stl_' + key()[:8], 'name': {'en': 'Settlement reader'}, 'scope': 'all',
        'permissions': ['settle.read', 'settle.write'], 'reason': 'Masked reader'})
    reader = make_user('warehouse')
    user_id = reader.get('/auth/me')['user']['id']
    user = next(r for r in admin.get('/core/users')['items'] if r['id'] == user_id)
    admin.patch(f"/core/users/{user_id}", json={'name': user['name'], 'role_ids': [role['id']], 'version': user['version'], 'reason': 'Grant scoped access'})
    seen = reader.get(f"/settle/documents/{doc['id']}")
    assert seen['gross_amount'] is None and seen['lines'][0]['unit_price'] is None and seen['match'] is None
    assert seen['debt']['balance'] is None
    reader.post('/settle/documents', expect=403, json={'source_line_ids': [source['lines'][0]['id']]})
    reader.get('/settle/aging', expect=403)


def test_manual_settlement_requires_evidence_and_unique_external_origin(owner, supplier):
    body = {'side': 'AP', 'partner_id': supplier['id'], 'currency_code': 'THB', 'amount': '1000',
        'origin_type': 'external.supplier_statement', 'origin_id': 830001, 'reference': key(), 'posted_date': '2026-12-11',
        'due_date': '2026-12-31', 'reason': 'Approved opening payable'}
    doc = owner.post('/settle/manual', json=body)
    assert doc['source_kind'] == 'manual'
    owner.post(f"/settle/documents/{doc['id']}/submit", expect=422, json={'version': doc['version']})
    owner.post('/core/attachments', data={'owner_type': 'settle.document', 'owner_id': doc['id']},
        files={'file': ('statement.txt', b'Approved supplier statement', 'text/plain')})
    doc = owner.post(f"/settle/documents/{doc['id']}/submit", json={'version': doc['version']})
    assert Decimal(doc['debt']['amount']) == 1000
    owner.post('/settle/manual', expect=409, json=body)


def test_linked_settlement_adjustment_does_not_overwrite_paid_debt(owner, uoms, locations, supplier):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    doc = settle_source(owner, source)
    funds = payment(owner, supplier['id'], 1000)
    allocate(owner, doc['debt'], funds, 1000)
    adjustment = owner.post(f"/settle/documents/{doc['id']}/adjustments", json={'amount': '-100', 'origin_id': 830002, 'reference': key(),
        'reason': 'Supplier credit note after invoice settlement'})
    assert adjustment['original_id'] == doc['id']
    owner.post('/core/attachments', data={'owner_type': 'settle.document', 'owner_id': adjustment['id']},
        files={'file': ('credit-note.txt', b'Authorized credit note for 100 THB', 'text/plain')})
    adjustment = owner.post(f"/settle/documents/{adjustment['id']}/submit", json={'version': adjustment['version']})
    assert adjustment['debt']['kind'] == 'credit' and Decimal(adjustment['debt']['amount']) == 100
    assert Decimal(owner.get(f"/settle/debts/{doc['debt']['id']}")['balance']) == 0
    assert Decimal(owner.get(f"/settle/payments/{funds['id']}")['amount']) == 1000


@pytest.mark.parametrize('field', ['paid_date', 'allocated_date', 'reversed_date'])
def test_future_financial_mutations_are_rejected(owner, uoms, locations, supplier, field):
    source, _, _ = received_source(owner, uoms, locations, supplier)
    debt = settle_source(owner, source)['debt']
    if field == 'paid_date':
        owner.post('/settle/payments', expect=422, json={'side': 'AP', 'partner_id': supplier['id'], 'currency_code': 'THB', 'amount': '100',
            'reference': key(), 'paid_date': '2026-12-31', 'reason': 'Future cash is not a posted fact'})
        return
    funds = payment(owner, supplier['id'], 300)
    if field == 'allocated_date':
        owner.post('/settle/allocations', expect=422, json={'debt_id': debt['id'], 'payment_id': funds['id'], 'amount': '100',
            'allocated_date': '2026-12-31', 'reason': 'Future allocation'})
    else:
        row = allocate(owner, debt, funds, 100)
        owner.post(f"/settle/allocations/{row['id']}/reverse", expect=422, json={'reason': 'Future reversal', 'reversed_date': '2026-12-31'})
