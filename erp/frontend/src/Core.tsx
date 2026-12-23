import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import type { PageData, RecordData } from './types';
import { Create, Drawer, ErrorNotice, Fields, PageHead, RecordForm, Reload, Status, Table, type FieldSpec } from './ui';

export function Approvals() {
  const { t, label } = useLocale();
  const [box, setBox] = useState('todo');
  const [decision, setDecision] = useState<{ row: RecordData; result: string } | null>(null);
  const data = useQuery({ queryKey: ['/core/approvals', box], queryFn: () => api<PageData>(`/core/approvals?box=${box}`) });
  return <><PageHead title={t('todo')} subtitle="CORE"><Reload onClick={() => { void data.refetch(); }} /></PageHead><div className="tabs">{['todo', 'mine', 'done'].map(b => <button key={b} className={b === box ? 'selected' : ''} onClick={() => setBox(b)}>{t(b)}</button>)}</div><ErrorNotice error={data.error} /><section className="panel">{data.data?.items.map(row => <article className="approval-row" key={row.id}><div><div className="eyebrow">{row.module} · {label(row.doc_type_name)}</div><h2>{row.doc_number} · {row.title}</h2><p className="muted">{t('requester')}: {row.requester} · {row.created_at}</p>{row.amount !== null && row.amount !== undefined && <p>{row.amount} {row.currency}</p>}<Status value={row.status} />{row.route && <Link className="link-button" to={row.route}>{t('open')}</Link>}</div>{box === 'todo' && row.status === 'pending' && (!row.is_mine || row.allow_self_approve) && <div className="actions"><button className="primary" onClick={() => setDecision({ row, result: 'approved' })}>{t('approve')}</button><button onClick={() => setDecision({ row, result: 'rejected' })}>{t('reject')}</button></div>}</article>)}{data.data && !data.data.items.length && <div className="empty">{t('empty')}</div>}</section>{decision && <RecordForm title={t(decision.result === 'approved' ? 'approve' : 'reject')} path={`/core/approvals/${decision.row.id}/decide`} specs={[{ key: 'reason', type: 'textarea', required: decision.result === 'rejected', maxLength: 1000 }]} extra={{ version: decision.row.version, decision: decision.result }} onClose={() => setDecision(null)} />}</>;
}

export function People() {
  const { t, label } = useLocale();
  const [editing, setEditing] = useState<RecordData | null>(null);
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const data = useQuery({ queryKey: ['/core/users', q], queryFn: () => api<PageData>(`/core/users?q=${encodeURIComponent(q)}`) });
  const roles = useQuery({ queryKey: ['/core/roles'], queryFn: () => api<PageData>('/core/roles'), enabled: !!editing });
  const departments = useQuery({ queryKey: ['/core/departments'], queryFn: () => api<PageData>('/core/departments'), enabled: !!editing });
  const specs: FieldSpec[] = [
    ...(!editing?.id ? [{ key: 'login', label: t('account'), required: true, maxLength: 40 }, { key: 'password', label: t('password'), type: 'password' as const, required: true, maxLength: 200 }] : []),
    { key: 'name', required: true, maxLength: 120 }, { key: 'email', maxLength: 160, nullable: true },
    { key: 'department_id', type: 'select', integer: true, nullable: true, options: (departments.data?.items || []).map(d => ({ value: d.id, label: d.name })) },
    { key: 'role_ids', type: 'multi', required: true, options: (roles.data?.items || []).filter(r => r.active).map(r => ({ value: r.id, label: `${label(r.name)} (${r.code})` })) },
    { key: 'is_external', type: 'checkbox' }, { key: 'expires_on', type: 'date', nullable: true, required: !!editing?.is_external },
    ...(editing?.id ? [{ key: 'active', type: 'checkbox' as const, default: true }, { key: 'unlock', type: 'checkbox' as const, label: t('unlock') }] : []),
    { key: 'reason', type: 'textarea', required: true, maxLength: 500 },
  ];
  return <><PageHead title={t('people')} subtitle="CORE"><Reload onClick={() => { void data.refetch(); }} /><Create onClick={() => setEditing({})} /></PageHead><ErrorNotice error={data.error} /><section className="panel"><form className="toolbar" onSubmit={e => { e.preventDefault(); setQ(search); }}><input aria-label={t('search')} value={search} onChange={e => setSearch(e.target.value)} /><button>{t('search')}</button></form><Table rows={data.data?.items || []} columns={['login', 'name', 'email', 'department_id', 'active', 'is_external', 'expires_on']} onOpen={setEditing} /></section>{editing && <RecordForm title={t(editing.id ? 'edit' : 'create')} specs={specs} initial={editing} extra={editing.id ? { version: editing.version } : {}} path={editing.id ? `/core/users/${editing.id}` : '/core/users'} method={editing.id ? 'PATCH' : 'POST'} onClose={() => setEditing(null)} />}</>;
}

