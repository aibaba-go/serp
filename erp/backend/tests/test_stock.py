from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
import uuid

import pytest
from sqlalchemy import func, select

from tests.test_master import owner, product, uoms


def token():
    return uuid.uuid4().hex


@pytest.fixture(scope='session')
def locations(owner):
    rows = owner.get('/stock/locations')['items']
    return {r['code']: r['id'] for r in rows}


def transfer(api, locs, p, qty, cost=None, kind='opening', source=None, target=None, lot=None):
    line = {'product_id': p['id'], 'qty': str(qty)}
    if cost is not None:
        line['unit_cost'] = str(cost)
    if lot:
        line['lot_code'] = lot
    doc = api.post('/stock/transfers', json={
        'kind': kind, 'from_location_id': source or locs['ADJUSTMENT'],
        'to_location_id': target or locs['MAIN'], 'note': 'Verified opening balance', 'lines': [line],
    })
    return api.post(f"/stock/transfers/{doc['id']}/post", json={'version': doc['version']}, key=token())


def balance(api, p, loc):
    return api.get('/stock/balances', params={'product_id': p['id'], 'location_id': loc})['items']


def test_stock_opening_transfer_and_ledger(owner, uoms, locations):
    p = product(owner, uoms)
    initial = transfer(owner, locations, p, 100, 30)
    assert initial['status'] == 'done'
    secondary = owner.post('/stock/locations', json={'code': 'BIN-' + token()[:8], 'name': 'Secondary bin',
                                                   'kind': 'internal', 'warehouse_id': 1})
    transfer(owner, locations, p, 20, kind='internal', source=locations['MAIN'], target=secondary['id'])
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 80
    assert Decimal(balance(owner, p, secondary['id'])[0]['on_hand']) == 20
    valuation = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(valuation['qty']) == 100 and Decimal(valuation['value']) == 3000
    moves = owner.get('/stock/moves', params={'product_id': p['id']})['items']
    assert len(moves) == 2 and {m['valuation'] for m in moves} == {'in', 'internal'}


def test_stock_moving_average_and_reversal(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 10)
    transfer(owner, locations, p, 10, 20)
    outgoing = transfer(owner, locations, p, 5, kind='scrap', source=locations['MAIN'], target=locations['SCRAP'])
    val = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(val['qty']) == 15 and Decimal(val['value']) == 225 and Decimal(val['avg_cost']) == 15
    owner.post(f"/stock/transfers/{outgoing['id']}/reverse", json={'version': outgoing['version'], 'reason': 'Scrapped in error'}, key=token())
    val = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(val['qty']) == 20 and Decimal(val['value']) == 300
    owner.post(f"/stock/transfers/{outgoing['id']}/reverse", expect=409,
               json={'version': outgoing['version'], 'reason': 'Duplicate correction'}, key=token())


def test_count_stale_snapshot_is_blocked(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 100, 30)
    count = owner.post('/stock/counts', json={'location_id': locations['MAIN'], 'product_ids': [p['id']], 'note': 'Cycle count'})
    transfer(owner, locations, p, 1, 30)
    count = owner.put(f"/stock/counts/{count['id']}", json={'version': count['version'], 'note': 'Counted physically',
                      'lines': [{'id': count['lines'][0]['id'], 'counted_qty': '97'}]})
    err = owner.post(f"/stock/counts/{count['id']}/submit", expect=409, json={'version': count['version']})
    assert err['error']['code'] == 'count_stale'
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 101


def test_count_posts_approved_difference(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 100, 30)
    count = owner.post('/stock/counts', json={'location_id': locations['MAIN'], 'product_ids': [p['id']], 'note': 'Cycle count'})
    count = owner.put(f"/stock/counts/{count['id']}", json={'version': count['version'], 'note': 'Three pieces missing',
                      'lines': [{'id': count['lines'][0]['id'], 'counted_qty': '97'}]})
    count = owner.post(f"/stock/counts/{count['id']}/submit", json={'version': count['version']}, key=token())
    assert count['status'] == 'done' and Decimal(count['lines'][0]['difference']) == -3
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 97
    assert Decimal(owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]['value']) == 2910
    owner.put(f"/stock/counts/{count['id']}", expect=409, json={'version': count['version'], 'note': 'overwrite', 'lines': []})


