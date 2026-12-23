from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_master import owner, uoms


def source(api):
    suffix = uuid.uuid4().hex[:12]
    return api.post('/connect/sources', json={'code': 'SRC-' + suffix, 'name': 'Authorized document gateway',
        'source_system': 'gateway-' + suffix, 'source_org_id': 'org-1', 'reason': 'Authorize test source organization'})


def message(binding, *, document=None, revision='A', sequence=1, event_type='create'):
    return {'source_system': binding['source_system'], 'source_org_id': binding['source_org_id'],
        'source_document_id': document or uuid.uuid4().hex, 'source_revision': revision,
        'document_sequence': sequence, 'event_type': event_type, 'schema_version': '1.0', 'document_type': 'bom',
        'changed_at': '2026-12-11T12:00:00+00:00', 'event_id': uuid.uuid4().hex, 'trace_id': uuid.uuid4().hex,
        'header': {'name': 'Exact assembly', 'qty': '1.000001'},
        'lines': [{'id': 'line-1', 'product_code': 'PART-A', 'qty': '0.100001'}],
        'attachment_refs': [{'id': 'file-1', 'name': 'source.pdf'}]}


def receive(api, binding, body, **kwargs):
    return api.post(f"/connect/sources/{binding['id']}/receive", json=body, **kwargs)


def test_connect_receipt_is_durable_and_transport_replay_preserves_exact_payload(admin):
    from app.kernel.db import engine
    binding = source(admin)
    body = message(binding)
    original = receive(admin, binding, body)
    replay = deepcopy(body)
    replay.update(trace_id=uuid.uuid4().hex, event_id=uuid.uuid4().hex)
    assert receive(admin, binding, replay)['id'] == original['id']
    with engine().connect() as conn:
        stored = conn.execute(text('SELECT payload, payload_hash FROM con_inbox WHERE id=:id'), {'id': original['id']}).one()
    assert stored.payload['lines'][0]['qty'] == '0.100001' and len(stored.payload_hash) == 64
    assert original['status'] == 'received' and 'payload' not in original
    payload = admin.get(f"/connect/inbox/{original['id']}/payload")
    assert payload['payload']['header']['qty'] == '1.000001'
    assert payload['attachments'][0]['original_available'] is False


def test_connect_same_revision_content_conflict_is_retained_without_overwriting_source(admin):
    binding = source(admin)
    body = message(binding)
    receipt = receive(admin, binding, body)
    changed = deepcopy(body)
    changed['lines'][0]['qty'] = '0.100002'
    failure = receive(admin, binding, changed, expect=409)
    assert failure['error']['code'] == 'connect_content_conflict'
    assert receive(admin, binding, changed, expect=409)['error']['code'] == 'connect_content_conflict'
    current = admin.get(f"/connect/inbox/{receipt['id']}")
    assert current['has_conflict'] is True and current['conflict_count'] == 1
    assert admin.get(f"/connect/inbox/{receipt['id']}/payload")['payload']['lines'][0]['qty'] == '0.100001'


def test_connect_sequence_order_not_machine_time_controls_late_versions(admin):
    binding = source(admin)
    newest = message(binding, revision='new', sequence=3)
    current = receive(admin, binding, newest)
    older = message(binding, document=newest['source_document_id'], revision='old', sequence=2)
    older['changed_at'] = '2027-01-01T12:00:00+00:00'
    late = receive(admin, binding, older)
    assert late['superseded'] is True and late['latest_sequence'] == 3
    assert admin.get(f"/connect/inbox/{current['id']}")['superseded'] is False
    collision = message(binding, document=newest['source_document_id'], revision='different', sequence=3)
    assert receive(admin, binding, collision, expect=409)['error']['code'] == 'connect_sequence_conflict'


