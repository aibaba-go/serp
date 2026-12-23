import pytest

from app.kernel.plugin import PluginError, Registry, satisfies


def test_login_and_me(admin):
    me = admin.get('/auth/me')
    assert me['user']['login'] == 'admin'
    assert me['user']['roles'] == ['sysadmin']
    assert {'system.admin', 'bom.publish', 'plan.run', 'plan.convert', 'field.cost', 'data.export'} <= set(me['permissions'])
    assert set(me['scopes'].values()) == {'all'}
    assert {'bom', 'plan', 'products', 'purchase', 'analytics'} <= {app['id'] for app in me['apps']}
    for path in ('/bom', '/plan/runs', '/master/products', '/analytics/overview'):
        admin.get(path)


def test_plugin_install_refreshes_only_sysadmin_and_audits_once(admin, monkeypatch):
    from sqlalchemy import select
    from app.kernel.db import new_session
    from app.kernel.models import Audit
    from app.kernel.plugin import PermissionDef, registry

    before = {role['code']: role for role in admin.get('/core/roles')['items']}
    try:
        with monkeypatch.context() as patch:
            patch.setitem(registry.permissions, 'newplugin.read', PermissionDef('newplugin.read', {'en': 'New plugin'}))
            registry.install()
            after = {role['code']: role for role in admin.get('/core/roles')['items']}
            assert 'newplugin.read' in after['sysadmin']['permissions']
            assert after['sysadmin']['scope'] == 'all'
            assert after['sysadmin']['version'] == before['sysadmin']['version'] + 1
            for code in before.keys() - {'sysadmin'}:
                assert after[code] == before[code]
            with new_session() as db:
                entries = list(db.execute(select(Audit).where(Audit.action == 'role.sync_sysadmin').order_by(Audit.id)).scalars())
                assert entries[-1].category == 'authorization'
                assert 'newplugin.read' in entries[-1].detail['after']['permissions']
                audit_ids = [entry.id for entry in entries]
            registry.install()
            assert admin.get('/core/roles')['items'] == list(after.values())
            with new_session() as db:
                assert list(db.execute(select(Audit.id).where(Audit.action == 'role.sync_sysadmin').order_by(Audit.id)).scalars()) == audit_ids
    finally:
        registry.install()


@pytest.mark.parametrize('change', ['permissions', 'scope'])
def test_sysadmin_role_cannot_lose_full_access(admin, change):
    from sqlalchemy import update
    from app.kernel.db import new_session
    from app.kernel.models import Role

    role = next(role for role in admin.get('/core/roles')['items'] if role['code'] == 'sysadmin')
    body = {key: role[key] for key in ('name', 'scope', 'permissions', 'active', 'version')}
    body['reason'] = 'Try narrowing administrator access'
    if change == 'permissions':
        body['permissions'] = [permission for permission in role['permissions'] if permission != 'system.ops']
    else:
        body['scope'] = 'own'
    try:
        result = admin.put(f"/core/roles/{role['id']}", json=body, expect=422)
        assert result['error']['code'] == 'sysadmin_full_access'
        current = next(row for row in admin.get('/core/roles')['items'] if row['id'] == role['id'])
        assert current == role
    finally:
        with new_session() as db:
            db.execute(update(Role).where(Role.id == role['id']).values(permissions=role['permissions'], scope=role['scope'], version=role['version']))
            db.commit()


def test_new_accounts_and_company_default_to_chinese(admin, make_user):
    assert admin.get('/core/settings')['values']['company.default_language'] == 'zh'
    assert make_user('sales').get('/auth/me')['user']['language'] == 'zh'


def test_unauthenticated_and_csrf(app):
    from fastapi.testclient import TestClient
    anon = TestClient(app)
    assert anon.get('/api/v1/auth/me').status_code == 401
    assert anon.post('/api/v1/auth/login', json={'login': 'admin', 'password': 'x'}).status_code == 403


def test_wrong_password_is_generic(app):
    from fastapi.testclient import TestClient
    anon = TestClient(app, headers={'X-ERP-Client': 'web'})
    r = anon.post('/api/v1/auth/login', json={'login': 'nobody', 'password': 'x'})
    assert r.status_code == 401 and r.json()['error']['code'] == 'unauthenticated'


@pytest.mark.parametrize('value', ['NaN', '-1', '101', 'not-a-number', None, True])
def test_price_tolerance_setting_rejects_invalid_numbers(admin, value):
    admin.put('/core/settings', expect=422, json={'values': {'settle.price_tolerance_pct': value}, 'reason': 'Invalid tolerance'})


def test_version_spec():
    assert satisfies('1.2.0', '>=1.0,<2.0')
    assert not satisfies('2.0.0', '>=1.0,<2.0')


def _fake_module(monkeypatch, module_id, **kw):
    import sys
    import types
    from app.kernel.plugin import Manifest
    mod = types.ModuleType(f'app.modules.{module_id.lower()}.manifest')
    mod.MANIFEST = Manifest(id=module_id, version='1.0.0', name={}, description={}, **kw)
    monkeypatch.setitem(sys.modules, mod.__name__, mod)


def test_missing_dependency_blocks(monkeypatch):
    _fake_module(monkeypatch, 'ZZPLUG', requires={'ZZBASE': '>=1.0'})
    with pytest.raises(PluginError, match='requires ZZBASE'):
        Registry().load(['ZZPLUG'])


def test_incompatible_version_blocks(monkeypatch):
    _fake_module(monkeypatch, 'ZZPLUG', requires={'MASTER': '>=2.0'})
    with pytest.raises(PluginError, match='requires MASTER >=2.0'):
        Registry().load(['MASTER', 'ZZPLUG'])


def test_dependency_cycle_blocks(monkeypatch):
    _fake_module(monkeypatch, 'ZZA', requires={'ZZB': '>=1.0'})
    _fake_module(monkeypatch, 'ZZB', requires={'ZZA': '>=1.0'})
    with pytest.raises(PluginError, match='cycle'):
        Registry().load(['ZZA', 'ZZB'])
