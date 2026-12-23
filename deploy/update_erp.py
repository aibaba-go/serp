import datetime as dt
import hashlib
import importlib.util
import inspect
from io import StringIO
import json
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
MODULES = 'CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON'
ENV = '/opt/mrp/config/api.env'
DOMAIN = 'mrp.antshop.work'
PACKAGES = ['annotated-types', 'anyio', 'click', 'fastapi', 'greenlet', 'h11', 'idna',
            'psycopg', 'psycopg-binary', 'pydantic', 'pydantic_core', 'pydantic-settings',
            'python-dotenv', 'python-multipart', 'sniffio', 'SQLAlchemy', 'starlette',
            'typing_extensions', 'typing-inspection', 'tzdata', 'uvicorn']


def enable_modules(original):
    content = original.decode('utf-8')
    keys = re.findall(r'^\s*([A-Z_]+)\s*=', content, re.M)
    if len(keys) != len(set(keys)):
        raise RuntimeError('Duplicate deployment configuration keys')
    values = dotenv_values(stream=StringIO(content))
    expected = {'ERP_DB_NAME': 'aibaba_erp', 'ERP_DB_USER': 'aibaba_erp',
                'ERP_DB_HOST': '127.0.0.1', 'ERP_DB_PORT': '15432'}
    if any(values.get(key) != value for key, value in expected.items()) or not values.get('ERP_DB_PASSWORD'):
        raise RuntimeError('Dedicated live ERP database configuration required')
    if any(value is not None and ('\n' in value or '\r' in value) for value in values.values()):
        raise RuntimeError('Multiline deployment values are not supported')
    if 'ERP_MODULES' in values:
        content = re.sub(r'^\s*ERP_MODULES\s*=.*$', 'ERP_MODULES=' + MODULES, content, flags=re.M)
    else:
        content = content.rstrip('\n') + '\nERP_MODULES=' + MODULES + '\n'
    return content.encode('utf-8')


def release_files(root, secrets):
    files = {}
    excluded = {'tests', '.data', '.secrets', '.venv', 'node_modules', '__pycache__'}
    for folder, prefix, pattern in [('erp/frontend/dist', 'admin', '*'), ('erp/backend/app', 'api/app', '*.py')]:
        base = root / folder
        for path in base.rglob(pattern):
            if not path.is_file():
                continue
            name = path.relative_to(base)
            if any(part in excluded or part.startswith('.') for part in name.parts):
                continue
            if prefix == 'api/app' and len(name.parts) > 1 and name.parts[0] == 'modules' and name.parts[1] not in {module.lower() for module in MODULES.split(',')}:
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
                raise RuntimeError('Release symlinks are not allowed')
            files[prefix + '/' + name.as_posix()] = path.read_bytes()
    if b'<html lang="zh"' not in files.get('admin/index.html', b'') or any('api/app/modules/' + module + '/manifest.py' not in files for module in ('bom', 'plan', 'mfg', 'route', 'rfq', 'cost', 'boq', 'project', 'quality', 'connect', 'subcon')):
        raise RuntimeError('Chinese build and complete BOM/PLAN/MFG/ROUTE/RFQ/COST/BOQ/PROJECT/QUALITY/CONNECT/SUBCON sources required')
    if any(value and value.encode() in payload for payload in files.values() for value in secrets):
        raise RuntimeError('Credential detected in product release')
    return files


def rollback_versions(previous, current):
    expected = dict.fromkeys('CORE,MASTER,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON'.split(','), '1.0.0')
    expected.update(STOCK='1.1.0', PLAN='1.2.0', PROJECT='1.1.0')
    if not previous or set(previous) - set(expected) or any(
            key not in current or current[key] not in (value, expected[key]) for key, value in previous.items()):
        raise RuntimeError('Unexpected module versions; automatic metadata rollback halted')
    return {key: value for key, value in previous.items() if current[key] != value}