export function Organization() {
  const { t } = useLocale();
  const [editing, setEditing] = useState<RecordData | null>(null);
  const data = useQuery({ queryKey: ['/core/departments'], queryFn: () => api<PageData>('/core/departments') });
  const users = useQuery({ queryKey: ['/core/users'], queryFn: () => api<PageData>('/core/users'), enabled: !!editing });
  return <><PageHead title={t('department')} subtitle="CORE"><Create onClick={() => setEditing({})} /></PageHead><ErrorNotice error={data.error} /><section className="panel"><Table rows={data.data?.items || []} columns={['code', 'name', 'parent_id', 'manager_user_id', 'members', 'active']} onOpen={setEditing} /></section>{editing && <RecordForm title={t(editing.id ? 'edit' : 'create')} path={editing.id ? `/core/departments/${editing.id}` : '/core/departments'} method={editing.id ? 'PUT' : 'POST'} initial={editing} extra={editing.id ? { version: editing.version } : {}} onClose={() => setEditing(null)} specs={[{ key: 'code', required: true, maxLength: 40 }, { key: 'name', required: true, maxLength: 120 }, { key: 'parent_id', type: 'select', integer: true, options: (data.data?.items || []).filter(d => d.id !== editing.id).map(d => ({ value: d.id, label: d.name })) }, { key: 'manager_user_id', type: 'select', integer: true, options: (users.data?.items || []).map(u => ({ value: u.id, label: u.name })) }, { key: 'active', type: 'checkbox', default: true }]} />}</>;
}

export function Roles() {
  const { t } = useLocale();
  const [editing, setEditing] = useState<RecordData | null>(null);
  const data = useQuery({ queryKey: ['/core/roles'], queryFn: () => api<PageData>('/core/roles') });
  return <><PageHead title={t('roles')} subtitle="CORE"><Create onClick={() => setEditing({ name: {}, permissions: [], scope: 'own', active: true })} /></PageHead><ErrorNotice error={data.error} /><section className="panel"><Table rows={data.data?.items || []} columns={['code', 'name', 'scope', 'members', 'active']} onOpen={setEditing} /></section>{editing && <RoleEditor row={editing} onClose={() => setEditing(null)} />}</>;
}
function RoleEditor({ row, onClose }: { row: RecordData; onClose: () => void }) {
  const { t, label } = useLocale();
  const client = useQueryClient();
  const [value, setValue] = useState<RecordData>({ code: row.code || '', scope: row.scope, active: row.active, reason: '', zh: row.name.zh || '', en: row.name.en || '', th: row.name.th || '' });
  const [perms, setPerms] = useState<string[]>(row.permissions);
  const data = useQuery({ queryKey: ['/core/permissions'], queryFn: () => api<PageData>('/core/permissions') });
  const job = useMutation({ mutationFn: () => api(row.id ? `/core/roles/${row.id}` : '/core/roles', { method: row.id ? 'PUT' : 'POST', body: { code: value.code || undefined, name: { zh: value.zh, en: value.en, th: value.th }, scope: value.scope, permissions: perms, active: value.active, reason: value.reason, version: row.version } }), onSuccess: () => { void client.invalidateQueries(); onClose(); } });
  return <Drawer title={t('roles')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate(); }}><Fields value={value} onChange={setValue} specs={[...(!row.id ? [{ key: 'code', required: true }] : []), { key: 'zh', label: '中文', required: true }, { key: 'en', label: 'English', required: true }, { key: 'th', label: 'ไทย', required: true }, { key: 'scope', type: 'select', required: true, options: ['own', 'department', 'all'].map(v => ({ value: v, label: t(v) })) }, { key: 'active', type: 'checkbox' }, { key: 'reason', required: true, type: 'textarea', maxLength: 500 }]} /><h3>{t('permissions')}</h3><div className="permission-list">{data.data?.items.map(p => <label className="permission-row" key={p.code}><span>{label(p.name)}<small>{p.code}{p.sensitive ? ' · Sensitive' : ''}</small></span><input type="checkbox" checked={perms.includes(p.code)} onChange={e => setPerms(e.target.checked ? [...perms, p.code] : perms.filter(v => v !== p.code))} /></label>)}</div><ErrorNotice error={job.error || data.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}

