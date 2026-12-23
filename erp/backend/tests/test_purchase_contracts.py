import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.kernel.context import Ctx
from app.kernel.db import new_session
from app.kernel.errors import Conflict, DomainError, Forbidden, NotFound
from app.kernel.http import load_principal
from app.kernel.models import Event, User
from tests.test_master import owner, product, uoms
from tests.test_purchase import order, supplier
from tests.test_stock import locations


def context(db, api):
    ident = api.get('/auth/me')['user']['id']
    return Ctx(db=db, principal=load_principal(db, db.get(User, ident)))


def service_order(api, units, supplier, qty=10, price='5.555555'):
    unit = api.post('/master/uoms', json={'code': 'F' + uuid.uuid4().hex[:10], 'name': {'en': 'Exact fee unit'},
        'category_id': next(row for row in api.get('/master/uoms')['uoms'] if row['code'] == 'pcs')['category_id'],
        'factor': '1', 'decimals': 6})
    item = product(api, {**units, 'pcs': unit['id']}, kind='service')
    return item, order(api, item, supplier, qty=qty, price=price)


def test_purchase_service_contract_posts_actual_partial_receipts_and_single_ap_evidence(admin, uoms, locations, supplier):
    from app.modules.purchase.contracts import receive_service
    item, doc = service_order(admin, uoms, supplier)
    results = []
    for qty in ('4.000001', '5.999999'):
        with new_session() as db:
            result = receive_service(context(db, admin), order_id=doc['id'], order_line_id=doc['lines'][0]['id'],
                partner_id=supplier['id'], qty=Decimal(qty), version=doc['version'], location_id=locations['MAIN'],
                reason='Approved subcontract processing receipt')
            db.commit()
        results.append(result)
        actual = admin.get(f"/purchase/receipts/{result['receipt_id']}")
        assert actual['lines'][0]['id'] == result['receipt_line_id']
        assert Decimal(actual['lines'][0]['qty']) == Decimal(qty)
        assert actual['lines'][0]['move_id'] is None
        doc = admin.get(f"/purchase/orders/{doc['id']}")
    assert doc['status'] == 'done'
    assert sum(row['net_amount'] for row in results) == Decimal('55.56')
    assert results[0]['net_amount'] == Decimal('22.22')
    assert results[1]['net_amount'] == Decimal('33.34')
    assert all(row['currency_code'] == 'THB' and row['exchange_rate'] == Decimal('1') for row in results)
    assert admin.get('/stock/moves', params={'product_id': item['id']})['total'] == 0
    with new_session() as db:
        events = list(db.execute(select(Event).where(Event.type == 'settlement.source.confirmed', Event.module == 'PURCHASE')).scalars())
        events = [row for row in events if row.payload['source_type'] == 'purchase.receipt'
            and row.payload['source_id'] in {result['receipt_id'] for result in results}]
    assert len(events) == 2
    assert sum(Decimal(row.payload['lines'][0]['net_amount']) for row in events) == Decimal('55.56')
    assert all(row.payload['side'] == 'AP' and row.payload['partner_id'] == supplier['id'] for row in events)


@pytest.mark.parametrize('invalid', ['physical', 'supplier', 'line'])
def test_purchase_service_contract_rejects_mismatched_basis_without_mutation(admin, uoms, locations, supplier, invalid):
    from app.modules.purchase.contracts import receive_service
    item = product(admin, uoms, kind='part' if invalid == 'physical' else 'service')
    doc = order(admin, item, supplier, qty=10)
    partner = supplier['id']
    line = doc['lines'][0]['id']
    if invalid == 'supplier':
        partner = admin.post('/master/partners', json={'name': 'Different processing supplier', 'is_supplier': True})['id']
    if invalid == 'line':
        other = order(admin, item, supplier, qty=10)
        line = other['lines'][0]['id']
    with new_session() as db:
        with pytest.raises(DomainError):
            receive_service(context(db, admin), order_id=doc['id'], order_line_id=line, partner_id=partner,
                qty=Decimal('1'), version=doc['version'], location_id=locations['MAIN'], reason='Invalid processing source')
    current = admin.get(f"/purchase/orders/{doc['id']}")
    assert current['version'] == doc['version'] and current['lines'][0]['received_qty'] == doc['lines'][0]['received_qty']
    assert admin.get('/purchase/receipts', params={'order_id': doc['id']})['total'] == 0
    assert admin.get('/stock/moves', params={'product_id': item['id']})['total'] == 0


def test_purchase_service_contract_rechecks_version_and_cumulative_quantity(admin, uoms, locations, supplier):
    from app.modules.purchase.contracts import receive_service
    _, doc = service_order(admin, uoms, supplier, qty=2)
    payload = {'order_id': doc['id'], 'order_line_id': doc['lines'][0]['id'], 'partner_id': supplier['id'],
        'qty': Decimal('1'), 'version': doc['version'], 'location_id': locations['MAIN'], 'reason': 'Actual processing receipt'}
    with new_session() as db:
        receive_service(context(db, admin), **payload)
        db.commit()
    with new_session() as db:
        with pytest.raises(Conflict) as error:
            receive_service(context(db, admin), **payload)
        assert error.value.code == 'version_conflict'
    current = admin.get(f"/purchase/orders/{doc['id']}")
    with new_session() as db:
        with pytest.raises(Conflict) as error:
            receive_service(context(db, admin), **{**payload, 'qty': Decimal('2'), 'version': current['version']})
        assert error.value.code == 'receipt_exceeds_open'
    assert admin.get('/purchase/receipts', params={'order_id': doc['id']})['total'] == 1


def test_purchase_service_contract_enforces_current_source_permission_and_scope(admin, uoms, locations, supplier):
    from app.modules.purchase.contracts import receive_service, service_order as basis
    _, doc = service_order(admin, uoms, supplier)
    with new_session() as db:
        ctx = context(db, admin)
        ctx.principal.perms.pop('purchase.receive')
        with pytest.raises(Forbidden):
            receive_service(ctx, order_id=doc['id'], order_line_id=doc['lines'][0]['id'], partner_id=supplier['id'],
                qty=Decimal('1'), version=doc['version'], location_id=locations['MAIN'], reason='Revoked processing access')
    with new_session() as db:
        ctx = context(db, admin)
        ctx.principal.user_id = -1
        ctx.principal.perms['purchase.read'] = 'own'
        with pytest.raises(NotFound):
            basis(ctx, doc['id'], doc['lines'][0]['id'], supplier['id'])
    assert admin.get('/purchase/receipts', params={'order_id': doc['id']})['total'] == 0
