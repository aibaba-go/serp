import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, ApiError } from './api';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, RecordForm, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useRouteWrite(onSaved: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, method = 'POST', body }: { path: string; method?: string; body: RecordData }) => {
    const content = JSON.stringify({ path, method, body });
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: async row => {
    await client.invalidateQueries({ queryKey: ['/route'] });
    await client.invalidateQueries({ queryKey: ['/mfg'] });
    onSaved(row);
  } });
}

export function Route({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const location = useLocation();
  const revision = /^\/route\/revisions\/([1-9][0-9]*)$/.exec(location.pathname);
  const execution = /^\/route\/executions\/([1-9][0-9]*)$/.exec(location.pathname);
  if (revision) return <RouteRevision key={revision[1]} ident={revision[1]} permissions={permissions} />;
  if (execution && permissions.includes('mfg.read')) return <RouteExecution key={execution[1]} ident={execution[1]} permissions={permissions} />;
  if (location.pathname === '/route') return <RouteList permissions={permissions} />;
  if (location.pathname === '/route/resources') return <Resources permissions={permissions} />;
  if (location.pathname === '/route/executions' && permissions.includes('mfg.read')) return <Executions />;
  if (location.pathname === '/route/load' && permissions.includes('mfg.read')) return <RouteLoad />;
  return <div className="empty">{t('noAccess')}</div>;
}

function RouteNav({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  return <div className="toolbar"><Link className="button" to="/route">{t('routingRevisions')}</Link><Link className="button" to="/route/resources">{t('resources')}</Link>{permissions.includes('mfg.read') && <><Link className="button" to="/route/executions">{t('routeExecutions')}</Link><Link className="button" to="/route/load">{t('resourceLoad')}</Link></>}</div>;
}

function RouteList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [q, setQ] = useState(''), [status, setStatus] = useState(''), [offset, setOffset] = useState(0);
  const path = `/route/revisions?q=${encodeURIComponent(q)}&status=${status}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/route', 'revisions', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <><PageHead title={t('route')} subtitle={t('routeIntro')}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('route.write') && <Create onClick={() => setEditing(true)} />}</PageHead><RouteNav permissions={permissions} />
    <div className="toolbar"><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><select aria-label={t('status')} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['draft', 'pending', 'published', 'inactive', 'rejected'].map(s => <option key={s} value={s}>{t(s)}</option>)}</select></div>
    <ErrorNotice error={data.error} /><Table rows={(data.data?.items || []).map(r => ({ ...r, product_name: r.product.name }))} columns={['code', 'product_name', 'revision', 'status']} onOpen={row => navigate(`/route/revisions/${row.id}`)} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    {editing && <RouteEditor onClose={() => setEditing(false)} onSaved={row => navigate(`/route/revisions/${row.id}`)} />}</>;
}

const newOperation = () => ({ key: crypto.randomUUID(), name: '', resource_id: '', setup_minutes: '0', unit_minutes: '0' });
function RouteEditor({ doc, onClose, onSaved }: { doc?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const [version] = useState(doc?.version);
  const [value, setValue] = useState<RecordData>({ code: doc?.code || '', product_id: doc?.product_id || '', note: doc?.note || '' });
  const [ops, setOps] = useState<RecordData[]>(doc?.operations || [newOperation()]);
  const [q, setQ] = useState(''), [offset, setOffset] = useState(0), [resourceQ, setResourceQ] = useState(''), [resourceOffset, setResourceOffset] = useState(0);
  const productsPath = `/master/products?active=true&q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const products = useQuery({ queryKey: ['/master/products', productsPath], queryFn: ({ signal }) => api<PageData>(productsPath, { signal }), enabled: !doc });
  const resourcesPath = `/route/resources?active=true&q=${encodeURIComponent(resourceQ)}&limit=50&offset=${resourceOffset}`;
  const resources = useQuery({ queryKey: ['/route', 'resources', resourcesPath], queryFn: ({ signal }) => api<PageData>(resourcesPath, { signal }) });
  const selected = (doc?.operations || []).map((op: RecordData) => ({ id: op.resource_id, code: op.resource_code, name: op.resource_name }));
  const options = [...new Map([...selected, ...(resources.data?.items || [])].map(row => [row.id, row])).values()].map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` }));
  const job = useRouteWrite(row => { onSaved(row); onClose(); });
  return <Drawer title={t(doc ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    const body = { ...(doc ? { version } : { code: value.code, product_id: Number(value.product_id) }), note: value.note || null,
      operations: ops.map(op => Object.fromEntries(['key', 'name', 'resource_id', 'setup_minutes', 'unit_minutes'].map(key => [key, key === 'resource_id' ? Number(op[key]) : op[key]]))) };
    job.mutate({ path: doc ? `/route/revisions/${doc.id}` : '/route/revisions', method: doc ? 'PUT' : 'POST', body });
  }}>
    {!doc && <><label className="field"><span>{t('findProduct')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={products.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></>}
    <Fields specs={[...(!doc ? [{ key: 'code', required: true, maxLength: 60 }, { key: 'product_id', label: t('outputProduct'), type: 'select' as const, required: true, integer: true, options: (products.data?.items || []).filter(row => row.kind !== 'service').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) }] : []), { key: 'note', type: 'textarea', maxLength: 1000 }]} value={value} onChange={setValue} />
    <label className="field"><span>{t('findResource')}</span><input value={resourceQ} onChange={e => { setResourceQ(e.target.value); setResourceOffset(0); }} /></label><Pagination total={resources.data?.total || 0} offset={resourceOffset} limit={50} setOffset={setResourceOffset} />
    {ops.map((op, index) => <section className="panel" key={op.key}><h3>{t('operation')} {index + 1}</h3><Fields specs={[{ key: 'name', label: t('operationName'), required: true, maxLength: 200 }, { key: 'resource_id', type: 'select', required: true, integer: true, options }, { key: 'setup_minutes', type: 'decimal', required: true }, { key: 'unit_minutes', type: 'decimal', required: true }]} value={op} onChange={next => setOps(ops.map((v, i) => i === index ? next : v))} /><button type="button" onClick={() => setOps(ops.filter((_, i) => i !== index))}>{t('remove')}</button></section>)}
    <button type="button" disabled={ops.length >= 100} onClick={() => setOps([...ops, newOperation()])}>{t('addOperation')}</button><p className="muted">{t('routeFrozenHint')}</p><ErrorNotice error={products.error || resources.error || job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t(job.isPending ? 'loading' : 'save')}</button></div></form></Drawer>;
}

function RouteRevision({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t, label } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false), [action, setAction] = useState('');
  const data = useQuery({ queryKey: ['/route', 'revision', ident], queryFn: ({ signal }) => api<RecordData>(`/route/revisions/${ident}`, { signal }) });
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  return <><PageHead title={`${doc.code} · R${doc.revision}`} subtitle={`${doc.product.code} · ${label(doc.product.name)}`}><Link className="button" to="/route">{t('routingRevisions')}</Link><Reload onClick={() => { void data.refetch(); }} />
    {permissions.includes('route.write') && ['draft', 'rejected'].includes(doc.status) && <button onClick={() => setEditing(true)}>{t('edit')}</button>}
    {permissions.includes('route.write') && doc.status === 'draft' && <button onClick={() => setAction('submit')}>{t('submit')}</button>}
    {permissions.includes('route.write') && ['published', 'inactive'].includes(doc.status) && <button onClick={() => setAction('derive')}>{t('deriveRevision')}</button>}
    {permissions.includes('route.publish') && doc.status === 'published' && <button onClick={() => setAction('retire')}>{t('retireRevision')}</button>}</PageHead>
    <Status value={doc.status} /><p className="muted">{t('routeFrozenHint')}</p>{doc.source_revision_id && <Link to={`/route/revisions/${doc.source_revision_id}`}>{t('sourceRevision')} #{doc.source_revision_id}</Link>}{doc.note && <p>{doc.note}</p>}{doc.reason && <p>{doc.reason}</p>}<ErrorNotice error={data.error} />
    <section className="panel"><h2>{t('routingOperations')}</h2><Table rows={doc.operations} columns={['name', 'resource_code', 'resource_name', 'setup_minutes', 'unit_minutes', ...(permissions.includes('field.cost') ? ['hourly_rate'] : [])]} /></section>
    {editing && <RouteEditor doc={doc} onClose={() => setEditing(false)} onSaved={() => { void data.refetch(); }} />}
    {action && <RouteRevisionAction doc={doc} action={action} onClose={() => setAction('')} onSaved={row => { if (action === 'derive') navigate(`/route/revisions/${row.id}`); }} />}</>;
}

function RouteRevisionAction({ doc, action, onClose, onSaved }: { doc: RecordData; action: string; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale(); const [value, setValue] = useState<RecordData>({ reason: '' });
  const title = t(action === 'derive' ? 'deriveRevision' : action === 'retire' ? 'retireRevision' : 'submit');
  const job = useRouteWrite(row => { onSaved(row); onClose(); });
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/route/revisions/${doc.id}/${action}`, body: { version: doc.version, ...(action !== 'submit' ? { reason: value.reason } : {}) } }); }}><p>{doc.code} · R{doc.revision}</p>{action !== 'submit' && <Fields specs={[{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }]} value={value} onChange={setValue} />}<ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : title}</button></div></form></Drawer>;
}

