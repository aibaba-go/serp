import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys

from dotenv import dotenv_values

import remote

ROOT = Path(__file__).resolve().parents[1]
CONFIG = '/etc/nginx/conf.d/mrp-preview.conf'
DOMAIN = 'mrp.antshop.work'


def connect():
    for line in reversed(remote.TRANSCRIPT.read_text(encoding='utf-8').splitlines()):
        try:
            item = json.loads(line).get('humanInput') or {}
        except ValueError:
            continue
        match = re.fullmatch(r'MRP_SSH_PASSWORD=(.+)', item.get('text', '').strip())
        if match:
            os.environ['MRP_SSH_PASSWORD'] = match.group(1)
            break
    else:
        raise RuntimeError('Updated session credential unavailable')
    return remote.connect()


def database_env():
    values = dotenv_values(ROOT / 'erp/.secrets/db.env')
    result = {key: values[key] for key in ('ERP_DB_PORT', 'ERP_DB_USER', 'ERP_DB_PASSWORD')}
    result.update(ERP_DB_HOST='127.0.0.1', ERP_DB_NAME='aibaba_erp', ERP_DATA_DIR='/data',
                  ERP_COOKIE_SECURE='true', ERP_RUN_DISPATCHER='true', PYTHONDONTWRITEBYTECODE='1')
    if any(not value or '\n' in value or '\r' in value for value in result.values()):
        raise RuntimeError('Invalid deployment environment')
    if result['ERP_DB_USER'] != 'aibaba_erp' or result['ERP_DB_PORT'] != '15432':
        raise RuntimeError('Expected dedicated ERP database configuration')
    return result