def test_count_pending_policy_prevents_direct_post(owner, admin, make_user, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 30)
    admin.put('/core/approval-policies/stock.count', json={'name': {'en': 'Inventory differences'},
               'levels': [{'role_code': 'owner', 'min_amount': '0'}], 'allow_self_approve': False, 'active': True, 'reason': 'Test policy'})
    warehouse = make_user('warehouse')
    count = warehouse.post('/stock/counts', json={'location_id': locations['MAIN'], 'product_ids': [p['id']], 'note': 'Missing piece'})
    count = warehouse.put(f"/stock/counts/{count['id']}", json={'version': count['version'], 'note': 'Missing piece',
                      'lines': [{'id': count['lines'][0]['id'], 'counted_qty': '9'}]})
    count = warehouse.post(f"/stock/counts/{count['id']}/submit", json={'version': count['version']})
    assert count['status'] == 'pending'
    mine = warehouse.get('/core/approvals', params={'box': 'mine'})['items'][0]
    assert mine['amount'] is None and 'amount' in mine['masked']
    assert 'min_amount' not in mine['levels'][0]
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 10
    pending = [r for r in owner.get('/core/approvals')['items'] if r['doc_type'] == 'stock.count' and r['doc_id'] == count['id']][0]
    owner.post(f"/core/approvals/{pending['id']}/decide", json={'decision': 'approved', 'version': pending['version']}, key=token())
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 9
    admin.put('/core/approval-policies/stock.count', json={'name': {'en': 'Inventory differences'}, 'levels': [], 'active': True, 'reason': 'Reset test policy'})


def test_stock_cost_hidden_and_opening_requires_cost_permission(owner, make_user, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 30)
    warehouse = make_user('warehouse')
    seen = balance(warehouse, p, locations['MAIN'])[0]
    assert seen['value'] is None and 'value' in seen['masked']
    assert warehouse.get('/stock/valuations', expect=403)['error']['code'] == 'forbidden'
    warehouse.post('/stock/transfers', expect=403, json={'kind': 'opening', 'from_location_id': locations['ADJUSTMENT'],
                 'to_location_id': locations['MAIN'], 'note': 'Forbidden valuation',
                 'lines': [{'product_id': p['id'], 'qty': '10', 'unit_cost': '0'}]})


def test_stock_lot_and_service_guards(owner, uoms, locations):
    service = product(owner, uoms, kind='service')
    owner.post('/stock/transfers', expect=422, json={'kind': 'opening', 'from_location_id': locations['ADJUSTMENT'],
               'to_location_id': locations['MAIN'], 'note': 'invalid', 'lines': [{'product_id': service['id'], 'qty': '1', 'unit_cost': '1'}]})
    p = product(owner, uoms, tracking='lot')
    transfer(owner, locations, p, 5, 10, lot='BATCH-001')
    transfer(owner, locations, p, 5, 10, lot='BATCH-002')
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.errors import DomainError
    from app.modules.stock.engine import post_move
    with new_session() as db:
        with pytest.raises(DomainError, match='Lot'):
            post_move(Ctx(db), product_id=p['id'], qty=1, lot_id=9999999, from_location_id=locations['MAIN'],
                      to_location_id=locations['SCRAP'], origin_module='STOCK', origin_type='test')


