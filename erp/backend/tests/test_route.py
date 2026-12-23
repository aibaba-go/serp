import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import text

from tests.test_master import owner, product, uoms
from tests.test_stock import locations, transfer
from tests.test_mfg import action, setup


def resource(api, **values):
    return api.post('/route/resources', json={'code': 'WC-' + uuid.uuid4().hex[:10], 'name': 'Assembly station', 'daily_minutes': '480', 'hourly_rate': '12', **values})


def route(api, item, station, **values):
    return api.post('/route/revisions', json={'code': 'RT-' + uuid.uuid4().hex[:10], 'product_id': item['id'], 'operations': [
        {'key': 'cut', 'name': 'Cut', 'resource_id': station['id'], 'setup_minutes': '10', 'unit_minutes': '2'},
        {'key': 'pack', 'name': 'Pack', 'resource_id': station['id'], 'unit_minutes': '1'}], **values})


def report(api, execution, key, **values):
    return api.post(f"/route/executions/{execution['order_id']}/report", json={'version': execution['version'], 'operation_key': key,
        'good_qty': '0', 'scrap_qty': '0', 'minutes': '0', **values})


def test_route_publication_derivation_and_immutable_history(admin, uoms):
    item, station = product(admin, uoms, kind='finished'), resource(admin)
    draft = route(admin, item, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    assert published['status'] == 'published'
    assert published['operations'][0]['hourly_rate'] == '12.000000'
    admin.put(f"/route/revisions/{published['id']}", json={'version': published['version'], 'operations': []}, expect=409)
    derived = admin.post(f"/route/revisions/{published['id']}/derive", json={'version': published['version'], 'reason': 'Improve packing'})
    assert derived['revision'] == 2 and derived['source_revision_id'] == published['id']
    from app.kernel.db import engine
    with pytest.raises(Exception), engine().begin() as conn:
        conn.execute(text('UPDATE route_revision SET operations=\'[]\' WHERE id=:id'), {'id': published['id']})


def test_route_frozen_execution_sequence_and_completion_gate(admin, uoms, locations):
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    station = resource(admin)
    draft = route(admin, finished, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    execution = admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']})
    assert execution['operations'][0]['planned_minutes'] == '30.000000'
    admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']}, expect=409)
    admin.post(f"/route/executions/{order['id']}/report", json={'version': execution['version'], 'operation_key': 'cut', 'good_qty': '1', 'scrap_qty': '0', 'minutes': '1'}, expect=409)
    order = action(admin, order, 'submit')
    transfer(admin, locations, raw, 20, 2)
    order = action(admin, order, 'issue', material_id=order['materials'][0]['id'], qty='20')
    admin.post(f"/mfg/orders/{order['id']}/finish", json={'version': order['version'], 'qty': '1'}, expect=409)
    admin.post(f"/route/executions/{order['id']}/report", json={'version': execution['version'], 'operation_key': 'pack', 'good_qty': '1', 'minutes': '1'}, expect=409)
    execution = report(admin, execution, 'cut', good_qty='10', minutes='30')
    execution = report(admin, execution, 'pack', good_qty='4', minutes='5')
    order = action(admin, order, 'finish', qty='4')
    admin.post(f"/mfg/orders/{order['id']}/finish", json={'version': order['version'], 'qty': '6'}, expect=409)
    execution = report(admin, execution, 'pack', good_qty='6', minutes='6')
    assert execution['operations'][1]['good_qty'] == '10.000000'
    assert sum(Decimal(row['value']) for row in execution['reports']) == Decimal('8.2')
    assert action(admin, order, 'finish', qty='6')['status'] == 'done'
    admin.post(f"/route/executions/{order['id']}/report", json={'version': execution['version'], 'operation_key': 'pack', 'good_qty': '1', 'minutes': '1'}, expect=409)


def test_route_report_replay_parallel_reversal_and_capacity(admin, uoms, locations):
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    station = resource(admin, daily_minutes='20')
    draft = route(admin, finished, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    execution = admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']})
    order = action(admin, order, 'submit')
    payload = {'version': execution['version'], 'operation_key': 'cut', 'good_qty': '10', 'minutes': '30'}
    key = uuid.uuid4().hex
    execution = admin.post(f"/route/executions/{order['id']}/report", json=payload, key=key)
    assert admin.post(f"/route/executions/{order['id']}/report", json=payload, key=key) == execution
    admin.post(f"/route/executions/{order['id']}/report", json={**payload, 'minutes': '29'}, key=key, expect=409)
    load = admin.get('/route/load', params={'start': order['start_date'], 'end': order['due_date']})
    assert any(row['resource_id'] == station['id'] and row['overloaded'] for row in load['items'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: admin.client.post(f"/api/v1/route/executions/{order['id']}/report", json={
            'version': execution['version'], 'operation_key': 'pack', 'good_qty': '10', 'minutes': '10'}), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    current = admin.get(f"/route/executions/{order['id']}")
    cut = current['reports'][0]
    admin.post(f"/route/executions/{order['id']}/reverse", json={'version': current['version'], 'report_id': cut['id'], 'reason': 'Would invalidate packing'}, expect=409)
    current = admin.post(f"/route/executions/{order['id']}/reverse", json={'version': current['version'], 'report_id': current['reports'][1]['id'], 'reason': 'Wrong output'})
    assert current['operations'][1]['good_qty'] == '0.000000'
    assert len(current['reports']) == 3


def test_route_scrap_rework_permission_and_cost_masking(admin, make_user, uoms, locations):
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    station = resource(admin)
    draft = route(admin, finished, station, operations=[{'key': 'only', 'name': 'Only', 'resource_id': station['id'], 'unit_minutes': '1'}])
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    execution = admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']})
    order = action(admin, order, 'submit')
    execution = report(admin, execution, 'only', good_qty='8', scrap_qty='2', minutes='10', reason='Damaged output')
    admin.post(f"/route/executions/{order['id']}/report", json={'version': execution['version'], 'operation_key': 'only', 'good_qty': '2', 'minutes': '2'}, expect=409)
    execution = report(admin, execution, 'only', good_qty='2', minutes='2', rework=True, reason='Replacement production')
    assert execution['operations'][0]['scrap_qty'] == '2.000000'
    reader = make_user('engineering')
    assert reader.get(f"/route/revisions/{published['id']}")['operations'][0]['hourly_rate'] is None
    assert reader.get(f"/route/executions/{order['id']}")['reports'][0]['value'] is None
    reader.post(f"/route/executions/{order['id']}/report", json={'version': execution['version'], 'operation_key': 'only', 'good_qty': '1', 'minutes': '1'}, expect=403)
    make_user('sales').get('/route/revisions', expect=403)


def test_route_downstream_rework_replaces_scrap_without_erasing_scrap_history(admin, uoms, locations):
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    station = resource(admin)
    draft = route(admin, finished, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    execution = admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']})
    action(admin, order, 'submit')
    execution = report(admin, execution, 'cut', good_qty='10', minutes='20')
    execution = report(admin, execution, 'pack', good_qty='8', scrap_qty='2', reason='Damaged packaging')
    execution = report(admin, execution, 'pack', good_qty='2', rework=True, reason='Replacement packaging')
    assert execution['operations'][1]['good_qty'] == '10.000000'
    assert execution['operations'][1]['scrap_qty'] == '2.000000'


def test_route_rate_changes_do_not_reprice_published_or_bound_history(admin, uoms, locations):
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    station = resource(admin)
    draft = route(admin, finished, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    admin.put(f"/route/resources/{station['id']}", json={key: ('24' if key == 'hourly_rate' else station[key]) for key in
        ('code', 'name', 'daily_minutes', 'hourly_rate', 'active', 'version')})
    execution = admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']})
    assert execution['operations'][0]['hourly_rate'] == '12.000000'
    assert admin.get(f"/route/revisions/{published['id']}")['operations'][0]['hourly_rate'] == '12.000000'
    from app.kernel.db import engine
    for statement in ('UPDATE route_execution SET snapshot=\'{}\' WHERE order_id=:id', 'DELETE FROM route_execution WHERE order_id=:id'):
        with pytest.raises(Exception), engine().begin() as conn:
            conn.execute(text(statement), {'id': order['id']})


def test_route_rejects_invalid_resources_and_product_mismatch(admin, uoms, locations):
    admin.post('/route/resources', json={'code': 'INVALID', 'name': 'No capacity', 'daily_minutes': 'NaN'}, expect=422)
    item, station = product(admin, uoms), resource(admin)
    admin.post('/route/revisions', json={'code': 'BAD', 'product_id': item['id'], 'operations': [
        {'key': 'same', 'name': 'One', 'resource_id': station['id']}, {'key': 'same', 'name': 'Two', 'resource_id': station['id']}]}, expect=422)
    draft = route(admin, item, station)
    published = admin.post(f"/route/revisions/{draft['id']}/submit", json={'version': draft['version']})
    finished, raw, bom, order = setup(admin, uoms, locations['MAIN'])
    admin.post(f"/route/executions/{order['id']}/bind", json={'revision_id': published['id'], 'order_version': order['version']}, expect=422)