function Resources({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(); const [editing, setEditing] = useState<RecordData | null>(null), [q, setQ] = useState(''), [offset, setOffset] = useState(0);
  const path = `/route/resources?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/route', 'resources', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const specs: FieldSpec[] = [{ key: 'code', required: true, maxLength: 60 }, { key: 'name', required: true, maxLength: 200 }, { key: 'daily_minutes', type: 'decimal', required: true, default: '480' }, ...(permissions.includes('field.cost') ? [{ key: 'hourly_rate', type: 'decimal' as const, nullable: true }] : []), { key: 'active', type: 'checkbox', default: true }];
  return <><PageHead title={t('resources')} subtitle={t('resourceRateHint')}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('route.write') && <Create onClick={() => setEditing({})} />}</PageHead><RouteNav permissions={permissions} /><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={['code', 'name', 'daily_minutes', 'active', ...(permissions.includes('field.cost') ? ['hourly_rate'] : [])]} onOpen={permissions.includes('route.write') && permissions.includes('field.cost') ? setEditing : undefined} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    {editing && <RecordForm title={t(editing.id ? 'edit' : 'create')} specs={specs} initial={editing} extra={editing.id ? { version: editing.version } : {}} path={editing.id ? `/route/resources/${editing.id}` : '/route/resources'} method={editing.id ? 'PUT' : 'POST'} onClose={() => setEditing(null)} />}</>;
}

function Executions() {
  const { t } = useLocale(); const navigate = useNavigate(); const [offset, setOffset] = useState(0);
  const path = `/route/executions?limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/route', 'executions', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <><PageHead title={t('routeExecutions')} subtitle={t('routeExecutionHint')}><Link className="button" to="/route">{t('routingRevisions')}</Link><Link className="button" to="/mfg">{t('mfg')}</Link><Reload onClick={() => { void data.refetch(); }} /></PageHead><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={['number', 'code', 'revision', 'qty', 'start_date', 'due_date']} onOpen={row => navigate(`/route/executions/${row.order_id}`)} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></>;
}

function RouteExecution({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(); const [action, setAction] = useState('');
  const data = useQuery({ queryKey: ['/route', 'execution', ident], queryFn: ({ signal }) => api<RecordData>(`/route/executions/${ident}`, { signal }) });
  const order = useQuery({ queryKey: ['/mfg', 'basis', ident], queryFn: ({ signal }) => api<RecordData>(`/mfg/orders/${ident}`, { signal }) });
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const executable = permissions.includes('route.execute') && permissions.includes('mfg.execute') && ['released', 'partial'].includes(order.data?.status);
  return <><PageHead title={`${doc.number} · ${doc.code} R${doc.revision}`} subtitle={t('routeExecutionHint')}><Link className="button" to="/route/executions">{t('routeExecutions')}</Link><Link className="button" to={`/mfg/orders/${doc.order_id}`}>{t('mfg')}</Link><Reload onClick={() => { void data.refetch(); void order.refetch(); }} />{executable && <><button onClick={() => setAction('report')}>{t('reportProduction')}</button><button onClick={() => setAction('reverse')}>{t('reverseReport')}</button></>}</PageHead><ErrorNotice error={data.error || order.error} />
    <section className="panel"><h2>{t('frozenOperations')}</h2><OperationTable doc={doc} permissions={permissions} /></section><ReportTable doc={doc} permissions={permissions} />{action && <ReportAction doc={doc} action={action} onClose={() => setAction('')} />}</>;
}

function OperationTable({ doc, permissions }: { doc: RecordData; permissions: string[] }) {
  return <Table rows={doc.operations} columns={['name', 'resource_code', 'good_qty', 'scrap_qty', 'minutes', 'planned_minutes', ...(permissions.includes('field.cost') ? ['hourly_rate'] : [])]} />;
}
function ReportTable({ doc, permissions }: { doc: RecordData; permissions: string[] }) {
  const { t } = useLocale(); const [offset, setOffset] = useState(0);
  const rows = doc.reports.slice(offset, offset + 50).map((report: RecordData) => {
    const row: RecordData = { ...report, operation_key: doc.operations.find((op: RecordData) => op.key === report.operation_key)?.name || report.operation_key, rework: t(report.rework ? 'yes' : 'no') };
    if (report.reverses_id) for (const key of ['good_qty', 'scrap_qty', 'minutes', 'value']) {
      if (row[key] != null && !/^0(\.0+)?$/.test(String(row[key]))) row[key] = `-${row[key]}`;
    }
    return row;
  });
  return <section className="panel"><h2>{t('immutableReports')}</h2><Table rows={rows} columns={['id', 'operation_key', 'good_qty', 'scrap_qty', 'minutes', 'rework', 'reverses_id', 'reason', ...(permissions.includes('field.cost') ? ['value'] : [])]} /><Pagination total={doc.reports.length} offset={offset} limit={50} setOffset={setOffset} /></section>;
}
function ReportAction({ doc, action, onClose }: { doc: RecordData; action: string; onClose: () => void }) {
  const { t } = useLocale(); const [value, setValue] = useState<RecordData>({ operation_key: '', good_qty: '0', scrap_qty: '0', minutes: '0', rework: false, reason: '', report_id: '' });
  const title = t(action === 'report' ? 'reportProduction' : 'reverseReport');
  const job = useRouteWrite(onClose);
  const specs: FieldSpec[] = action === 'report' ? [{ key: 'operation_key', type: 'select', required: true, options: doc.operations.map((op: RecordData) => ({ value: op.key, label: op.name })) }, { key: 'good_qty', type: 'decimal', required: true }, { key: 'scrap_qty', type: 'decimal', required: true }, { key: 'minutes', type: 'decimal', required: true }, { key: 'rework', type: 'checkbox' }, { key: 'reason', type: 'textarea', required: !!value.rework || !/^0(\.0+)?$/.test(value.scrap_qty), maxLength: 1000 }]
    : [{ key: 'report_id', type: 'select', integer: true, required: true, options: doc.reports.filter((row: RecordData) => !row.reverses_id && !doc.reports.some((r: RecordData) => r.reverses_id === row.id)).map((r: RecordData) => ({ value: r.id, label: `#${r.id} · ${r.operation_key} · ${r.good_qty}` })) }, { key: 'reason', type: 'textarea', required: true, maxLength: 1000 }];
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/route/executions/${doc.order_id}/${action}`, body: { version: doc.version, ...(action === 'report' ? { operation_key: value.operation_key, good_qty: value.good_qty, scrap_qty: value.scrap_qty, minutes: value.minutes, rework: value.rework, reason: value.reason || null } : { report_id: Number(value.report_id), reason: value.reason }) } }); }}><p>{doc.number} · {t('version')} {doc.version}</p><Fields specs={specs} value={value} onChange={setValue} /><p className="muted">{t('routeReportHint')}</p><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : title}</button></div></form></Drawer>;
}

export function RouteOrderPanel({ doc, permissions }: { doc: RecordData; permissions: string[] }) {
  const { t } = useLocale(); const [binding, setBinding] = useState(false);
  const data = useQuery({ queryKey: ['/route', 'execution', String(doc.id)], queryFn: ({ signal }) => api<RecordData>(`/route/executions/${doc.id}`, { signal }), retry: false });
  const absent = data.error instanceof ApiError && data.error.status === 404;
  return <section className="panel"><h2>{t('frozenOperations')}</h2>{data.data ? <><OperationTable doc={data.data} permissions={permissions} /><Link className="button" to={`/route/executions/${doc.id}`}>{t('routeExecutions')}</Link></> : <><ErrorNotice error={!absent ? data.error : null} /><p className="muted">{t(data.isPending ? 'loading' : 'routingNotBound')}</p>{absent && ['draft', 'rejected'].includes(doc.status) && permissions.includes('route.write') && permissions.includes('mfg.write') && <button onClick={() => setBinding(true)}>{t('bindRouting')}</button>}</>}{binding && <BindRouting doc={doc} onClose={() => setBinding(false)} />}</section>;
}
function BindRouting({ doc, onClose }: { doc: RecordData; onClose: () => void }) {
  const { t } = useLocale(); const [value, setValue] = useState<RecordData>({ revision_id: '' }), [q, setQ] = useState(''), [offset, setOffset] = useState(0);
  const path = `/route/revisions?product_id=${doc.product_id}&status=published&q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/route', 'binding', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const job = useRouteWrite(onClose);
  return <Drawer title={t('bindRouting')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/route/executions/${doc.id}/bind`, body: { revision_id: Number(value.revision_id), order_version: doc.version } }); }}><label className="field"><span>{t('search')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /><Fields specs={[{ key: 'revision_id', label: t('routingRevision'), type: 'select', required: true, integer: true, options: (data.data?.items || []).map(r => ({ value: r.id, label: `${r.code} · R${r.revision}` })) }]} value={value} onChange={setValue} /><p className="muted">{t('routeFrozenHint')}</p><ErrorNotice error={data.error || job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : t('bindRouting')}</button></div></form></Drawer>;
}

function RouteLoad() {
  const { t } = useLocale(); const today = new Date().toISOString().slice(0, 10); const [value, setValue] = useState<RecordData>({ start: today, end: today });
  const [range, setRange] = useState<RecordData>(value);
  const path = `/route/load?start=${range.start}&end=${range.end}`;
  const data = useQuery({ queryKey: ['/route', 'load', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <><PageHead title={t('resourceLoad')} subtitle={t('resourceLoadHint')}><Link className="button" to="/route">{t('routingRevisions')}</Link></PageHead><form onSubmit={e => { e.preventDefault(); setRange({ ...value }); void data.refetch(); }}><Fields specs={[{ key: 'start', label: t('start_date'), type: 'date', required: true }, { key: 'end', label: t('end_date'), type: 'date', required: true }]} value={value} onChange={setValue} /><button>{t('calculate')}</button></form><ErrorNotice error={data.error} /><Table rows={(data.data?.items || []).map(r => ({ ...r, overloaded: t(r.overloaded ? 'yes' : 'no'), order_ids: r.order_ids.join(', ') }))} columns={['resource_code', 'date', 'daily_minutes', 'planned_minutes', 'reported_minutes', 'remaining_minutes', 'overloaded', 'order_ids']} /></>;
}