@pytest.mark.parametrize('event_type', ['withdraw', 'delete'])
def test_connect_withdrawal_is_retained_as_evidence_not_a_business_delete(admin, event_type):
    binding = source(admin)
    initial = message(binding)
    original = receive(admin, binding, initial)
    withdrawal = message(binding, document=initial['source_document_id'], revision='withdrawn', sequence=2, event_type=event_type)
    withdrawal['header'], withdrawal['lines'] = {}, []
    received = receive(admin, binding, withdrawal)
    assert received['status'] == 'withdrawn'
    assert admin.get(f"/connect/inbox/{original['id']}")['superseded'] is True
    assert admin.get(f"/connect/inbox/{original['id']}/payload")['payload']['header']['qty'] == '1.000001'


def test_connect_source_binding_pause_and_versions_are_authoritative(admin):
    binding = source(admin)
    body = message(binding)
    forged = {**body, 'source_org_id': 'other-org'}
    assert receive(admin, binding, forged, expect=422)['error']['code'] == 'connect_source_binding'
    paused = admin.post(f"/connect/sources/{binding['id']}/pause", json={'version': binding['version'], 'reason': 'Suspend delivery'})
    assert receive(admin, binding, body, expect=409)['error']['code'] == 'connect_source_paused'
    admin.post(f"/connect/sources/{binding['id']}/resume", json={'version': binding['version'], 'reason': 'Stale resume'}, expect=409)
    admin.post(f"/connect/sources/{binding['id']}/resume", json={'version': paused['version'], 'reason': 'Authorized recovery'})
    assert receive(admin, binding, body)['status'] == 'received'


def test_connect_sensitive_payload_and_receive_permissions_are_separate(admin, make_user):
    from tests.conftest import Api, USER_PASSWORD
    binding = source(admin)
    doc = receive(admin, binding, message(binding))
    role = admin.post('/core/roles', json={'code': 'cr_' + uuid.uuid4().hex[:12], 'name': {'en': 'Inbox metadata reader'},
        'permissions': ['connect.read'], 'scope': 'all', 'active': True, 'reason': 'Metadata access only'})
    login = 'cr_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Inbox reader', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Restricted inbox access'})
    reader = Api(admin.client.app).login(login, USER_PASSWORD)
    assert reader.get(f"/connect/inbox/{doc['id']}")['id'] == doc['id']
    reader.get(f"/connect/inbox/{doc['id']}/payload", expect=403)
    receive(reader, binding, message(binding), expect=403)
    outsider = make_user('sales')
    outsider.get('/connect/inbox', expect=403)


def test_connect_own_source_scope_cannot_be_bypassed_by_replay(admin):
    from tests.conftest import Api, USER_PASSWORD
    binding = source(admin)
    body = message(binding)
    doc = receive(admin, binding, body)
    role = admin.post('/core/roles', json={'code': 'cs_' + uuid.uuid4().hex[:12], 'name': {'en': 'Own source operator'},
        'permissions': ['connect.read', 'connect.receive', 'connect.payload'], 'scope': 'own', 'active': True,
        'reason': 'Own source scope'})
    login = 'cs_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Source operator', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Own source access'})
    reader = Api(admin.client.app).login(login, USER_PASSWORD)
    receive(reader, binding, body, expect=404)
    reader.get(f"/connect/inbox/{doc['id']}", expect=404)
    assert reader.get('/connect/inbox')['items'] == []


def test_connect_concurrent_duplicate_delivery_creates_one_persistent_receipt(admin):
    from tests.conftest import Api, ADMIN_PASSWORD
    binding = source(admin)
    body = message(binding)
    clients = [Api(admin.client.app).login('admin', ADMIN_PASSWORD) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda api: receive(api, binding, body), clients))
    assert results[0]['id'] == results[1]['id']
    assert len(admin.get('/connect/inbox', params={'source_id': binding['id']})['items']) == 1


@pytest.mark.parametrize('change', [
    {'schema_version': 'unknown'}, {'changed_at': '2026-12-11T12:00:00'}, {'document_sequence': 0},
    {'lines': [{'id': 'line-1', 'qty': 0.1}]}, {'lines': [{'id': 'same'}, {'id': 'same'}]},
])
def test_connect_invalid_messages_never_receive_a_success_ack(admin, change):
    binding = source(admin)
    receive(admin, binding, {**message(binding), **change}, expect=422)
    assert admin.get('/connect/inbox', params={'source_id': binding['id']})['items'] == []


