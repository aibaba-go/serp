import os
import uuid

os.environ.setdefault('ERP_DB_NAME', 'aibaba_erp_test')
os.environ.setdefault('ERP_MODULES', 'CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON')
os.environ.setdefault('ERP_RUN_DISPATCHER', 'false')
os.environ.setdefault('ERP_COOKIE_SECURE', 'false')
os.environ.setdefault('ERP_BOOTSTRAP_ADMIN_PASSWORD', 'AdminPass2026x')
os.environ.setdefault('ERP_DATA_DIR', os.path.join(os.path.dirname(__file__), '.data'))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.kernel.db import engine

ADMIN_PASSWORD = os.environ['ERP_BOOTSTRAP_ADMIN_PASSWORD']
USER_PASSWORD = 'UserPass2026x'


def _reset_schema():
    target = engine()
    if target.url.database != 'aibaba_erp_test':
        raise RuntimeError('Schema reset is restricted to the aibaba_erp_test test database')
    with target.begin() as conn:
        if conn.execute(text('SELECT current_database()')).scalar_one() != 'aibaba_erp_test':
            raise RuntimeError('Connected database is not the expected test database')
        conn.execute(text('DROP SCHEMA public CASCADE'))
        conn.execute(text('CREATE SCHEMA public'))


@pytest.fixture(scope='session')
def app():
    _reset_schema()
    from app.main import create_app
    return create_app()


class Api:
    def __init__(self, app):
        self.client = TestClient(app, headers={'X-ERP-Client': 'web'})

    def login(self, login, password):
        r = self.client.post('/api/v1/auth/login', json={'login': login, 'password': password})
        assert r.status_code == 200, r.text
        return self

    def _call(self, method, path, expect, **kw):
        key = kw.pop('key', None)
        headers = kw.pop('headers', {})
        if key:
            headers['Idempotency-Key'] = key
        r = self.client.request(method, '/api/v1' + path, headers=headers, **kw)
        if expect is not None:
            assert r.status_code == expect, f'{method} {path} -> {r.status_code}: {r.text}'
        return r.json() if r.headers.get('content-type', '').startswith('application/json') else r

    def get(self, path, expect=200, **kw):
        return self._call('GET', path, expect, **kw)

    def post(self, path, expect=200, **kw):
        return self._call('POST', path, expect, **kw)

    def put(self, path, expect=200, **kw):
        return self._call('PUT', path, expect, **kw)

    def patch(self, path, expect=200, **kw):
        return self._call('PATCH', path, expect, **kw)


@pytest.fixture(scope='session')
def admin(app):
    return Api(app).login('admin', ADMIN_PASSWORD)


@pytest.fixture(scope='session')
def role_ids(admin):
    return {r['code']: r['id'] for r in admin.get('/core/roles')['items']}


@pytest.fixture(scope='session')
def make_user(app, admin, role_ids):
    def make(*roles, department_id=None):
        login = 'u' + uuid.uuid4().hex[:10]
        admin.post('/core/users', json={'login': login, 'name': login, 'role_ids': [role_ids[r] for r in roles], 'password': USER_PASSWORD,
                                        'department_id': department_id, 'reason': 'test'})
        return Api(app).login(login, USER_PASSWORD)
    return make
