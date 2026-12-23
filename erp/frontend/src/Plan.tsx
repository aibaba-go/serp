import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ApiError, api } from './api';
import { useLocale } from './i18n';
import { Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function usePlanWrite(onSaved: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({
    mutationFn: ({ path, body }: { path: string; body: RecordData }) => {
      const content = JSON.stringify({ path, body });
      if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
      return api<RecordData>(path, { method: 'POST', body, key: submission.current.key });
    },
    onSuccess: async row => { await client.invalidateQueries({ queryKey: ['/plan'] }); await client.invalidateQueries({ queryKey: ['/purchase/orders'] }); await client.invalidateQueries({ queryKey: ['/mfg'] }); onSaved(row); },
  });
}

export function Plan({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const location = useLocation();
  const match = /^\/plan\/runs\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <PlanDetail key={match[1]} ident={match[1]} permissions={permissions} />;
  if (location.pathname !== '/plan') return <div className="empty">{t('noAccess')}</div>;
  return <PlanList permissions={permissions} />;
}

function PlanList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [tab, setTab] = useState<'runs' | 'demands' | 'policies'>('runs');
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<RecordData | null>(null);
  const [running, setRunning] = useState(false);
  const path = `/plan/${tab}?limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/plan', 'list', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <>
    <PageHead title={t('plan')} subtitle={t('planIntro')}><Reload onClick={() => { void data.refetch(); }} />
      {permissions.includes('plan.run') && <button className="primary" onClick={() => setRunning(true)}>{t('calculateMrp')}</button>}
      {tab !== 'runs' && permissions.includes('plan.write') && <button onClick={() => setEditing({})}>{t('create')}</button>}
    </PageHead>
    <p className="muted">{t('planBoundary')}</p>
    <div className="tabs">{(['runs', 'demands', 'policies'] as const).map(choice => <button key={choice} className={tab === choice ? 'active' : ''} onClick={() => { setTab(choice); setOffset(0); }}>{t(choice === 'runs' ? 'planningRuns' : choice === 'demands' ? 'demandPool' : 'planningPolicies')}</button>)}</div>
    <ErrorNotice error={data.error} />
    {data.isPending ? <div className="empty">{t('loading')}</div> : <Table rows={data.data?.items || []} columns={tab === 'runs' ? ['id', 'location_id', 'start_date', 'end_date', 'status'] : tab === 'demands' ? ['source_key', 'source_version', 'kind', 'product_id', 'location_id', 'due_date', 'qty', 'delivered_qty', 'active'] : ['product_id', 'location_id', 'supply_kind', 'strategy', 'bom_revision_id', 'min_qty', 'max_qty', 'multiple_qty']} onOpen={tab === 'runs' ? row => navigate(`/plan/runs/${row.id}`) : permissions.includes('plan.write') ? setEditing : undefined} />}
    <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    {editing && tab !== 'runs' && <PlanEditor mode={tab} doc={editing} permissions={permissions} onClose={() => setEditing(null)} />}
    {running && <PlanRun permissions={permissions} onClose={() => setRunning(false)} onSaved={row => navigate(`/plan/runs/${row.id}`)} />}
  </>;
}

function useLocations(permissions: string[]) {
  const { label } = useLocale();
  const data = useQuery({ queryKey: ['/stock/locations'], queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }), enabled: permissions.includes('stock.read') });
  return { ...data, options: (data.data?.items || []).filter(row => row.active && row.usable && row.kind === 'internal').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) };
}

function PlanRun({ permissions, initial, onClose, onSaved }: { permissions: string[]; initial?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale();
  const today = new Date().toISOString().slice(0, 10);
  const [value, setValue] = useState<RecordData>(() => ({ location_id: initial?.location_id || '', start_date: initial?.start_date || today, end_date: initial?.end_date || today, include_sales: initial?.include_sales || false, include_purchase: initial?.include_purchase || false, include_project: initial?.include_project || false }));
  const locations = useLocations(permissions);
  const job = usePlanWrite(onSaved);
  return <Drawer title={t('calculateMrp')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: '/plan/runs', body: { ...value, location_id: Number(value.location_id) } }); }}>
    <Fields specs={[
      { key: 'location_id', type: permissions.includes('stock.read') ? 'select' : 'number', integer: true, required: true, min: 1, options: locations.options },
      { key: 'start_date', type: 'date', required: true }, { key: 'end_date', type: 'date', required: true },
      ...(permissions.includes('trade.read') ? [{ key: 'include_sales', type: 'checkbox' as const }] : []),
      ...(permissions.includes('purchase.read') ? [{ key: 'include_purchase', type: 'checkbox' as const }] : []),
      ...(permissions.includes('project.read') ? [{ key: 'include_project', type: 'checkbox' as const }] : []),
    ]} value={value} onChange={setValue} />
    <p className="muted">{t('adapterHint')}</p><p className="muted">{t('forecastMatchHint')}</p><ErrorNotice error={locations.error || job.error} />
    <div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t(job.isPending ? 'loading' : 'calculateMrp')}</button></div>
  </form></Drawer>;
}

function PlanEditor({ mode, doc, permissions, onClose }: { mode: 'demands' | 'policies'; doc: RecordData; permissions: string[]; onClose: () => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>(() => mode === 'demands' ? { source_key: doc.source_key || '', source_version: doc.id ? doc.source_version + 1 : 1, kind: doc.kind || 'firm', product_id: doc.product_id || '', location_id: doc.location_id || '', due_date: doc.due_date || '', qty: doc.qty || '', delivered_qty: doc.delivered_qty || '0', customer_key: doc.customer_key || '', forecast_group: doc.forecast_group || '', business_key: doc.business_key || '', active: doc.active ?? true } : { product_id: doc.product_id || '', location_id: doc.location_id || '', supply_kind: doc.supply_kind || 'purchase', strategy: doc.strategy || 'MTS', bom_revision_id: doc.bom_revision_id || '', min_qty: doc.min_qty || '0', max_qty: doc.max_qty || '0', min_lot_qty: doc.min_lot_qty || '0', multiple_qty: doc.multiple_qty || '0', batch_qty: doc.batch_qty || '0', lead_days: doc.lead_days || 0, weekdays: doc.weekdays || [0, 1, 2, 3, 4] });
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/master/products?active=true&q=${encodeURIComponent(q)}&limit=100&offset=${offset}`;
  const products = useQuery({ queryKey: ['/master/products', path], queryFn: ({ signal }) => api<PageData>(path, { signal }), enabled: !doc.id && permissions.includes('master.read') });
  const locations = useLocations(permissions);
  const [bomOffset, setBomOffset] = useState(0);
  const bomPath = `/bom?status=published&product_id=${value.product_id}&limit=50&offset=${bomOffset}`;
  const boms = useQuery({ queryKey: ['/bom', 'plan', bomPath], queryFn: ({ signal }) => api<PageData>(bomPath, { signal }), enabled: mode === 'policies' && value.supply_kind === 'manufacture' && !!value.product_id && permissions.includes('bom.read') });
  const bomOptions = (boms.data?.items || []).map(row => ({ value: row.id, label: `${row.code} · R${row.revision} · ${label(row.product_name)}` }));
  if (value.bom_revision_id && !bomOptions.some(row => row.value === value.bom_revision_id)) bomOptions.push({ value: value.bom_revision_id, label: `#${value.bom_revision_id}` });
  const identity: FieldSpec[] = doc.id ? [] : [
    { key: 'product_id', type: permissions.includes('master.read') ? 'select' : 'number', integer: true, min: 1, required: true, options: (products.data?.items || []).filter(row => row.kind !== 'service').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) },
    { key: 'location_id', type: permissions.includes('stock.read') ? 'select' : 'number', integer: true, min: 1, required: true, options: locations.options },
  ];
  const specs: FieldSpec[] = mode === 'demands' ? [
    ...(!doc.id ? [{ key: 'source_key', required: true, maxLength: 100 }, { key: 'kind', type: 'select' as const, required: true, options: ['forecast', 'schedule', 'firm', 'project'].map(kind => ({ value: kind, label: t(kind) })) }] : []),
    ...identity, { key: 'source_version', type: 'number', required: true, min: 1 }, { key: 'due_date', label: t('requiredDate'), type: 'date', required: true }, { key: 'qty', type: 'decimal', required: true }, { key: 'delivered_qty', type: 'decimal', required: true },
    { key: 'customer_key', maxLength: 100 }, { key: 'forecast_group', maxLength: 100 }, { key: 'business_key', maxLength: 100 }, { key: 'active', type: 'checkbox' },
  ] : [...identity,
    { key: 'supply_kind', type: 'select', required: true, options: ['purchase', 'manufacture'].map(kind => ({ value: kind, label: t(kind) })) },
    { key: 'strategy', type: 'select', required: true, options: ['MTS', 'MTO', 'ATO', 'ETO', 'CTO'].map(strategy => ({ value: strategy, label: strategy })) },
    ...(value.supply_kind === 'manufacture' ? [{ key: 'bom_revision_id', type: permissions.includes('bom.read') ? 'select' as const : 'number' as const, integer: true, required: true, min: 1, options: bomOptions }] : []),
    ...['min_qty', 'max_qty', 'min_lot_qty', 'multiple_qty', 'batch_qty'].map(key => ({ key, type: 'decimal' as const, required: true })),
    { key: 'lead_days', type: 'number', min: 0, max: 365, required: true }, { key: 'weekdays', type: 'multi', required: true, options: ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((day, index) => ({ value: index, label: t(day) })) },
  ];
  const job = usePlanWrite(onClose);
  return <Drawer title={t(doc.id ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    const body = { ...value, product_id: Number(value.product_id), location_id: Number(value.location_id), ...(mode === 'demands' ? { business_key: value.business_key || null } : { bom_revision_id: value.supply_kind === 'manufacture' ? Number(value.bom_revision_id) : null, ...(doc.id ? { version: doc.version } : {}) }) };
    job.mutate({ path: `/plan/${mode}`, body });
  }}>
    {doc.id && <p>{doc.source_key || `#${doc.product_id}`} · {t('version')} {doc.version}</p>}
    {!doc.id && permissions.includes('master.read') && <><label className="field"><span>{t('findProduct')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={products.data?.total || 0} offset={offset} limit={100} setOffset={setOffset} /></>}
    <Fields specs={specs} value={value} onChange={next => { if (mode === 'policies' && (next.product_id !== value.product_id || next.supply_kind !== value.supply_kind)) { next.bom_revision_id = ''; setBomOffset(0); } setValue(next); }} />
    {mode === 'policies' && value.supply_kind === 'manufacture' && <Pagination total={boms.data?.total || 0} offset={bomOffset} limit={50} setOffset={setBomOffset} />}
    <p className="muted">{t(mode === 'demands' ? 'forecastMatchHint' : 'policyHint')}</p><ErrorNotice error={products.error || locations.error || boms.error || job.error} />
    <div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t(job.isPending ? 'loading' : 'save')}</button></div>
  </form></Drawer>;
}

function PlanDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t, label } = useLocale();
  const navigate = useNavigate();
  const [running, setRunning] = useState(false);
  const [selected, setSelected] = useState<{ row: RecordData; action: 'convert' | 'manufacture' | 'release' | 'trace' } | null>(null);
  const [offset, setOffset] = useState(0);
  const data = useQuery({ queryKey: ['/plan', 'run', ident], queryFn: ({ signal }) => api<RecordData>(`/plan/runs/${ident}`, { signal }) });
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const products = new Map<number, RecordData>(doc.snapshot.products.map((product: RecordData) => [product.id, product]));
  const title = (id: number) => { const product = products.get(id); return product ? `${product.code} · ${label(product.name)} · ${product.uom_code}` : `#${id}`; };
  const canConvert = ['plan.convert', 'purchase.write', 'purchase.read', 'field.quote'].every(permission => permissions.includes(permission));
  return <>
    <PageHead title={`${t('runNumber')} #${doc.id}`} subtitle={`${doc.start_date} → ${doc.end_date}`}><Link className="button" to="/plan">{t('plan')}</Link><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('plan.run') && <button className="primary" onClick={() => setRunning(true)}>{t('calculateMrp')}</button>}</PageHead>
    <ErrorNotice error={data.error} /><Status value={doc.status} /><p className="muted">{t('planBoundary')}</p>
    {doc.status === 'superseded' && <p className="alert">{t('planSuperseded')}</p>}
    <section className="panel"><h2>{t('planningSuggestions')}</h2><div className="table-wrap"><table><thead><tr>{['product_id', 'supply_kind', 'due_date', 'release_date', 'net_qty', 'qty', 'excess_qty', 'bom_revision_id', 'status', 'planning_order_id'].map(key => <th key={key}>{t(key)}</th>)}<th /></tr></thead><tbody>{doc.suggestions.map((row: RecordData) => <tr key={row.id}>
      <td>{title(row.product_id)}</td><td>{t(row.supply_kind)}</td><td>{row.due_date}</td><td>{row.release_date}</td><td>{row.net_qty}</td><td>{row.qty}</td><td>{row.excess_qty}</td><td>{row.bom_revision_id ? <Link to={`/bom/revisions/${row.bom_revision_id}`}>#{row.bom_revision_id}</Link> : '—'}</td><td><Status value={row.status} /></td><td>{row.manufacturing_order_id ? <Link to={`/mfg/orders/${row.manufacturing_order_id}`}>MO #{row.manufacturing_order_id}</Link> : row.purchase_order_id ? <Link to="/purchase">#{row.purchase_order_id}</Link> : '—'}</td>
      <td><div className="actions"><button onClick={() => setSelected({ row, action: 'trace' })}>{t('sourceTrace')}</button>{doc.status === 'success' && row.status === 'proposed' && row.supply_kind === 'purchase' && canConvert && <button onClick={() => setSelected({ row, action: 'convert' })}>{t('createPurchaseDraft')}</button>}{doc.status === 'success' && row.status === 'proposed' && row.supply_kind === 'manufacture' && ['plan.convert', 'mfg.write', 'mfg.read', 'bom.read'].every(permission => permissions.includes(permission)) && <button onClick={() => setSelected({ row, action: 'manufacture' })}>{t('createProductionDraft')}</button>}{row.status === 'converted' && permissions.includes('plan.convert') && permissions.includes(row.supply_kind === 'manufacture' ? 'mfg.read' : 'purchase.read') && <button onClick={() => setSelected({ row, action: 'release' })}>{t('releasePlanningLink')}</button>}</div></td>
    </tr>)}</tbody></table>{!doc.suggestions.length && <div className="empty">{t('empty')}</div>}</div></section>
    <section className="panel"><h2>{t('dailyNetting')}</h2><Table rows={doc.result.buckets.slice(offset, offset + 50).map((row: RecordData) => ({ ...row, product_id: title(row.product_id) }))} columns={['product_id', 'date', 'opening_qty', 'supply_qty', 'pending_qty', 'demand_qty', 'paired_qty', 'suggested_qty', 'closing_qty']} /><Pagination total={doc.result.buckets.length} offset={offset} limit={50} setOffset={setOffset} /></section>
    <section className="panel"><h2>{t('forecastConsumption')}</h2><Table rows={doc.result.consumption} columns={['source_key', 'consumed_qty', 'remaining_qty']} /></section>
    {!!doc.result.warnings.length && <section className="panel"><h2>{t('planningRisks')}</h2><Table rows={doc.result.warnings.map((row: RecordData) => ({ ...row, product_id: title(row.product_id), code: t(row.code) }))} columns={['product_id', 'code', 'due_date', 'release_date']} /></section>}
    {running && <PlanRun permissions={permissions} initial={doc} onClose={() => setRunning(false)} onSaved={row => { setRunning(false); navigate(`/plan/runs/${row.id}`); }} />}
    {selected?.action === 'trace' && <Drawer title={t('sourceTrace')} onClose={() => setSelected(null)}><SourceTrace sources={selected.row.sources} /></Drawer>}
    {selected && selected.action !== 'trace' && <PlanTransfer row={selected.row} action={selected.action} permissions={permissions} onClose={() => setSelected(null)} />}
  </>;
}