def test_concurrent_reservations_and_consumption(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 30)
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.modules.stock.engine import InsufficientStock, reserve, post_move
    from app.modules.stock.models import Reservation
    barrier = Barrier(2)

    def attempt(origin):
        with new_session() as db:
            barrier.wait(timeout=10)
            try:
                reserve(Ctx(db), product_id=p['id'], location_id=locations['MAIN'], qty=8,
                        origin_module='TRADE', origin_type='test', origin_id=origin)
                db.commit()
                return 'reserved'
            except InsufficientStock:
                db.rollback()
                return 'blocked'

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [1001, 1002]))
    assert sorted(results) == ['blocked', 'reserved']
    with new_session() as db:
        res = db.execute(select(Reservation).where(Reservation.product_id == p['id'], Reservation.status == 'active')).scalar_one()
        post_move(Ctx(db), product_id=p['id'], qty=8, from_location_id=locations['MAIN'], to_location_id=locations['CUSTOMER'],
                  origin_module='TRADE', origin_type='test', reservation_id=res.id)
        db.commit()
    row = balance(owner, p, locations['MAIN'])[0]
    assert Decimal(row['on_hand']) == 2 and Decimal(row['reserved']) == 0 and Decimal(row['available']) == 2


def test_concurrent_outbound_moves_never_overdraw(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 30)
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.modules.stock.engine import InsufficientStock, post_move
    barrier = Barrier(2)

    def attempt(_):
        with new_session() as db:
            barrier.wait(timeout=10)
            try:
                post_move(Ctx(db), product_id=p['id'], qty=8, from_location_id=locations['MAIN'], to_location_id=locations['SCRAP'],
                          origin_module='STOCK', origin_type='test')
                db.commit()
                return 'posted'
            except InsufficientStock:
                db.rollback()
                return 'blocked'

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ['blocked', 'posted']
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 2


def test_stock_rejects_negative_cost_and_inactive_location(owner, uoms, locations):
    p = product(owner, uoms)
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.errors import DomainError
    from app.modules.stock.engine import post_move
    with new_session() as db:
        with pytest.raises(DomainError):
            post_move(Ctx(db), product_id=p['id'], qty=1, unit_cost=Decimal('-1'), from_location_id=locations['ADJUSTMENT'],
                      to_location_id=locations['MAIN'], origin_module='STOCK', origin_type='test')
    inactive = owner.post('/stock/locations', json={'code': 'OFF-' + token()[:8], 'name': 'Closed bin',
                                                  'kind': 'internal', 'warehouse_id': 1, 'active': False})
    with new_session() as db:
        with pytest.raises(DomainError):
            post_move(Ctx(db), product_id=p['id'], qty=1, unit_cost=Decimal('1'), from_location_id=locations['ADJUSTMENT'],
                      to_location_id=inactive['id'], origin_module='STOCK', origin_type='test')


def test_stock_transfer_is_idempotent_and_posted_lines_are_immutable(owner, uoms, locations):
    p = product(owner, uoms)
    body = {'kind': 'opening', 'from_location_id': locations['ADJUSTMENT'], 'to_location_id': locations['MAIN'],
            'note': 'Opening balance', 'lines': [{'product_id': p['id'], 'qty': '10', 'unit_cost': '3'}]}
    key = token()
    first = owner.post('/stock/transfers', json=body, key=key)
    assert owner.post('/stock/transfers', json=body, key=key)['id'] == first['id']
    post_key = token()
    posted = owner.post(f"/stock/transfers/{first['id']}/post", json={'version': first['version']}, key=post_key)
    assert owner.post(f"/stock/transfers/{first['id']}/post", json={'version': first['version']}, key=post_key) == posted
    owner.put(f"/stock/transfers/{first['id']}", expect=409, json={**body, 'version': posted['version']})
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 10