def test_connect_commit_failure_never_returns_a_successful_receipt(admin, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session
    binding = source(admin)
    client = TestClient(admin.client.app, headers={'X-ERP-Client': 'web'}, raise_server_exceptions=False)
    client.cookies.update(admin.client.cookies)

    def fail_commit(self):
        raise RuntimeError('Simulated receipt persistence failure')

    monkeypatch.setattr(Session, 'commit', fail_commit)
    response = client.post(f"/api/v1/connect/sources/{binding['id']}/receive", json=message(binding))
    assert response.status_code == 500
    monkeypatch.undo()
    assert admin.get('/connect/inbox', params={'source_id': binding['id']})['items'] == []


def mapping(binding, target='bom', **values):
    return {'version': binding['version'], 'target': target, 'reason': 'Reviewed complete source mapping',
        'header': {key: {'value': value} for key, value in values.items()},
        'lines': [{'source_line_id': 'line-1', 'fields': {'product_id': {'value': values.get('material_id')},
            'qty': {'source': 'qty'}}}]}


def test_connect_mapping_validation_and_import_create_one_real_bom_draft(admin, uoms):
    from tests.test_master import product
    from decimal import Decimal
    finished, component = product(admin, uoms, kind='finished'), product(admin, uoms)
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    code = 'IMPORT-' + uuid.uuid4().hex[:10]
    body = mapping(receipt, code=code, product_id=finished['id'], base_qty='1.000001', uom_id=finished['uom_id'])
    body['lines'][0]['fields']['product_id'] = {'value': component['id']}
    mapped = admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=body)
    assert mapped['status'] == 'mapped'
    validated = admin.post(f"/connect/inbox/{receipt['id']}/validate", json={'version': mapped['version']})
    assert validated['status'] == 'validated' and validated['validation_errors'] == []
    assert admin.get('/bom', params={'q': code})['items'] == []
    imported = admin.post(f"/connect/inbox/{receipt['id']}/import", json={'version': validated['version']})
    repeated = admin.post(f"/connect/inbox/{receipt['id']}/import", json={'version': validated['version']})
    assert repeated['target_id'] == imported['target_id']
    doc = admin.get(f"/bom/revisions/{imported['target_id']}")
    assert doc['status'] == 'draft' and Decimal(doc['lines'][0]['qty']) == Decimal('0.100001')
    assert doc['lines'][0]['key'] != 'line-1'
    assert len(admin.get('/bom', params={'q': code})['items']) == 1
    assert admin.get(f"/connect/inbox/{receipt['id']}/payload")['payload']['lines'][0]['id'] == 'line-1'
    admin.post(f"/connect/inbox/{receipt['id']}/mapping", json={**body, 'version': imported['version']}, expect=409)


def test_connect_invalid_target_mapping_retains_localized_error_paths_and_no_business_draft(admin):
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    mapped = admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=mapping(receipt, code='Invalid import'))
    validation = admin.post(f"/connect/inbox/{receipt['id']}/validate", json={'version': mapped['version']})
    assert validation['status'] == 'failed'
    assert any(row['field'] == 'header.product_id' for row in validation['validation_errors'])
    admin.post(f"/connect/inbox/{receipt['id']}/import", json={'version': validation['version']}, expect=409)


@pytest.mark.parametrize('blocked', ['superseded', 'withdrawn', 'conflict'])
def test_connect_blocked_source_evidence_cannot_generate_business_drafts(admin, blocked):
    binding = source(admin)
    body = message(binding)
    receipt = receive(admin, binding, body)
    if blocked == 'conflict':
        changed = deepcopy(body)
        changed['lines'][0]['qty'] = '0.9'
        receive(admin, binding, changed, expect=409)
    else:
        receive(admin, binding, message(binding, document=body['source_document_id'], revision='B', sequence=2,
            event_type='withdraw' if blocked == 'withdrawn' else 'update'))
        if blocked == 'withdrawn':
            receipt = admin.get('/connect/inbox', params={'source_id': binding['id']})['items'][0]
    admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=mapping(receipt), expect=409)