export function Policies() {
  const { t } = useLocale();
  const [editing, setEditing] = useState<RecordData | null>(null);
  const data = useQuery({ queryKey: ['/core/approval-policies'], queryFn: () => api<PageData>('/core/approval-policies') });
  return <><PageHead title={t('policies')} subtitle="CORE" /><ErrorNotice error={data.error} /><section className="panel"><Table rows={data.data?.items || []} columns={['doc_type', 'name', 'active', 'allow_self_approve', 'version']} onOpen={setEditing} /></section>{editing && <PolicyEditor row={editing} onClose={() => setEditing(null)} />}</>;
}
function PolicyEditor({ row, onClose }: { row: RecordData; onClose: () => void }) {
  const { t, label } = useLocale();
  const client = useQueryClient();
  const [value, setValue] = useState<RecordData>({ active: row.active, allow_self_approve: row.allow_self_approve, reason: '' });
  const [levels, setLevels] = useState<RecordData[]>(row.levels);
  const roles = useQuery({ queryKey: ['/core/roles'], queryFn: () => api<PageData>('/core/roles') });
  const job = useMutation({ mutationFn: () => api(`/core/approval-policies/${row.doc_type}`, { method: 'PUT', body: { ...value, version: row.version, levels } }), onSuccess: () => { void client.invalidateQueries(); onClose(); } });
  return <Drawer title={label(row.name)} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate(); }}><Fields specs={[{ key: 'active', type: 'checkbox' }, { key: 'allow_self_approve', type: 'checkbox' }, { key: 'reason', type: 'textarea', required: true, maxLength: 500 }]} value={value} onChange={setValue} />{levels.map((level, i) => <div key={i} className="line-editor"><Fields specs={[{ key: 'min_amount', type: 'decimal', required: true }, { key: 'role_code', type: 'select', required: true, options: (roles.data?.items || []).filter(r => r.active).map(r => ({ value: r.code, label: label(r.name) })) }]} value={level} onChange={v => setLevels(levels.map((r, idx) => idx === i ? v : r))} /><button type="button" onClick={() => setLevels(levels.filter((_, idx) => idx !== i))}>{t('remove')}</button></div>)}<button type="button" onClick={() => setLevels([...levels, { min_amount: '0', role_code: '' }])}>{t('addLine')}</button><ErrorNotice error={job.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}

export function CompanySettings() {
  const { t } = useLocale();
  const [editing, setEditing] = useState(false);
  const data = useQuery({ queryKey: ['/core/settings'], queryFn: () => api('/core/settings') });
  return <><PageHead title={t('settings')} subtitle="CORE"><button onClick={() => setEditing(true)}>{t('edit')}</button></PageHead><ErrorNotice error={data.error} /><section className="panel"><Table rows={Object.entries(data.data?.values || {}).map(([code, value]) => ({ code, value }))} columns={['code', 'value']} /></section>{editing && <SettingsEditor initial={data.data?.values || {}} onClose={() => setEditing(false)} />}</>;
}
function SettingsEditor({ initial, onClose }: { initial: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const client = useQueryClient();
  const [value, setValue] = useState<RecordData>(initial);
  const [reason, setReason] = useState('');
  const job = useMutation({ mutationFn: () => api('/core/settings', { method: 'PUT', body: { values: value, reason } }), onSuccess: () => { void client.invalidateQueries(); onClose(); } });
  return <Drawer title={t('system')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate(); }}><Fields specs={Object.entries(initial).map(([key, v]) => ({ key, label: key, type: typeof v === 'boolean' ? 'checkbox' : typeof v === 'number' ? 'number' : 'text' }))} value={value} onChange={setValue} /><label className="field"><span>{t('reason')}</span><textarea required maxLength={500} value={reason} onChange={e => setReason(e.target.value)} /></label><ErrorNotice error={job.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}

export function SystemRecords({ kind }: { kind: 'audit' | 'plugins' | 'operations' }) {
  const { t } = useLocale();
  const path = kind === 'audit' ? '/core/audit' : kind === 'plugins' ? '/core/modules' : '/core/ops/health';
  const data = useQuery({ queryKey: [path], queryFn: () => api(path) });
  return <><PageHead title={t(kind)} subtitle="CORE"><Reload onClick={() => { void data.refetch(); }} /></PageHead><ErrorNotice error={data.error} /><section className="panel">{kind === 'operations' ? <><Table rows={data.data ? [{ name: 'Database', status: data.data.database.ok ? 'done' : 'rejected', value: data.data.database.version }, { name: 'Backup', status: data.data.backup.status, value: data.data.backup.at || '—' }] : []} columns={['name', 'status', 'value']} /><Table rows={data.data?.problems || []} columns={['id', 'type', 'status', 'attempts', 'last_error']} /></> : <Table rows={data.data?.items || []} columns={kind === 'audit' ? ['at', 'login', 'module', 'action', 'category', 'summary'] : ['id', 'name', 'version', 'state', 'installed_at']} />}</section></>;
}