def validate_runtime(runtime):
    host = runtime['HostConfig']
    config = runtime['Config']
    env = dict(item.split('=', 1) for item in config['Env'] if '=' in item)
    expected = {'ERP_DB_NAME': 'aibaba_erp', 'ERP_DB_USER': 'aibaba_erp',
                'ERP_DB_HOST': '127.0.0.1', 'ERP_DB_PORT': '15432'}
    mounts = {item['Destination']: (item['Source'], item['RW']) for item in runtime['Mounts'] if item['Type'] == 'bind'}
    if (not runtime['State']['Running'] or host['NetworkMode'] != 'host' or not host['ReadonlyRootfs'] or
            config['User'] != '10001:10001' or host['RestartPolicy']['Name'] != 'unless-stopped' or
            'ALL' not in host['CapDrop'] or 'no-new-privileges' not in host['SecurityOpt'] or
            host['Tmpfs'].get('/tmp') != 'rw,noexec,nosuid,size=64m' or
            any(env.get(key) != value for key, value in expected.items()) or
            mounts != {'/app': ('/opt/mrp/api', False), '/data': ('/opt/mrp/data', True)}):
        raise RuntimeError('Unexpected live ERP runtime; update halted')


def deploy():
    spec = importlib.util.spec_from_file_location('publish_erp', ROOT / 'deploy/publish-erp.py')
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    client = publisher.connect()
    sftp = client.open_sftp()
    secrets = list(publisher.remote.secrets().values())
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stage = '/opt/mrp/.connect-stage-' + stamp
    backup = '/opt/mrp/backups/' + stamp + '-connect'
    candidate = 'mrp-api-check-' + stamp.lower()
    previous = 'mrp-api-previous-' + stamp.lower()
    failed = 'mrp-api-failed-' + stamp.lower()
    locked = candidate_started = old_stopped = old_renamed = env_changed = False
    api_moved = admin_moved = api_installed = admin_installed = new_started = migrations_started = False

    def run(command, timeout=120):
        _, stdout, stderr = client.exec_command(command, timeout=timeout)
        out, err = stdout.read().decode(errors='replace'), stderr.read().decode(errors='replace')
        code = stdout.channel.recv_exit_status()
        if code:
            for value in secrets:
                out, err = out.replace(value, '<redacted>'), err.replace(value, '<redacted>')
            raise RuntimeError(f'Remote operation failed ({code}): {out[-2000:]} {err[-2000:]}')
        return out

    def read(path):
        with sftp.open(path, 'rb') as stream:
            return stream.read()

    def write(path, payload, mode=0o644):
        with sftp.open(path, 'wb') as stream:
            stream.write(payload)
        sftp.chmod(path, mode)
        if hashlib.sha256(read(path)).digest() != hashlib.sha256(payload).digest():
            raise RuntimeError('Upload checksum mismatch')

    def container(name, api, env, image, port=8001, dispatcher=True):
        command = (f'docker run -d --name {name} --restart ' + ('unless-stopped' if dispatcher else 'no') +
                   ' --network host --read-only --cap-drop ALL --security-opt no-new-privileges '
                   '--tmpfs /tmp:rw,noexec,nosuid,size=64m --log-opt max-size=10m --log-opt max-file=3 '
                   f'--env-file {env} --volume {api}:/app:ro --volume /opt/mrp/data:/data:rw ')
        if not dispatcher:
            command += '-e ERP_RUN_DISPATCHER=false '
        command += shlex.quote(image)
        if port != 8001:
            command += (f' python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port {port} '
                        '--proxy-headers --forwarded-allow-ips 127.0.0.1')
        return run(command)

    def healthy(port):
        script = f'''import json, time, urllib.request, urllib.error
for attempt in range(30):
    try:
        with urllib.request.urlopen('http://127.0.0.1:{port}/api/openapi.json', timeout=2) as response:
            paths = json.load(response)['paths']
        assert all(path in paths for path in ('/api/v1/bom', '/api/v1/bom/activity', '/api/v1/bom/activity/export', '/api/v1/plan/runs', '/api/v1/mfg/orders', '/api/v1/route/revisions', '/api/v1/route/executions', '/api/v1/rfq/packages', '/api/v1/cost/objects', '/api/v1/cost/from-bom', '/api/v1/boq', '/api/v1/boq/revisions/{{ident}}', '/api/v1/project/projects', '/api/v1/project/measurements/{{ident}}/approve', '/api/v1/quality/standards', '/api/v1/quality/inspections', '/api/v1/quality/dispositions/{{ident}}/submit', '/api/v1/connect/sources', '/api/v1/connect/inbox', '/api/v1/connect/inbox/{{ident}}/mapping', '/api/v1/connect/inbox/{{ident}}/import', '/api/v1/connect/stats', '/api/v1/subcon/tasks', '/api/v1/subcon/tasks/{{ident}}/receive', '/api/v1/cost/objects/{{ident}}/import-subcontract', '/api/v1/auth/me'))
        for path in ('/api/v1/auth/me', '/api/v1/bom', '/api/v1/bom/activity', '/api/v1/bom/activity/export', '/api/v1/plan/runs', '/api/v1/mfg/orders', '/api/v1/route/revisions', '/api/v1/route/executions', '/api/v1/rfq/packages', '/api/v1/cost/objects', '/api/v1/boq', '/api/v1/project/projects', '/api/v1/quality/standards', '/api/v1/quality/inspections', '/api/v1/connect/sources', '/api/v1/connect/inbox', '/api/v1/connect/stats', '/api/v1/subcon/tasks'):
            try:
                urllib.request.urlopen('http://127.0.0.1:{port}' + path, timeout=2)
            except urllib.error.HTTPError as error:
                assert error.code == 401
            else:
                raise RuntimeError('Anonymous business access allowed')
        break
    except (urllib.error.URLError, TimeoutError):
        if attempt == 29:
            raise
        time.sleep(1)
'''
        run("python3 - <<'PY'\n" + script + '\nPY', timeout=90)

    def db_check(name):
        script = '''import json
from sqlalchemy import text
from app.kernel.db import engine
from app.kernel.plugin import registry
from app.kernel.config import get_settings
assert get_settings().db_name == 'aibaba_erp'
registry.load(get_settings().module_ids)
assert set(registry.ids) == set('CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON'.split(','))
with engine().connect() as conn:
    assert conn.execute(text('SELECT current_database()')).scalar_one() == 'aibaba_erp'
    assert conn.execute(text('SELECT count(*) FROM core_user')).scalar_one() > 0
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='BOM' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='BOM'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('bom_identity','bom_revision','bom_line')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('bom_revision_history','bom_line_history')")).scalar_one() == 2
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='STOCK' AND state='installed' AND version='1.1.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='STOCK'")).scalar_one() == 5
    assert conn.execute(text("SELECT count(*) FROM stk_location WHERE code='PRODUCTION' AND kind='production' AND active")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='PLAN' AND state='installed' AND version='1.2.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='PLAN'")).scalar_one() == 5
    assert conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='plan_run' AND column_name='include_project' AND is_nullable='NO' AND data_type='boolean'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('plan_demand','plan_policy','plan_run','plan_suggestion')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname='plan_run_history'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='MFG' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='MFG'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('mfg_order','mfg_material','mfg_movement','mfg_receipt','mfg_allocation')")).scalar_one() == 5
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname LIKE 'mfg_%'")).scalar_one() == 5
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='ROUTE' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='ROUTE'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('route_resource','route_revision','route_execution','route_report')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('route_revision_history','route_execution_history','route_report_history')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='RFQ' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='RFQ'")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('rfq_package','rfq_quote','rfq_award','rfq_estimate')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('rfq_scope_history','rfq_quote_history','rfq_award_history','rfq_estimate_history')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='COST' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='COST'")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname='uq_cost_subcontract_source'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('cost_object','cost_snapshot','cost_fact','cost_forecast')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('cost_object_history','cost_snapshot_history','cost_fact_history','cost_forecast_history')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='BOQ' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='BOQ'")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('boq_identity','boq_revision','boq_scope_use')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('boq_identity_history','boq_revision_history','boq_scope_use_history')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='PROJECT' AND state='installed' AND version='1.1.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='PROJECT'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('project_agreement','project_measurement')")).scalar_one() == 2
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('project_agreement_history','project_measurement_history')")).scalar_one() == 2
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='QUALITY' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='QUALITY'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('qlt_standard','qlt_inspection','qlt_disposition')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('qlt_standard_history','qlt_inspection_history','qlt_disposition_history')")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='CONNECT' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='CONNECT'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('con_source','con_head','con_inbox','con_conflict')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('con_inbox_history','con_conflict_history')")).scalar_one() == 2
    assert conn.execute(text("SELECT count(*) FROM core_module WHERE id='SUBCON' AND state='installed' AND version='1.0.0'")).scalar_one() == 1
    assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='SUBCON'")).scalar_one() == 3
    assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('sub_task','sub_material','sub_movement','sub_receipt')")).scalar_one() == 4
    assert conn.execute(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('sub_task_history','sub_material_history','sub_movement_history','sub_receipt_history')")).scalar_one() == 4
    permissions, scope = conn.execute(text("SELECT permissions, scope FROM core_role WHERE code='sysadmin' AND is_system")).one()
    assert permissions == sorted(registry.permissions) and scope == 'all'
from app.kernel.db import new_session
from app.kernel.models import User
from app.kernel.http import load_principal, user_usable
from app.kernel.context import Ctx
from app.modules.core.api import me_out
with new_session() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    user = db.get(User, 1)
    assert user and user_usable(user)
    identity = me_out(Ctx(db=db, principal=load_principal(db, user)))
    assert identity['user']['roles'] == ['sysadmin']
    assert identity['permissions'] == sorted(registry.permissions)
    assert all(scope == 'all' for scope in identity['scopes'].values())
    assert {'mfg', 'route', 'rfq', 'cost', 'boq', 'project', 'quality', 'connect', 'subcon'}.issubset({app['id'] for app in identity['apps']})
    print(json.dumps({'userId': user.id, 'roles': identity['user']['roles'], 'permissionCount': len(identity['permissions']),
        'appCount': len(identity['apps']), 'manufacturingVisible': True, 'routingVisible': True, 'rfqVisible': True, 'costVisible': True, 'boqVisible': True, 'readOnlyIdentityVerification': True}))
print('BOM/PLAN/MFG/ROUTE/RFQ/COST/BOQ/PROJECT/QUALITY/CONNECT/SUBCON plugins, dedicated database, migrations, history guards and sysadmin permissions verified.')
'''
        return run(f'docker exec -i {name} python - <<\'PY\'\n' + script + '\nPY')

    try:
        for path in ('/opt/mrp/api', '/opt/mrp/admin', '/opt/mrp/data', '/opt/mrp/config'):
            if not stat.S_ISDIR(sftp.lstat(path).st_mode):
                raise RuntimeError('Existing real deployment directories required')
        if stat.S_IMODE(sftp.lstat(ENV).st_mode) != 0o600 or not stat.S_ISREG(sftp.lstat(ENV).st_mode):
            raise RuntimeError('Protected existing deployment environment required')
        original = read(ENV)
        values = dotenv_values(stream=StringIO(original.decode('utf-8')))
        secrets.extend(value for key, value in values.items() if value and ('PASSWORD' in key or 'SECRET' in key))
        updated = enable_modules(original)
        release = release_files(ROOT, secrets)
        runtime = json.loads(run('docker inspect mrp-api'))[0]
        image = runtime['Image']
        validate_runtime(runtime)
        version_code = 'import importlib.metadata as m,json; print(json.dumps({p:m.version(p) for p in ' + repr(PACKAGES) + '}))'
        local_versions = json.loads(subprocess.check_output([str(ROOT / 'erp/backend/.venv/Scripts/python.exe'), '-c', version_code]))
        remote_versions = json.loads(run('docker exec mrp-api python -c ' + shlex.quote(version_code)))
        if local_versions != remote_versions:
            raise RuntimeError('Pinned runtime dependencies differ; a new image build is required')
        prototype = hashlib.sha256(read('/opt/mrp/frontend/index.html')).digest()
        configs = ['/etc/nginx/nginx.conf'] + ['/etc/nginx/conf.d/' + name for name in sftp.listdir('/etc/nginx/conf.d') if name.endswith('.conf')]
        nginx = {path: hashlib.sha256(read(path)).digest() for path in configs}
        run('nginx -t')
        run('mkdir /opt/mrp/.update-lock')
        locked = True
        versions_code = "import json; from sqlalchemy import text; from app.kernel.db import engine; " + \
            "conn = engine().connect(); print(json.dumps(dict(conn.execute(text('SELECT id, version FROM core_module')).all()))); conn.close()"
        installed_versions = json.loads(run('docker exec mrp-api python -c ' + shlex.quote(versions_code)))
        enabled = values.get('ERP_MODULES', '').split(',')
        if not set(enabled).issubset(installed_versions):
            raise RuntimeError('Installed modules do not match the existing deployment configuration')
        previous_versions = {module: installed_versions[module] for module in enabled}
        run(f'mkdir -m 700 {backup} && mkdir {stage} && mkdir {stage}/api {stage}/admin')
        write(backup + '/api.env', original, 0o600)
        run(f'cp -a /opt/mrp/api {backup}/api && cp -a /opt/mrp/admin {backup}/admin')
        pg_env = {'PGHOST': '127.0.0.1', 'PGPORT': '15432', 'PGUSER': 'aibaba_erp',
                  'PGPASSWORD': values['ERP_DB_PASSWORD'], 'PGDATABASE': 'aibaba_erp'}
        write(stage + '/backup.env', ''.join(f'{key}={value}\n' for key, value in pg_env.items()).encode(), 0o600)
        run(f'docker run --rm --network host --env-file {stage}/backup.env --volume {backup}:/backup postgres:18 /bin/sh -c ' +
            shlex.quote('set -eu; umask 077; test "$(psql -Atc \'SELECT current_database()\')" = aibaba_erp; '
                        'test "$(psql -Atc \'SELECT count(*) FROM core_user\')" -gt 0; '
                        'pg_dump --format=custom --file=/backup/aibaba_erp.dump; pg_restore --list /backup/aibaba_erp.dump >/dev/null'), timeout=600)
        sftp.remove(stage + '/backup.env')
        print('Live ERP database backup verified; existing code and protected configuration backed up.', flush=True)
        for name, payload in release.items():
            path = stage + '/' + name
            current = stage
            for part in Path(name).parent.parts:
                current += '/' + part
                try:
                    sftp.stat(current)
                except FileNotFoundError:
                    sftp.mkdir(current)
            write(path, payload)
        write(stage + '/api.env', updated, 0o600)
        write(backup + '/release.json', json.dumps({'modules': MODULES.split(','), 'image': image, 'previousVersions': previous_versions,
            'files': {name: hashlib.sha256(payload).hexdigest() for name, payload in release.items()}}).encode(), 0o600)
        print('Allowlisted product release uploaded with checksum and credential checks; no test data included.', flush=True)
        run("python3 - <<'PY'\nimport socket\ns = socket.socket()\ns.bind(('127.0.0.1', 8002))\ns.close()\nPY")
        migrations_started = True
        container(candidate, stage + '/api', stage + '/api.env', image, port=8002, dispatcher=False)
        candidate_started = True
        healthy(8002)
        print(db_check(candidate).strip(), flush=True)
        if read(ENV) != original or any(hashlib.sha256(read(path)).digest() != digest for path, digest in nginx.items()):
            raise RuntimeError('Live deployment configuration changed during staging')
        run(f'docker stop {candidate} && docker rm {candidate}')
        candidate_started = False
        run('docker stop mrp-api')
        old_stopped = True
        run(f'docker rename mrp-api {previous}')
        old_renamed = True
        sftp.rename('/opt/mrp/api', backup + '/api-original')
        api_moved = True
        sftp.rename('/opt/mrp/admin', backup + '/admin-original')
        admin_moved = True
        sftp.rename(stage + '/api', '/opt/mrp/api')
        api_installed = True
        sftp.rename(stage + '/admin', '/opt/mrp/admin')
        admin_installed = True
        sftp.posix_rename(stage + '/api.env', ENV)
        env_changed = True
        container('mrp-api', '/opt/mrp/api', ENV, image)
        new_started = True
        healthy(8001)
        print(db_check('mrp-api').strip(), flush=True)
        verify = '''import json, urllib.request, urllib.error
base = 'https://mrp.antshop.work'
with urllib.request.urlopen(base + '/admin/', timeout=20) as response:
    assert response.status == 200 and '<html lang="zh"' in response.read().decode()
with urllib.request.urlopen(base + '/api/openapi.json', timeout=20) as response:
    paths = json.load(response)['paths']
    assert all(path in paths for path in ('/api/v1/bom', '/api/v1/bom/activity', '/api/v1/bom/activity/export', '/api/v1/plan/runs', '/api/v1/mfg/orders', '/api/v1/route/revisions', '/api/v1/route/executions', '/api/v1/rfq/packages', '/api/v1/cost/objects', '/api/v1/cost/from-bom', '/api/v1/boq', '/api/v1/boq/revisions/{ident}', '/api/v1/project/projects', '/api/v1/project/measurements/{ident}/approve', '/api/v1/quality/standards', '/api/v1/quality/inspections', '/api/v1/quality/dispositions/{ident}/submit', '/api/v1/connect/sources', '/api/v1/connect/inbox', '/api/v1/connect/inbox/{ident}/mapping', '/api/v1/connect/inbox/{ident}/import', '/api/v1/connect/stats', '/api/v1/subcon/tasks', '/api/v1/subcon/tasks/{ident}/receive', '/api/v1/cost/objects/{ident}/import-subcontract'))
for path in ('/api/v1/auth/me', '/api/v1/bom', '/api/v1/bom/activity', '/api/v1/bom/activity/export', '/api/v1/plan/runs', '/api/v1/mfg/orders', '/api/v1/route/revisions', '/api/v1/route/executions', '/api/v1/rfq/packages', '/api/v1/cost/objects', '/api/v1/boq', '/api/v1/project/projects', '/api/v1/quality/standards', '/api/v1/quality/inspections', '/api/v1/connect/sources', '/api/v1/connect/inbox', '/api/v1/connect/stats', '/api/v1/subcon/tasks'):
    try:
        urllib.request.urlopen(base + path, timeout=20)
    except urllib.error.HTTPError as error:
        assert error.code == 401
    else:
        raise RuntimeError('Public anonymous business access allowed')
print('HTTPS Chinese frontend, BOM/PLAN/MFG/ROUTE/RFQ/COST/BOQ/PROJECT/QUALITY/CONNECT/SUBCON APIs and anonymous access controls verified.')
'''
        print(run("python3 - <<'PY'\n" + verify + '\nPY', timeout=90).strip(), flush=True)
        if hashlib.sha256(read('/opt/mrp/frontend/index.html')).digest() != prototype:
            raise RuntimeError('Original prototype changed')
        if any(hashlib.sha256(read(path)).digest() != digest for path, digest in nginx.items()):
            raise RuntimeError('Nginx configuration changed')
        for name, payload in release.items():
            if hashlib.sha256(read('/opt/mrp/' + name)).digest() != hashlib.sha256(payload).digest():
                raise RuntimeError('Live release checksum mismatch')
        live = json.loads(run('docker inspect mrp-api'))[0]
        if not live['State']['Running'] or live['RestartCount'] != 0:
            raise RuntimeError('Live container is not stable')
        print(json.dumps({'ok': True, 'url': 'https://' + DOMAIN + '/admin/', 'modules': MODULES.split(','),
                          'backup': backup, 'previousContainer': previous, 'runtimeReused': True,
                          'prototypePreserved': True, 'nginxUnchanged': True, 'businessDataPreserved': True}), flush=True)
    except Exception:
        if candidate_started:
            run(f'docker stop {candidate} && docker rm {candidate}')
        if new_started:
            run(f'docker stop mrp-api && docker rename mrp-api {failed}')
        elif old_renamed:
            exists = run("docker ps -a --format '{{.Names}}'").splitlines()
            if 'mrp-api' in exists:
                run(f'docker rename mrp-api {failed}')
        if api_installed:
            sftp.rename('/opt/mrp/api', stage + '/api')
        if admin_installed:
            sftp.rename('/opt/mrp/admin', stage + '/admin')
        if api_moved:
            sftp.rename(backup + '/api-original', '/opt/mrp/api')
        if admin_moved:
            sftp.rename(backup + '/admin-original', '/opt/mrp/admin')
        if env_changed:
            write(stage + '/rollback.env', original, 0o600)
            sftp.posix_rename(stage + '/rollback.env', ENV)
        if migrations_started:
            rollback = (inspect.getsource(rollback_versions) + '\nfrom sqlalchemy import text\nfrom app.kernel.db import engine\n' +
                'with engine().begin() as conn:\n' +
                "    assert conn.execute(text('SELECT current_database()')).scalar_one() == 'aibaba_erp'\n" +
                '    conn.execute(text("SELECT pg_advisory_xact_lock(734200001)"))\n' +
                "    current = dict(conn.execute(text('SELECT id, version FROM core_module')).all())\n" +
                '    for module, version in rollback_versions(' + repr(previous_versions) + ', current).items():\n' +
                '        conn.execute(text("UPDATE core_module SET version=:version WHERE id=:module"), {"version": version, "module": module})\n')
            run('docker run --rm --network host --read-only --cap-drop ALL --security-opt no-new-privileges ' +
                '--tmpfs /tmp:rw,noexec,nosuid,size=64m --env-file ' + ENV + ' --volume /opt/mrp/api:/app:ro ' +
                shlex.quote(image) + ' python -c ' + shlex.quote(rollback))
        if old_renamed:
            run(f'docker rename {previous} mrp-api')
        if old_stopped:
            run('docker start mrp-api')
        print('Release halted; any switched code/configuration restored. Known previous module versions restored; additive schema and business data retained. No database restore or drop was attempted.', flush=True)
        raise
    finally:
        if locked:
            run('rmdir /opt/mrp/.update-lock')
        sftp.close()
        client.close()


if __name__ == '__main__':
    deploy()