def deploy():
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stage = '/opt/mrp/.erp-stage-' + stamp
    backup = '/opt/mrp/backups/' + stamp
    image = 'mrp-api:' + stamp.lower()
    db_env = database_env()
    client = connect()
    public = {p.relative_to(ROOT / 'erp/frontend/dist').as_posix(): p.read_bytes()
              for p in (ROOT / 'erp/frontend/dist').rglob('*') if p.is_file()}
    app = {p.relative_to(ROOT / 'erp/backend').as_posix(): p.read_bytes()
           for p in (ROOT / 'erp/backend/app').rglob('*.py')}
    if not public or not app or b'<html lang="zh"' not in public.get('index.html', b''):
        raise RuntimeError('Chinese build and backend sources required')
    secrets = list(remote.secrets().values()) + [db_env['ERP_DB_PASSWORD']]
    if any(value.encode() in payload for payload in [*public.values(), *app.values()] for value in secrets):
        raise RuntimeError('Credential detected in release assets')
    packages = ['annotated-types', 'anyio', 'click', 'fastapi', 'greenlet', 'h11', 'idna',
                'psycopg', 'psycopg-binary', 'pydantic', 'pydantic_core', 'pydantic-settings',
                'python-dotenv', 'python-multipart', 'sniffio', 'SQLAlchemy', 'starlette',
                'typing_extensions', 'typing-inspection', 'tzdata', 'uvicorn']
    wheels = {p.name: p.read_bytes() for p in (ROOT / 'temp/erp-linux-wheels').glob('*.whl')}
    if len(wheels) != len(packages):
        raise RuntimeError('Complete pinned Linux wheel set required')
    versions = json.loads(subprocess.check_output([str(ROOT / 'erp/backend/.venv/Scripts/python.exe'),
        '-c', 'import importlib.metadata as m,json; print(json.dumps({p:m.version(p) for p in ' + repr(packages) + '}))']))
    requirements = '\n'.join(f'{name}=={version}' for name, version in versions.items()) + '\n'
    dockerfile = '''FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
COPY wheels /tmp/wheels
RUN pip install --no-cache-dir --no-index --find-links /tmp/wheels -r /tmp/requirements.txt && pip check
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "8001", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
'''
    sftp = client.open_sftp()
    started = swapped = config_changed = False
    api_backup = '/opt/mrp/api.backup-' + stamp
    admin_backup = '/opt/mrp/admin.backup-' + stamp

    def run(command, timeout=600):
        _, stdout, stderr = client.exec_command(command, timeout=timeout)
        out, err = stdout.read().decode(errors='replace'), stderr.read().decode(errors='replace')
        code = stdout.channel.recv_exit_status()
        for value in secrets:
            out, err = out.replace(value, '<redacted>'), err.replace(value, '<redacted>')
        if code:
            raise RuntimeError(f'Remote operation failed ({code}): {out[-3000:]} {err[-3000:]}')
        if out.strip():
            print(out[-3000:].strip(), flush=True)
        return out

    def mkdir(path, mode=0o755):
        try:
            sftp.stat(path)
        except FileNotFoundError:
            sftp.mkdir(path, mode)

    def write(path, payload, mode=0o644):
        with sftp.open(path, 'wb') as stream:
            stream.write(payload)
        sftp.chmod(path, mode)
        with sftp.open(path, 'rb') as stream:
            if hashlib.sha256(stream.read()).digest() != hashlib.sha256(payload).digest():
                raise RuntimeError('Upload checksum mismatch')

    try:
        for path in ('/opt/mrp/api', '/opt/mrp/admin'):
            if not stat.S_ISDIR(sftp.lstat(path).st_mode) or sftp.listdir(path):
                raise RuntimeError('Initial target must be an empty real directory: ' + path)
        if run("docker ps -a --format '{{.Names}}'").splitlines().count('mrp-api'):
            raise RuntimeError('ERP container already exists; inspect before updating')
        with sftp.open(CONFIG, 'rb') as stream:
            original = stream.read()
        with sftp.open('/opt/mrp/frontend/index.html', 'rb') as stream:
            preview_digest = hashlib.sha256(stream.read()).hexdigest()
        tracked = ['/etc/nginx/nginx.conf'] + ['/etc/nginx/conf.d/' + name
                   for name in sftp.listdir('/etc/nginx/conf.d') if name.endswith('.conf') and name != 'mrp-preview.conf']
        baseline = {}
        for path in tracked:
            with sftp.open(path, 'rb') as stream:
                baseline[path] = hashlib.sha256(stream.read()).digest()
        run('nginx -t')
        mkdir('/opt/mrp/backups', 0o700)
        mkdir(backup, 0o700)
        write(backup + '/mrp-preview.conf', original, 0o600)
        mkdir(stage)
        mkdir(stage + '/api')
        mkdir(stage + '/admin')
        for prefix, payloads in [('api', app), ('admin', public)]:
            for name, payload in payloads.items():
                path = stage + '/' + prefix + '/' + name
                parent = Path(name).parent
                current = stage + '/' + prefix
                for part in parent.parts:
                    current += '/' + part
                    mkdir(current)
                write(path, payload)
        write(stage + '/api/requirements.txt', requirements.encode())
        write(stage + '/api/Dockerfile', dockerfile.encode())
        mkdir(stage + '/api/wheels')
        for name, payload in wheels.items():
            write(stage + '/api/wheels/' + name, payload)
        print('Release uploaded and checksums verified; no tests or local secret files included.', flush=True)
        run('docker build --tag ' + shlex.quote(image) + ' ' + shlex.quote(stage + '/api'), timeout=600)
        pg_env = {'PGHOST': '127.0.0.1', 'PGPORT': db_env['ERP_DB_PORT'], 'PGUSER': db_env['ERP_DB_USER'],
                  'PGPASSWORD': db_env['ERP_DB_PASSWORD'], 'PGDATABASE': 'aibaba_erp'}
        write(stage + '/backup.env', ''.join(f'{k}={v}\n' for k, v in pg_env.items()).encode(), 0o600)
        run(f'docker run --rm --network host --env-file {stage}/backup.env '
            f'--volume {backup}:/backup postgres:18 /bin/sh -c '
            + shlex.quote('set -eu; umask 077; test "$(psql -Atc \'SELECT current_database()\')" = aibaba_erp; pg_dump --format=custom --file=/backup/aibaba_erp.dump; pg_restore --list /backup/aibaba_erp.dump >/dev/null; printf "Dedicated ERP database backup verified.\\n"'))
        sftp.remove(stage + '/backup.env')
        mkdir('/opt/mrp/config', 0o700)
        config_env = '/opt/mrp/config/api.env'
        try:
            sftp.stat(config_env)
        except FileNotFoundError:
            pass
        else:
            raise RuntimeError('Existing ERP configuration must not be overwritten')
        write(config_env, ''.join(f'{k}={v}\n' for k, v in db_env.items()).encode(), 0o600)
        try:
            sftp.stat('/opt/mrp/data')
        except FileNotFoundError:
            mkdir('/opt/mrp/data', 0o700)
            run('chown 10001:10001 /opt/mrp/data')
        else:
            raise RuntimeError('Unexpected ERP data directory; inspect before publishing')
        sftp.rename('/opt/mrp/api', api_backup)
        sftp.rename('/opt/mrp/admin', admin_backup)
        sftp.rename(stage + '/api', '/opt/mrp/api')
        sftp.rename(stage + '/admin', '/opt/mrp/admin')
        swapped = True
        run(f'docker run -d --name mrp-api --restart unless-stopped --network host --read-only '
            '--cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,size=64m '
            '--log-opt max-size=10m --log-opt max-file=3 '
            '--env-file /opt/mrp/config/api.env --volume /opt/mrp/api:/app:ro --volume /opt/mrp/data:/data:rw '
            + shlex.quote(image))
        started = True
        run("python3 - <<'PY'\nimport time, urllib.request, urllib.error\nfor attempt in range(30):\n    try:\n        urllib.request.urlopen('http://127.0.0.1:8001/api/v1/auth/me', timeout=2)\n    except urllib.error.HTTPError as e:\n        if e.code == 401:\n            print('Local API ready; anonymous access correctly rejected.')\n            break\n        raise\n    except (urllib.error.URLError, TimeoutError):\n        if attempt == 29:\n            raise\n        time.sleep(1)\n    else:\n        raise RuntimeError('Anonymous access unexpectedly permitted')\nPY", timeout=60)
        security = '''        add_header X-Content-Type-Options nosniff always;
        add_header X-Frame-Options DENY always;
        add_header Referrer-Policy no-referrer always;
        add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
        add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; img-src 'self' data: blob:; font-src 'self' https://fonts.gstatic.com; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'" always;
'''
        locations = '''    location = /admin { return 301 /admin/; }
    location ^~ /admin/assets/ {
        root /opt/mrp;
        try_files $uri =404;
        expires 1y;
''' + security + '''    }
    location ^~ /admin/ {
        root /opt/mrp;
        try_files $uri $uri/ /admin/index.html;
        expires -1;
''' + security + '''    }
    location ^~ /api/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
        client_max_body_size 21m;
''' + security + '''    }
'''
        needle = b'    location = /index.html {'
        if original.count(needle) != 1 or b'location ^~ /admin/' in original:
            raise RuntimeError('Unexpected existing site layout')
        with sftp.open(CONFIG, 'rb') as stream:
            if stream.read() != original:
                raise RuntimeError('Site configuration changed during deployment')
        for path, expected in baseline.items():
            with sftp.open(path, 'rb') as stream:
                if hashlib.sha256(stream.read()).digest() != expected:
                    raise RuntimeError('Unrelated nginx configuration changed')
        write(CONFIG + '.stage-' + stamp, original.replace(needle, locations.encode() + needle))
        sftp.posix_rename(CONFIG + '.stage-' + stamp, CONFIG)
        config_changed = True
        run('nginx -t && nginx -s reload')
        run('curl --fail --silent --show-error --resolve ' + DOMAIN + ':443:127.0.0.1 https://' + DOMAIN + '/admin/ -o /dev/null -w "ERP HTTPS %{http_code}; TLS %{ssl_verify_result}\\n"')
        run('curl --fail --silent --show-error --resolve ' + DOMAIN + ':443:127.0.0.1 https://' + DOMAIN + '/api/openapi.json -o /dev/null -w "API HTTPS %{http_code}\\n"')
        with sftp.open('/opt/mrp/frontend/index.html', 'rb') as stream:
            assert hashlib.sha256(stream.read()).hexdigest() == preview_digest
        run("docker inspect mrp-api --format 'Container={{.State.Status}} Restart={{.HostConfig.RestartPolicy.Name}}'")
        print(json.dumps({'url': 'https://' + DOMAIN + '/admin/', 'api': '/opt/mrp/api',
                          'admin': '/opt/mrp/admin', 'backup': backup, 'image': image,
                          'database': 'aibaba_erp', 'previewPreserved': True, 'otherConfigsUnchanged': True}), flush=True)
    except Exception:
        if config_changed:
            write(CONFIG, original)
            run('nginx -t && nginx -s reload')
        if started:
            run('docker stop mrp-api && docker rm mrp-api')
        if swapped:
            sftp.rename('/opt/mrp/api', stage + '/api')
            sftp.rename('/opt/mrp/admin', stage + '/admin')
            sftp.rename(api_backup, '/opt/mrp/api')
            sftp.rename(admin_backup, '/opt/mrp/admin')
        raise
    finally:
        sftp.close()
        client.close()


if __name__ == '__main__':
    deploy()
