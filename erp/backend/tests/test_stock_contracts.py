from decimal import Decimal

import pytest

from app.kernel.db import new_session
from app.kernel.errors import DomainError, Forbidden
from tests.test_master import owner, product, uoms
from tests.test_purchase_contracts import context
from tests.test_stock import locations, transfer


def test_subcontract_custody_preserves_company_value_and_is_not_available(admin, uoms, locations):
    from app.modules.stock.contracts import availability, post_stock, subcontract_location
    item = product(admin, uoms)
    transfer(admin, locations, item, 10, 7)
    with new_session() as db:
        ctx = context(db, admin)
        first = subcontract_location(ctx, 101, 201)
        assert subcontract_location(ctx, 101, 201) == first
        second = subcontract_location(ctx, 102, 201)
        assert second != first
        move = post_stock(ctx, product_id=item['id'], qty=Decimal('4'), from_location_id=locations['MAIN'],
            to_location_id=first, origin_module='SUBCON', origin_type='subcon.send', origin_id=101)
        assert move['valuation'] == 'internal' and move['value'] == 0
        balance = availability(db, item['id'], first)
        assert balance['on_hand'] == 4 and balance['available'] == 0
        db.commit()
    valuation = admin.get('/stock/valuations', params={'product_id': item['id']})['items'][0]
    assert Decimal(valuation['qty']) == 10 and Decimal(valuation['value']) == 70
    custody = next(row for row in admin.get('/stock/locations')['items'] if row['id'] == first)
    assert custody['kind'] == 'transit' and not custody['usable']


def test_subcontract_custody_rejects_changed_location_and_missing_permission(admin):
    from app.modules.stock.contracts import subcontract_location
    with new_session() as db:
        ctx = context(db, admin)
        ident = subcontract_location(ctx, 103, 202)
        db.commit()
    row = next(row for row in admin.get('/stock/locations')['items'] if row['id'] == ident)
    admin.put(f'/stock/locations/{ident}', json={**row, 'active': False})
    with new_session() as db:
        with pytest.raises(DomainError) as error:
            subcontract_location(context(db, admin), 103, 202)
        assert error.value.code == 'subcon_custody_location'
    with new_session() as db:
        ctx = context(db, admin)
        ctx.principal.perms.pop('stock.write')
        with pytest.raises(Forbidden):
            subcontract_location(ctx, 104, 202)
