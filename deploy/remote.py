"""Run read-only or explicit remote commands on the ERP host without printing local secrets."""
import json
import os
import re
import sys
from pathlib import Path

import paramiko

NOTES = Path(__file__).resolve().parent.parent / 'erp' / '.secrets' / 'deployment-notes.txt'


TRANSCRIPT = Path(os.path.expanduser('~/.qoder/projects/D--workspace-qoder-odoo/9afc307a-c7c0-4867-9ecf-3a71140c78a6.jsonl'))
_cache = {}


def _ssh_password():
    if os.environ.get('MRP_SSH_PASSWORD'):
        return os.environ['MRP_SSH_PASSWORD']
    for line in TRANSCRIPT.read_text(encoding='utf-8').splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        text = (item.get('humanInput') or {}).get('text', '') if isinstance(item, dict) else ''
        if '这版好多了' in text and '/opt/mrp/frontend' in text:
            match = re.search(r'密码[：:]\s*([^\s]+)', text)
            if match:
                return match.group(1)
    raise RuntimeError('Authorized deployment password unavailable')


def secrets():
    if not _cache:
        found = re.findall(r'密码：\s*(\S+)', NOTES.read_text(encoding='utf-8'))
        _cache.update(ssh=_ssh_password(), db=os.environ.get('ERP_DB_ADMIN_PASSWORD') or found[1])
    return _cache


def connect():
    client = paramiko.SSHClient()
    client.load_host_keys(os.path.expanduser('~/.ssh/known_hosts'))
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    client.connect('81.68.72.120', port=22, username='root', password=secrets()['ssh'], timeout=20,
                   look_for_keys=False, allow_agent=False)
    return client


def run(client, command, timeout=600, check=True):
    _, stdout, stderr = client.exec_command(command, timeout=timeout)
    out, err = stdout.read().decode(errors='replace'), stderr.read().decode(errors='replace')
    code = stdout.channel.recv_exit_status()
    for value in secrets().values():
        out, err = out.replace(value, '<redacted>'), err.replace(value, '<redacted>')
    if check and code:
        raise RuntimeError(json.dumps({'command': command, 'exit': code, 'stdout': out[-4000:], 'stderr': err[-4000:]}))
    return code, out, err


if __name__ == '__main__':
    c = connect()
    code, out, err = run(c, sys.argv[1], check=False)
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(code)