function SourceTrace({ sources }: { sources: RecordData[] }) {
  const { t } = useLocale();
  return sources.length ? <ul>{sources.map((source, index) => <li key={`${source.source_key}-${index}`}><strong>{source.source_key}</strong> · {t('qty')}: {source.qty} · {source.due_date}{source.parent_sources && <SourceTrace sources={source.parent_sources} />}</li>)}</ul> : <p>{t('empty')}</p>;
}

function PlanTransfer({ row, action, permissions, onClose }: { row: RecordData; action: 'convert' | 'manufacture' | 'release'; permissions: string[]; onClose: () => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>({ partner_id: '', currency_code: 'THB', exchange_rate: '', unit_price: '0', reason: '' });
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/master/partners?role=supplier&q=${encodeURIComponent(q)}&limit=100&offset=${offset}`;
  const suppliers = useQuery({ queryKey: ['/master/partners', path], queryFn: ({ signal }) => api<PageData>(path, { signal }), enabled: action === 'convert' && permissions.includes('master.read') });
  const title = t(action === 'convert' ? 'createPurchaseDraft' : action === 'manufacture' ? 'createProductionDraft' : 'releasePlanningLink');
  const job = usePlanWrite(onClose);
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/plan/suggestions/${row.id}/${action}`, body: action === 'convert' ? { version: row.version, partner_id: Number(value.partner_id), currency_code: value.currency_code, exchange_rate: value.exchange_rate || null, unit_price: value.unit_price } : action === 'manufacture' ? { version: row.version } : { version: row.version, reason: value.reason } }); }}>
    <p>#{row.product_id} · {t('qty')}: {row.qty} · {row.due_date}</p>
    {action === 'convert' && permissions.includes('master.read') && <><label className="field"><span>{t('search')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={suppliers.data?.total || 0} offset={offset} limit={100} setOffset={setOffset} /></>}
    <Fields specs={action === 'convert' ? [{ key: 'partner_id', label: t('supplier'), type: permissions.includes('master.read') ? 'select' : 'number', integer: true, min: 1, required: true, options: (suppliers.data?.items || []).map(supplier => ({ value: supplier.id, label: label(supplier.name) })) }, { key: 'currency_code', required: true, maxLength: 3 }, { key: 'exchange_rate', type: 'decimal' }, { key: 'unit_price', type: 'decimal', required: true }] : action === 'manufacture' ? [] : [{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }]} value={value} onChange={setValue} />
    {job.error instanceof ApiError && job.error.code === 'plan_stale' && <p className="alert">{t('planStale')}</p>}
    <p className="muted">{t('planBoundary')}</p><ErrorNotice error={suppliers.error || job.error} /><div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : title}</button></div>
  </form></Drawer>;
}