def test_connect_mapping_requires_sensitive_payload_scope_and_explicit_transform_permission(admin):
    from tests.conftest import Api, USER_PASSWORD
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    role = admin.post('/core/roles', json={'code': 'cm_' + uuid.uuid4().hex[:12], 'name': {'en': 'Scoped mapper'},
        'permissions': ['connect.read', 'connect.transform', 'connect.payload'], 'scope': 'own', 'active': True,
        'reason': 'Do not expose another owner source'})
    login = 'cm_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Source mapper', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Own mapping access'})
    reader = Api(admin.client.app).login(login, USER_PASSWORD)
    reader.post(f"/connect/inbox/{receipt['id']}/mapping", json=mapping(receipt), expect=404)


def test_connect_boq_mapping_preserves_hierarchy_and_exact_costs_without_publishing(admin, uoms):
    binding = source(admin)
    body = message(binding)
    body['document_type'] = 'boq'
    body['lines'] = [{'id': 'section-1', 'name': 'Civil works'}, {'id': 'item-1', 'name': 'Concrete', 'qty': '0.100001'}]
    receipt = receive(admin, binding, body)
    code = 'BOQ-IMPORT-' + uuid.uuid4().hex[:10]
    rules = {'version': receipt['version'], 'target': 'boq', 'reason': 'Reviewed engineering scope',
        'header': {key: {'value': value} for key, value in {'code': code, 'title': 'Imported civil scope', 'project_ref': code,
            'direction': 'expense', 'currency_code': 'THB', 'tax_basis': 'exclusive'}.items()},
        'lines': [{'source_line_id': 'section-1', 'fields': {'kind': {'value': 'group'}, 'name': {'source': 'name'}}},
            {'source_line_id': 'item-1', 'fields': {'kind': {'value': 'item'}, 'name': {'source': 'name'},
                'parent_key': {'value': 'section-1'}, 'uom_id': {'value': uoms['pcs']},
                'qty': {'source': 'qty'}, 'budget_unit_price': {'value': '1.000001'}}}]}
    mapped = admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=rules)
    validated = admin.post(f"/connect/inbox/{receipt['id']}/validate", json={'version': mapped['version']})
    assert validated['status'] == 'validated' and validated['validation_errors'] == []
    assert admin.get('/boq', params={'q': code})['total'] == 0
    imported = admin.post(f"/connect/inbox/{receipt['id']}/import", json={'version': validated['version']})
    repeated = admin.post(f"/connect/inbox/{receipt['id']}/import", json={'version': validated['version']})
    assert repeated['target_id'] == imported['target_id'] and imported['target_route'] == f"/boq/revisions/{imported['target_id']}"
    doc = admin.get(imported['target_route'])
    assert doc['status'] == 'draft' and doc['effective_revision_id'] is None
    group, item = doc['lines']
    assert group['key'] != 'section-1' and item['key'] != 'item-1' and item['parent_key'] == group['key']
    assert item['qty'] == '0.100001' and item['budget_unit_price'] == '1.000001'
    assert admin.get('/boq', params={'q': code})['total'] == 1