def test_public_stock_contract_consumes_reserved_stock_once(owner, uoms, locations):
    import importlib.util
    assert importlib.util.find_spec('app.modules.stock.contracts') is not None, 'The public stock contract is required'
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.modules.stock.contracts import consume, reserve_stock
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 3)
    with new_session() as db:
        ctx = Ctx(db)
        assert reserve_stock(ctx, product_id=p['id'], location_id=locations['MAIN'], qty=8, origin_module='TRADE',
                             origin_type='trade.order', origin_id=888, origin_line_id=999) == 8
        db.commit()
    with new_session() as db:
        result = consume(Ctx(db), product_id=p['id'], location_id=locations['MAIN'], to_location_id=locations['CUSTOMER'], qty=8,
                         origin_module='TRADE', origin_type='trade.delivery', origin_id=789, origin_line_id=999,
                         reservation_origin_type='trade.order', reservation_origin_id=888)
        assert sum(Decimal(r['qty']) for r in result) == 8
        assert sum(Decimal(r['value']) for r in result) == 24
        db.commit()
    seen = balance(owner, p, locations['MAIN'])[0]
    assert Decimal(seen['on_hand']) == 2 and Decimal(seen['reserved']) == 0


def test_ledger_value_reconciles_after_last_unit_is_consumed(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 1, 1)
    transfer(owner, locations, p, 2, 2)
    transfer(owner, locations, p, 3, kind='scrap', source=locations['MAIN'], target=locations['SCRAP'])
    from app.kernel.db import new_session
    from app.modules.stock.models import Move
    with new_session() as db:
        inward = db.execute(select(func.sum(Move.value)).where(Move.product_id == p['id'], Move.valuation == 'in')).scalar()
        outward = db.execute(select(func.sum(Move.value)).where(Move.product_id == p['id'], Move.valuation == 'out')).scalar()
        assert inward == outward
    val = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(val['qty']) == 0 and Decimal(val['value']) == 0
    outgoing = owner.get('/stock/transfers')['items'][0]
    owner.post(f"/stock/transfers/{outgoing['id']}/reverse", json={'version': outgoing['version'], 'reason': 'Correct scrapping'}, key=token())
    val = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(val['value']) == 5


def test_original_cost_return_never_silently_erases_negative_valuation(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 100)
    transfer(owner, locations, p, 10, 1)
    transfer(owner, locations, p, 15, kind='scrap', source=locations['MAIN'], target=locations['SCRAP'])
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.kernel.errors import DomainError
    from app.modules.stock.engine import post_move
    with new_session() as db:
        with pytest.raises(DomainError) as err:
            post_move(Ctx(db), product_id=p['id'], qty=4, unit_cost=Decimal('100'), from_location_id=locations['MAIN'],
                      to_location_id=locations['SUPPLIER'], origin_module='PURCHASE', origin_type='test')
        assert err.value.code == 'valuation_conflict'
    val = owner.get('/stock/valuations', params={'product_id': p['id']})['items'][0]
    assert Decimal(val['qty']) == 5 and Decimal(val['value']) == Decimal('252.5')


def test_release_locks_products_before_reservations(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 3)
    from sqlalchemy import event
    from app.kernel.context import Ctx
    from app.kernel.db import new_session
    from app.modules.stock.engine import release, reserve
    with new_session() as db:
        reserve(Ctx(db), product_id=p['id'], qty=8, location_id=locations['MAIN'], origin_module='TRADE', origin_type='test', origin_id=9001)
        db.commit()
    statements = []
    with new_session() as db:
        conn = db.connection()
        def capture(_conn, _cursor, statement, _params, _context, _many):
            if 'FOR UPDATE' in statement:
                statements.append(statement)
        event.listen(conn, 'before_cursor_execute', capture)
        assert release(Ctx(db), 'TRADE', 'test', 9001) == 8
        db.commit()
    assert statements and 'stk_valuation' in statements[0], 'release must use the same lock order as consumption'


def test_stock_ledger_rejects_direct_update(owner, uoms, locations):
    p = product(owner, uoms)
    transfer(owner, locations, p, 10, 3)
    from app.kernel.db import new_session
    from app.modules.stock.models import Move
    from sqlalchemy.exc import DBAPIError
    with new_session() as db:
        with pytest.raises(DBAPIError):
            db.execute(Move.__table__.update().where(Move.product_id == p['id']).values(qty=999))
    assert Decimal(balance(owner, p, locations['MAIN'])[0]['on_hand']) == 10
