import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys

import paramiko

HOST = '81.68.72.120'
DOMAIN = 'mrp.antshop.work'
ROOT = '/opt/mrp/frontend'
CONFIG = '/etc/nginx/conf.d/mrp-preview.conf'
CERT = '/opt/mrp/ssl/mrp.antshop.work_bundle.pem'
KEY = '/opt/mrp/ssl/mrp.antshop.work.key'
DIST = Path(sys.argv[1] if len(sys.argv) > 1 else 'temp/mrp-preview-dist').resolve()
html = (DIST / 'index.html').read_text(encoding='utf-8')
apps = re.findall(r'src="/(app\.[a-f0-9]{16}\.js)"', html)
if len(apps) != 1 or '<html lang="th">' not in html:
    raise RuntimeError('Expected a built Thai preview')
files = ['index.html', apps[0], 'react-18.3.1.min.js', 'react-dom-18.3.1.min.js', 'robots.txt', 'third-party-licenses.txt']
payload = {name: (DIST / name).read_bytes() for name in files}
if any(not content for content in payload.values()):
    raise RuntimeError('Empty release asset')
password = os.environ.pop('MRP_SSH_PASSWORD')
if any(password.encode() in content for content in payload.values()):
    raise RuntimeError('Deployment credential must not enter public assets')
stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
stage = '/opt/mrp/.frontend-stage-' + stamp
backup = '/opt/mrp/frontend.backup-' + stamp
config_stage = CONFIG + '.stage-' + stamp
config_backup = CONFIG + '.backup-' + stamp
client = paramiko.SSHClient()
client.load_host_keys(os.path.expanduser('~/.ssh/known_hosts'))
client.set_missing_host_key_policy(paramiko.RejectPolicy())
client.connect(HOST, port=22, username='root', password=password, timeout=20, look_for_keys=False, allow_agent=False)
del password
sftp = client.open_sftp()


def run(command):
    _, stdout, stderr = client.exec_command(command, timeout=40)
    out, err = stdout.read().decode(), stderr.read().decode()
    code = stdout.channel.recv_exit_status()
    print(json.dumps({'command': command, 'exit': code, 'stdout': out, 'stderr': err}), flush=True)
    if code:
        raise RuntimeError('Remote command failed: ' + command)
    return out


def exists(path):
    try:
        sftp.stat(path)
        return True
    except FileNotFoundError:
        return False


def write(path, content, mode):
    with sftp.open(path, 'wb') as f:
        f.write(content)
    sftp.chmod(path, mode)


def digest(path):
    with sftp.open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


config = f'''server {{
    listen 80;
    server_name {DOMAIN};
    return 301 https://{DOMAIN}$request_uri;
}}
server {{
    listen 443 ssl;
    server_name {DOMAIN};
    root {ROOT};
    index index.html;
    autoindex off;
    ssl_certificate {CERT};
    ssl_certificate_key {KEY};
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options DENY always;
    add_header Referrer-Policy no-referrer always;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" always;
    gzip on;
    gzip_types application/javascript text/css text/plain;
    location = /index.html {{
        expires -1;
        try_files $uri =404;
    }}
    location ~ /\\. {{ deny all; }}
    location ~ \\.js$ {{
        expires 1y;
        try_files $uri =404;
    }}
    location / {{ try_files $uri $uri/ =404; }}
}}
'''

try:
    parent = sftp.listdir('/opt/mrp')
    if 'frontend' not in parent or 'ssl' not in parent:
        raise RuntimeError('Expected deployment directories missing')
    if not stat.S_ISDIR(sftp.lstat(ROOT).st_mode):
        raise RuntimeError('Refuse to replace a symlink or non-directory')
    if sftp.listdir(ROOT):
        raise RuntimeError('Target is no longer empty; inspect before replacing')
    if exists(CONFIG):
        raise RuntimeError('Site config appeared after discovery; inspect first')
    tracked = ['/etc/nginx/nginx.conf'] + ['/etc/nginx/conf.d/' + n for n in sftp.listdir('/etc/nginx/conf.d') if n.endswith('.conf')]
    baseline = {p: digest(p) for p in tracked}
    run('nginx -t')
    sftp.mkdir(stage, mode=0o755)
    for name, data in payload.items():
        write(stage + '/' + name, data, 0o644)
        if digest(stage + '/' + name) != hashlib.sha256(data).hexdigest():
            raise RuntimeError('Upload checksum mismatch: ' + name)
    with sftp.open('/etc/nginx/nginx.conf', 'rb') as f:
        write('/opt/mrp/nginx.conf.backup-' + stamp, f.read(), 0o600)
    write(config_stage, config.encode(), 0o644)
    sftp.chmod(KEY, 0o600)
    sftp.chmod(CERT, 0o644)
    sftp.rename(ROOT, backup)
    sftp.rename(stage, ROOT)
    sftp.rename(config_stage, CONFIG)
    try:
        if any(digest(p) != expected for p, expected in baseline.items()):
            raise RuntimeError('Existing nginx configuration changed during deployment')
        run('nginx -t')
    except Exception:
        sftp.rename(CONFIG, config_backup)
        sftp.rename(ROOT, stage)
        sftp.rename(backup, ROOT)
        raise
    run('nginx -s reload')
    print(json.dumps({'published': 'https://' + DOMAIN + '/', 'root': ROOT, 'config': CONFIG, 'backup': backup, 'files': files, 'otherConfigsUnchanged': True}), flush=True)
    run('curl --fail --silent --show-error --resolve ' + shlex.quote(DOMAIN + ':443:127.0.0.1') + ' https://' + DOMAIN + '/ -o /dev/null -w "%{http_code} %{ssl_verify_result}\\n"')
finally:
    sftp.close()
    client.close()