def test_connect_conflict_investigation_keeps_metadata_separate_from_sensitive_attempts(admin):
    from tests.conftest import Api, USER_PASSWORD
    binding = source(admin)
    body = message(binding)
    receipt = receive(admin, binding, body)
    changed = deepcopy(body)
    changed['lines'][0]['qty'] = '0.100002'
    receive(admin, binding, changed, expect=409)
    conflicts = admin.get(f"/connect/inbox/{receipt['id']}/conflicts")
    assert conflicts['total'] == 1 and 'payload' not in conflicts['items'][0]
    attempt = conflicts['items'][0]
    details = admin.get(f"/connect/inbox/{receipt['id']}/conflicts/{attempt['id']}/payload")
    assert details['payload']['lines'][0]['qty'] == '0.100002'
    role = admin.post('/core/roles', json={'code': 'ci_' + uuid.uuid4().hex[:12], 'name': {'en': 'Conflict metadata reader'},
        'permissions': ['connect.read'], 'scope': 'all', 'active': True, 'reason': 'Sensitive attempted content stays private'})
    login = 'ci_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Conflict metadata reader', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Read-only investigation'})
    reader = Api(admin.client.app).login(login, USER_PASSWORD)
    assert reader.get(f"/connect/inbox/{receipt['id']}/conflicts")['items'][0]['id'] == attempt['id']
    reader.get(f"/connect/inbox/{receipt['id']}/conflicts/{attempt['id']}/payload", expect=403)
    other = receive(admin, binding, message(binding))
    admin.get(f"/connect/inbox/{other['id']}/conflicts/{attempt['id']}/payload", expect=404)


def test_connect_ordered_version_history_and_statistics_preserve_original_evidence(admin):
    binding = source(admin)
    body = message(binding)
    first = receive(admin, binding, body)
    newest = receive(admin, binding, message(binding, document=body['source_document_id'], revision='C', sequence=3, event_type='withdraw'))
    receive(admin, binding, message(binding, document=body['source_document_id'], revision='B', sequence=2))
    changed = deepcopy(body)
    changed['lines'][0]['qty'] = '0.100002'
    receive(admin, binding, changed, expect=409)
    history = admin.get(f"/connect/inbox/{first['id']}/versions")
    assert [row['document_sequence'] for row in history['items']] == [3, 2, 1]
    assert history['items'][0]['id'] == newest['id'] and history['total'] == 3
    assert all('payload' not in row for row in history['items'])
    stats = admin.get('/connect/stats', params={'source_id': binding['id']})
    assert stats['total'] == 3 and stats['superseded'] == 2 and stats['conflicting'] == 1
    assert stats['statuses'] == {'received': 2, 'withdrawn': 1}


@pytest.mark.parametrize('action', ['validate', 'import'])
def test_connect_cached_transform_rechecks_revoked_target_permission(admin, uoms, action):
    from tests.conftest import Api, USER_PASSWORD
    from tests.test_master import product
    finished, component = product(admin, uoms, kind='finished'), product(admin, uoms)
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    body = mapping(receipt, code='REPLAY-' + uuid.uuid4().hex[:10], product_id=finished['id'], base_qty='1', uom_id=finished['uom_id'])
    body['lines'][0]['fields']['product_id'] = {'value': component['id']}
    mapped = admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=body)
    role = admin.post('/core/roles', json={'code': 'cp_' + uuid.uuid4().hex[:12], 'name': {'en': 'Draft mapper'},
        'permissions': ['connect.read', 'connect.payload', 'connect.transform', 'bom.read', 'bom.write'],
        'scope': 'all', 'active': True, 'reason': 'Reviewed draft access'})
    login = 'cp_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Draft mapper', 'password': USER_PASSWORD,
        'role_ids': [role['id']], 'reason': 'Draft access test'})
    mapper = Api(admin.client.app).login(login, USER_PASSWORD)
    key = uuid.uuid4().hex
    validated = mapper.post(f"/connect/inbox/{receipt['id']}/validate", json={'version': mapped['version']}, key=key if action == 'validate' else None)
    request = {'version': mapped['version'] if action == 'validate' else validated['version']}
    path = f"/connect/inbox/{receipt['id']}/{action}"
    if action == 'import':
        mapper.post(path, json=request, key=key)
    admin.put(f"/core/roles/{role['id']}", json={**{name: role[name] for name in ('name', 'active', 'scope', 'version')},
        'permissions': [perm for perm in role['permissions'] if perm != 'bom.write'], 'reason': 'Revoke target draft access'})
    mapper.post(path, json=request, expect=403)
    mapper.post(path, json=request, key=key, expect=403)


