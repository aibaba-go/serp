import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import { RouteOrderPanel } from './Route';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useMfgWrite(onSaved: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({
    mutationFn: ({ path, body }: { path: string; body: RecordData }) => {
      const content = JSON.stringify({ path, body });
      if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
      return api<RecordData>(path, { method: 'POST', body, key: submission.current.key });
    },
    onSuccess: async row => {
      client.setQueryData(['/mfg', 'order', String(row.id)], row);
      await client.invalidateQueries({ queryKey: ['/mfg'] });
      await client.invalidateQueries({ queryKey: ['/plan'] });
      await client.invalidateQueries({ queryKey: ['/stock'] });
      onSaved(row);
    },
  });
}

export function Mfg({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const location = useLocation();
  const match = /^\/mfg\/orders\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <MfgDetail key={match[1]} ident={match[1]} permissions={permissions} />;
  if (location.pathname !== '/mfg') return <div className="empty">{t('noAccess')}</div>;
  return <MfgList permissions={permissions} />;
}

function MfgList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/mfg/orders?q=${encodeURIComponent(q)}&status=${status}&offset=${offset}&limit=50`;
  const data = useQuery({ queryKey: ['/mfg', 'list', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <>
    <PageHead title={t('mfg')} subtitle={t('mfgIntro')}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('mfg.write') && permissions.includes('bom.read') && <Create onClick={() => setEditing(true)} />}</PageHead>
    <p className="muted">{t('mfgBoundary')}</p>
    <div className="toolbar"><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><select aria-label={t('status')} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['draft', 'pending', 'released', 'partial', 'done', 'closed', 'cancelled', 'rejected'].map(s => <option key={s} value={s}>{t(s === 'released' ? 'productionReleased' : s)}</option>)}</select></div>
    <ErrorNotice error={data.error} />
    {data.isPending ? <div className="empty">{t('loading')}</div> : <Table rows={(data.data?.items || []).map(row => ({ ...row, status: row.status === 'released' ? 'productionReleased' : row.status, product_name: row.snapshot.product.name }))} columns={['number', 'product_name', 'qty', 'completed_qty', 'due_date', 'status']} onOpen={row => navigate(`/mfg/orders/${row.id}`)} />}
    <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    {editing && <MfgEditor permissions={permissions} onClose={() => setEditing(false)} onSaved={row => navigate(`/mfg/orders/${row.id}`)} />}
  </>;
}

function MfgEditor({ permissions, onClose, onSaved }: { permissions: string[]; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const today = new Date().toISOString().slice(0, 10);
  const [value, setValue] = useState<RecordData>({ bom_revision_id: '', qty: '', batches: 1, location_id: '', start_date: today, due_date: today, note: '' });
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/bom?status=published&q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const boms = useQuery({ queryKey: ['/bom', 'mfg', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }), enabled: permissions.includes('stock.read') });
  const job = useMfgWrite(onSaved);
  return <Drawer title={t('createProductionDraft')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: '/mfg/orders', body: { ...value, bom_revision_id: Number(value.bom_revision_id), location_id: Number(value.location_id) } }); }}>
    <label className="field"><span>{t('searchBom')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label>
    <Pagination total={boms.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    <Fields specs={[
      { key: 'bom_revision_id', type: 'select', required: true, integer: true, options: (boms.data?.items || []).map(row => ({ value: row.id, label: `${row.code} · R${row.revision} · ${label(row.product_name)}` })) },
      { key: 'location_id', type: permissions.includes('stock.read') ? 'select' : 'number', integer: true, min: 1, required: true, options: (locations.data?.items || []).filter(row => row.active && row.usable && row.kind === 'internal').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) },
      { key: 'qty', type: 'decimal', required: true }, { key: 'batches', type: 'number', integer: true, min: 1, max: 1000000, required: true },
      { key: 'start_date', type: 'date', required: true }, { key: 'due_date', type: 'date', required: true }, { key: 'note', type: 'textarea', maxLength: 1000 },
    ]} value={value} onChange={setValue} />
    <p className="muted">{t('mfgFrozenHint')}</p><ErrorNotice error={boms.error || locations.error || job.error} />
    <div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t(job.isPending ? 'loading' : 'save')}</button></div>
  </form></Drawer>;
}

type Action = 'submit' | 'reserve' | 'issue' | 'return' | 'finish' | 'cancel' | 'close';
const actionLabels: Record<Action, string> = { submit: 'submit', reserve: 'reserveMaterials', issue: 'issueMaterials', return: 'returnMaterials', finish: 'postCompletion', cancel: 'cancelProduction', close: 'closeProduction' };

function MfgDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t, label } = useLocale();
  const [action, setAction] = useState<Action | null>(null);
  const [offset, setOffset] = useState(0);
  const data = useQuery({ queryKey: ['/mfg', 'order', ident], queryFn: ({ signal }) => api<RecordData>(`/mfg/orders/${ident}`, { signal }) });
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const open = ['released', 'partial'].includes(doc.status);
  const actions: Action[] = [
    ...(permissions.includes('mfg.write') && ['draft', 'rejected'].includes(doc.status) ? ['submit' as const] : []),
    ...(permissions.includes('mfg.execute') && open ? ['reserve', 'issue', 'return', 'finish'] as Action[] : []),
    ...(permissions.includes('mfg.write') && ['draft', 'rejected', 'pending', 'released'].includes(doc.status) ? ['cancel' as const] : []),
    ...(permissions.includes('mfg.execute') && doc.status === 'partial' ? ['close' as const] : []),
  ];
  return <>
    <PageHead title={doc.number} subtitle={`${doc.snapshot.product.code} · ${label(doc.snapshot.product.name)}`}><Link className="button" to="/mfg">{t('mfg')}</Link><Reload onClick={() => { void data.refetch(); }} />{actions.map(choice => <button key={choice} onClick={() => setAction(choice)}>{t(actionLabels[choice])}</button>)}</PageHead>
    <ErrorNotice error={data.error} />{doc.status === 'released' ? <span className="status">{t('productionReleased')}</span> : <Status value={doc.status} />}
    <p className="muted">{t('mfgBoundary')}</p><p>{t('qty')}: {doc.qty} {doc.snapshot.product.uom_code} · {t('completed_qty')}: {doc.completed_qty} · {doc.start_date} → {doc.due_date}</p>
    {doc.plan_suggestion_id && <p>{t('plan_suggestion_id')}: #{doc.plan_suggestion_id}</p>}{doc.reason && <p>{t('reason')}: {doc.reason}</p>}
    {permissions.includes('route.read') && permissions.includes('mfg.read') && <RouteOrderPanel doc={doc} permissions={permissions} />}
    <section className="panel"><h2>{t('productionMaterials')}</h2><Table rows={doc.materials} columns={['code', 'name', 'uom_code', 'planned_qty', 'reserved_qty', 'issued_qty', 'allocated_qty', ...(permissions.includes('field.cost') ? ['standard_cost'] : [])]} /></section>
    <section className="panel"><h2>{t('materialMovements')}</h2><Table rows={doc.movements.slice(offset, offset + 50)} columns={['id', 'material_id', 'kind', 'qty', 'issue_id', 'lot_code', 'supplemental', 'reason', 'stock_move_id', ...(permissions.includes('field.cost') ? ['value'] : [])]} /><Pagination total={doc.movements.length} offset={offset} limit={50} setOffset={setOffset} /></section>
    <section className="panel"><h2>{t('productionReceipts')}</h2><Table rows={doc.receipts} columns={['number', 'qty', 'lot_code', 'stock_move_id', ...(permissions.includes('field.cost') ? ['material_value', 'stock_value'] : [])]} />{permissions.includes('field.cost') && <p>{t('unallocated_material_value')}: {doc.unallocated_material_value}</p>}</section>
    <section className="panel"><h2>{t('materialAllocations')}</h2><Table rows={doc.allocations} columns={['receipt_id', 'issue_id', 'qty', ...(permissions.includes('field.cost') ? ['value'] : [])]} /></section>
    <section className="panel"><h2>{t('frozenSnapshot')}</h2><p className="muted">{t('mfgFrozenHint')}</p><FrozenTree tree={doc.snapshot} /></section>
    {action && <MfgAction doc={doc} action={action} permissions={permissions} onClose={() => setAction(null)} />}
  </>;
}

function FrozenTree({ tree }: { tree: RecordData }) {
  const { t, label } = useLocale();
  return <details open><summary>{tree.code} · R{tree.revision} · {label(tree.product.name)} · {t('base_qty')}: {tree.base_qty} {tree.product.uom_code}</summary><Table rows={tree.lines.map((row: RecordData) => ({ ...row, code: row.product.code, name: row.product.name, uom_code: row.product.uom_code }))} columns={['key', 'code', 'name', 'qty', 'uom_code', 'loss_type', 'loss_rate', 'fixed_qty']} />{tree.lines.filter((row: RecordData) => row.child).map((row: RecordData) => <FrozenTree key={row.key} tree={row.child} />)}</details>;
}

function MfgAction({ doc, action, permissions, onClose }: { doc: RecordData; action: Action; permissions: string[]; onClose: () => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>({ qty: '', material_id: '', issue_id: '', lot_code: '', supplemental: false, reason: '', to_location_id: doc.location_id });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }), enabled: action === 'finish' && permissions.includes('stock.read') });
  const specs: FieldSpec[] = [
    ...(action === 'issue' ? [{ key: 'material_id', type: 'select' as const, integer: true, required: true, options: doc.materials.map((row: RecordData) => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) }] : []),
    ...(action === 'return' ? [{ key: 'issue_id', type: 'select' as const, integer: true, required: true, options: doc.movements.filter((row: RecordData) => row.kind === 'issue').map((row: RecordData) => ({ value: row.id, label: `#${row.id} · ${row.qty} · ${row.lot_code || '—'}` })) }] : []),
    ...(action === 'finish' ? [{ key: 'to_location_id', type: permissions.includes('stock.read') ? 'select' as const : 'number' as const, integer: true, min: 1, required: true, options: (locations.data?.items || []).filter(row => row.active && (row.kind === 'quality' || row.kind === 'internal' && row.usable)).map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) }] : []),
    ...(['issue', 'return', 'finish'].includes(action) ? [{ key: 'qty', type: 'decimal' as const, required: true }] : []),
    ...(['issue', 'finish'].includes(action) ? [{ key: 'lot_code', maxLength: 100 }] : []),
    ...(action === 'issue' ? [{ key: 'supplemental', type: 'checkbox' as const }] : []),
    ...(['return', 'cancel', 'close'].includes(action) || action === 'issue' ? [{ key: 'reason', type: 'textarea' as const, maxLength: 1000, required: action !== 'issue' || !!value.supplemental }] : []),
  ];
  const job = useMfgWrite(onClose);
  const title = t(actionLabels[action]);
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    const body: RecordData = { version: doc.version };
    if (['issue', 'return', 'finish'].includes(action)) body.qty = value.qty;
    if (action === 'issue') Object.assign(body, { material_id: Number(value.material_id), lot_code: value.lot_code || null, supplemental: value.supplemental, reason: value.reason || null });
    if (action === 'finish') Object.assign(body, { lot_code: value.lot_code || null, to_location_id: Number(value.to_location_id) });
    if (action === 'return') body.issue_id = Number(value.issue_id);
    if (['return', 'cancel', 'close'].includes(action)) body.reason = value.reason;
    job.mutate({ path: `/mfg/orders/${doc.id}/${action}`, body });
  }}><p>{doc.number} · {t('version')} {doc.version}</p><Fields specs={specs} value={value} onChange={setValue} /><p className="muted">{t(action === 'finish' ? 'mfgCompletionHint' : 'mfgActionHint')}</p><ErrorNotice error={locations.error || job.error} /><div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : title}</button></div></form></Drawer>;
}
