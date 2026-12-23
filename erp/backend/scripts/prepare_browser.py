import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('ERP_DB_NAME', 'aibaba_erp_test')
os.environ.setdefault('ERP_MODULES', 'CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON')
os.environ.setdefault('ERP_COOKIE_SECURE', 'false')
os.environ.setdefault('ERP_RUN_DISPATCHER', 'false')
os.environ.setdefault('ERP_DATA_DIR', str(ROOT / 'tests' / '.data'))

from tests.conftest import ADMIN_PASSWORD, Api
from app.kernel.db import engine
from app.main import create_app

if engine().url.database != 'aibaba_erp_test':
    raise RuntimeError('Browser fixtures are restricted to the test database')

app = create_app()
admin = Api(app).login('admin', ADMIN_PASSWORD)
roles = {row['code']: row['id'] for row in admin.get('/core/roles')['items']}
login = 'browser_' + secrets.token_hex(6)
initial = secrets.token_urlsafe(18) + 'Aa1!'
password = secrets.token_urlsafe(18) + 'Aa1!'
admin.post('/core/users', json={'login': login, 'name': 'Browser acceptance test', 'password': initial,
    'role_ids': [roles['sysadmin']],
    'reason': 'Isolated browser acceptance fixture'})
user = Api(app).login(login, initial)
user.post('/auth/password', json={'current_password': initial, 'new_password': password})
user.patch('/auth/preferences', json={'language': 'zh', 'theme': 'light'})
path = ROOT / 'tests' / '.data' / 'browser-account.json'
path.write_text(json.dumps({'login': login, 'password': password}), encoding='utf-8')
print('Isolated browser account prepared; credentials were not printed.')