def test_connect_cached_import_rechecks_current_target_scope(admin, uoms):
    from app.kernel.db import engine
    from tests.conftest import Api, USER_PASSWORD
    from tests.test_master import product
    finished, component = product(admin, uoms, kind='finished'), product(admin, uoms)
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    body = mapping(receipt, code='SCOPE-' + uuid.uuid4().hex[:10], product_id=finished['id'], base_qty='1', uom_id=finished['uom_id'])
    body['lines'][0]['fields']['product_id'] = {'value': component['id']}
    mapped = admin.post(f"/connect/inbox/{receipt['id']}/mapping", json=body)
    roles = [admin.post('/core/roles', json={'code': 'ct_' + uuid.uuid4().hex[:12], 'name': {'en': 'Target scope test'},
        'permissions': perms, 'scope': 'all', 'active': True, 'reason': 'Separate inbox and draft scope'})
        for perms in (['connect.read', 'connect.payload', 'connect.transform'], ['bom.read', 'bom.write'])]
    login = 'ct_' + uuid.uuid4().hex[:12]
    admin.post('/core/users', json={'login': login, 'name': 'Scoped mapper', 'password': USER_PASSWORD,
        'role_ids': [role['id'] for role in roles], 'reason': 'Scope replay test'})
    mapper = Api(admin.client.app).login(login, USER_PASSWORD)
    validated = mapper.post(f"/connect/inbox/{receipt['id']}/validate", json={'version': mapped['version']})
    path, request, key = f"/connect/inbox/{receipt['id']}/import", {'version': validated['version']}, uuid.uuid4().hex
    imported = mapper.post(path, json=request, key=key)
    owner_id = admin.get('/auth/me')['user']['id']
    with engine().begin() as conn:
        conn.execute(text('UPDATE bom_revision SET owner_id=:owner WHERE id=:id'), {'owner': owner_id, 'id': imported['target_id']})
    role = roles[1]
    admin.put(f"/core/roles/{role['id']}", json={**{name: role[name] for name in ('name', 'active', 'permissions', 'version')},
        'scope': 'own', 'reason': 'Restrict current draft scope'})
    mapper.post(path, json=request, expect=404)
    mapper.post(path, json=request, key=key, expect=404)


@pytest.mark.parametrize('parent', [{}, []])
def test_connect_boq_parent_mapping_rejects_structured_identity_without_server_error(admin, parent):
    from fastapi.testclient import TestClient
    binding = source(admin)
    receipt = receive(admin, binding, message(binding))
    body = mapping(receipt, target='boq', code='BAD-PARENT', title='Invalid parent', project_ref='SITE')
    body['lines'][0]['fields'] = {'kind': {'value': 'item'}, 'name': {'value': 'Concrete'}, 'parent_key': {'value': parent}}
    client = TestClient(admin.client.app, headers={'X-ERP-Client': 'web'}, raise_server_exceptions=False)
    client.cookies.update(admin.client.cookies)
    response = client.post(f"/api/v1/connect/inbox/{receipt['id']}/mapping", json=body)
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'connect_mapping_parent'
    assert admin.get(f"/connect/inbox/{receipt['id']}")['status'] == 'received'


def test_connect_persistent_source_snapshot_is_sql_immutable(admin):
    from app.kernel.db import engine
    binding = source(admin)
    doc = receive(admin, binding, message(binding))
    with pytest.raises(DBAPIError, match='Received source evidence is immutable'), engine().begin() as conn:
        conn.execute(text("UPDATE con_inbox SET payload='{}' WHERE id=:id"), {'id': doc['id']})
    with pytest.raises(DBAPIError, match='Received source evidence is immutable'), engine().begin() as conn:
        conn.execute(text('DELETE FROM con_inbox WHERE id=:id'), {'id': doc['id']})
