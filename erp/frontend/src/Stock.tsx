import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import type { PageData, RecordData } from './types';
import { Create, Drawer, ErrorNotice, Export, Fields, PageHead, Pagination, RecordForm, Reload, Table, type FieldSpec } from './ui';

const columns: Record<string, string[]> = {
  balances: ['code', 'name', 'uom_code', 'location_code', 'on_hand', 'reserved', 'available', 'avg_cost', 'value'],
  valuations: ['code', 'name', 'qty', 'avg_cost', 'value'], moves: ['reference', 'code', 'name', 'qty', 'from_location_id', 'to_location_id', 'lot_id', 'unit_cost', 'value', 'posted_at'],
  transfers: ['number', 'kind', 'status', 'from_location_id', 'to_location_id', 'planned_date', 'done_at'],
  counts: ['number', 'status', 'location_id', 'posted_at', 'note'],
  warehouses: ['code', 'name', 'address', 'active'], locations: ['code', 'name', 'warehouse_id', 'kind', 'usable', 'is_default', 'active'],
};
export function Stock({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const location = useLocation();
  const match = /^\/stock\/(transfers|counts)\/(\d+)\/?$/.exec(location.pathname);
  const [tab, setTab] = useState(() => new URLSearchParams(location.search).get('view') || 'balances');
  const [offset, setOffset] = useState(0);
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [editing, setEditing] = useState<RecordData | null>(null);
  const [transfer, setTransfer] = useState(false);
  const tabs = Object.keys(columns).filter(v => v !== 'valuations' || permissions.includes('field.cost'));
  const active = tabs.includes(tab) ? tab : 'balances';
  const data = useQuery({ queryKey: ['/stock', active, offset, q], queryFn: () => api<PageData>(`/stock/${active}?limit=50&offset=${offset}&q=${encodeURIComponent(q)}`), enabled: !match });
  const products = useQuery({ queryKey: ['/master/products', 'select'], queryFn: () => api<PageData>('/master/products?limit=500'), enabled: !!editing && active === 'counts' });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: () => api<PageData>('/stock/locations'), enabled: !!editing && active === 'counts' });
  const warehouses = useQuery({ queryKey: ['/stock/warehouses'], queryFn: () => api<PageData>('/stock/warehouses'), enabled: !!editing && active === 'locations' });
  if (match) return <StockDocument kind={match[1] as 'transfers' | 'counts'} id={match[2]} permissions={permissions} />;
  const config = ['warehouses', 'locations'].includes(active);
  const write = permissions.includes('stock.write') && (!config || permissions.includes('stock.approve'));
  const specs: FieldSpec[] = active === 'counts' ? [
    { key: 'location_id', type: 'select', integer: true, required: true, options: locations.data?.items.filter(l => l.active && ['internal', 'quality'].includes(l.kind)).map(l => ({ value: l.id, label: `${l.code} · ${l.name}` })) },
    { key: 'product_ids', label: t('product_id'), type: 'multi', options: products.data?.items.filter(p => p.kind !== 'service').map(p => ({ value: p.id, label: `${p.code} · ${p.name}` })) }, { key: 'note', type: 'textarea' },
  ] : [
    { key: 'code', required: true, maxLength: 40 }, { key: 'name', required: true, maxLength: 120 },
    ...(active === 'warehouses' ? [{ key: 'address', nullable: true, maxLength: 500 }] : [{ key: 'warehouse_id', type: 'select' as const, integer: true, nullable: true, options: warehouses.data?.items.filter(w => w.active).map(w => ({ value: w.id, label: w.name })) }, { key: 'kind', type: 'select' as const, required: true, default: 'internal', options: ['internal', 'quality', 'transit', 'supplier', 'customer', 'adjustment', 'scrap', 'production', 'subcontract'].map(v => ({ value: v, label: t(v) })) }, { key: 'usable', type: 'checkbox' as const, default: true }, { key: 'is_default', type: 'checkbox' as const }]),
    { key: 'active', type: 'checkbox', default: true },
  ];
  return <><PageHead title={t('stock')} subtitle="STOCK"><Reload onClick={() => { void data.refetch(); }} />{active === 'balances' && permissions.includes('data.export') && <Export path="/stock/balances/export" filename="stock-balances.csv" />}{write && ['transfers', 'counts', 'warehouses', 'locations'].includes(active) && <Create onClick={() => active === 'transfers' ? setTransfer(true) : setEditing({})} />}</PageHead><div className="tabs">{tabs.map(v => <button key={v} className={v === active ? 'selected' : ''} onClick={() => { setTab(v); setOffset(0); }}>{t(v === 'valuations' ? 'valuation' : v)}</button>)}</div><ErrorNotice error={data.error} /><section className="panel">{['balances', 'moves'].includes(active) && <form className="toolbar" onSubmit={e => { e.preventDefault(); setQ(search); setOffset(0); }}><input aria-label={t('search')} value={search} onChange={e => setSearch(e.target.value)} /><button>{t('search')}</button></form>}<Table rows={data.data?.items || []} columns={columns[active]} onOpen={['transfers', 'counts'].includes(active) ? row => navigate(`/stock/${active}/${row.id}`) : config && write ? setEditing : undefined} />{!config && <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />}</section>
    {transfer && <TransferEditor permissions={permissions} onClose={() => setTransfer(false)} onSaved={r => navigate(`/stock/transfers/${r.id}`)} />}
    {editing && <><ErrorNotice error={locations.error || products.error || warehouses.error} /><RecordForm title={t(editing.id ? 'edit' : 'create')} path={`/stock/${active}${editing.id ? '/' + editing.id : ''}`} method={editing.id ? 'PUT' : 'POST'} specs={specs} initial={editing} extra={editing.id ? { version: editing.version } : {}} onSaved={r => { if (active === 'counts') navigate(`/stock/counts/${r.id}`); }} onClose={() => setEditing(null)} /></>}
  </>;
}
function useStockSave(path: string, method: string, done: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: (body: RecordData) => {
    const content = JSON.stringify(body);
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: async row => { await client.invalidateQueries(); done(row); } });
}
function StockDocument({ kind, id, permissions }: { kind: 'transfers' | 'counts'; id: string; permissions: string[] }) {
  const { t } = useLocale();
  const [mode, setMode] = useState('');
  const data = useQuery({ queryKey: ['/stock', kind, id], queryFn: () => api<RecordData>(`/stock/${kind}/${id}`) });
  const doc = data.data;
  const draft = doc && (kind === 'transfers' ? doc.status === 'draft' : ['draft', 'rejected'].includes(doc.status));
  const write = permissions.includes('stock.write');
  const post = write && (!['opening', 'scrap'].includes(doc?.kind) || permissions.includes('stock.approve')) && (doc?.kind !== 'opening' || permissions.includes('field.cost'));
  return <><PageHead title={doc?.number || t('loading')} subtitle="STOCK"><Link className="link-button" to="/stock">{t('stock')}</Link><Reload onClick={() => { void data.refetch(); }} />{draft && write && <><button onClick={() => setMode('edit')}>{t('edit')}</button>{(kind === 'counts' || post) && <button className="primary" onClick={() => setMode(kind === 'counts' ? 'submit' : 'post')}>{t(kind === 'counts' ? 'submit' : 'post')}</button>}</>}{doc && write && ['draft', 'pending', 'rejected'].includes(doc.status) && <button onClick={() => setMode('cancel')}>{t('cancel')}</button>}{doc && kind === 'transfers' && doc.status === 'done' && permissions.includes('stock.approve') && <button onClick={() => setMode('reverse')}>{t('reverse')}</button>}</PageHead><ErrorNotice error={data.error} />{doc && <><section className="panel document-summary"><Table rows={[doc]} columns={['number', 'status', ...(kind === 'counts' ? ['location_id'] : ['kind', 'from_location_id', 'to_location_id']), 'version', 'note']} /></section><section className="panel"><Table rows={doc.lines} columns={kind === 'counts' ? ['code', 'name', 'uom_code', 'lot_code', 'system_qty', 'counted_qty', 'difference'] : ['code', 'name', 'uom_code', 'qty', 'lot_code', 'unit_cost']} /></section></>}{doc && mode === 'edit' && (kind === 'transfers' ? <TransferEditor permissions={permissions} row={doc} onClose={() => setMode('')} onSaved={() => { void data.refetch(); }} /> : <CountEditor row={doc} onClose={() => setMode('')} />)}{doc && mode && mode !== 'edit' && <RecordForm title={t(mode)} path={`/stock/${kind}/${id}/${mode}`} extra={{ version: doc.version }} specs={['cancel', 'reverse'].includes(mode) ? [{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }] : []} onClose={() => setMode('')} />}</>;
}
function TransferEditor({ permissions, row, onClose, onSaved }: { permissions: string[]; row?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>(row || { kind: 'internal' });
  const [lines, setLines] = useState<RecordData[]>(row?.lines.map((r: RecordData) => ({ product_id: r.product_id, qty: r.qty, lot_code: r.lot_code, unit_cost: r.unit_cost })) || [{}]);
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: () => api<PageData>('/stock/locations') });
  const products = useQuery({ queryKey: ['/master/products', 'select'], queryFn: () => api<PageData>('/master/products?limit=500') });
  const kinds: Record<string, string[]> = { internal: ['internal', 'internal'], opening: ['adjustment', 'internal'], scrap: ['internal', 'scrap'], quality: ['internal', 'quality'], release: ['quality', 'internal'] };
  const availableKinds = Object.keys(kinds).filter(k => k !== 'opening' || permissions.includes('stock.approve') && permissions.includes('field.cost'));
  const opening = value.kind === 'opening';
  const locationOptions = (side: number) => locations.data?.items.filter(l => l.active && l.kind === kinds[value.kind][side]).map(l => ({ value: l.id, label: `${l.code} · ${l.name}` }));
  const job = useStockSave(`/stock/transfers${row ? '/' + row.id : ''}`, row ? 'PUT' : 'POST', r => { onSaved(r); onClose(); });
  return <Drawer title={t(row ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ kind: value.kind, from_location_id: value.from_location_id, to_location_id: value.to_location_id, planned_date: value.planned_date || null, note: value.note || null, ...(row ? { version: row.version } : {}), lines: lines.map(l => ({ product_id: l.product_id, qty: l.qty, ...(l.lot_code ? { lot_code: l.lot_code } : {}), ...(opening ? { unit_cost: l.unit_cost } : {}) })) }); }}><Fields specs={[{ key: 'kind', type: 'select', required: true, options: availableKinds.map(v => ({ value: v, label: t(v) })) }, { key: 'from_location_id', type: 'select', integer: true, required: true, options: locationOptions(0) }, { key: 'to_location_id', type: 'select', integer: true, required: true, options: locationOptions(1) }, { key: 'planned_date', type: 'date' }, { key: 'note', type: 'textarea', required: opening || value.kind === 'scrap', maxLength: 2000 }]} value={value} onChange={v => { if (v.kind !== value.kind) setValue({ ...v, from_location_id: '', to_location_id: '' }); else setValue(v); }} />{lines.map((line, i) => <div className="line-editor" key={i}><Fields specs={[{ key: 'product_id', type: 'select', integer: true, required: true, options: products.data?.items.filter(p => p.kind !== 'service').map(p => ({ value: p.id, label: `${p.code} · ${p.name}` })) }, { key: 'qty', type: 'decimal', required: true }, { key: 'lot_code', maxLength: 60 }, ...(opening ? [{ key: 'unit_cost', type: 'decimal' as const, required: true }] : [])]} value={line} onChange={v => setLines(lines.map((l, idx) => i === idx ? v : l))} /><button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, idx) => i !== idx))}>{t('remove')}</button></div>)}<button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, {}])}>{t('addLine')}</button><ErrorNotice error={job.error || products.error || locations.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending || products.isPending || locations.isPending}>{t('save')}</button></div></form></Drawer>;
}
function CountEditor({ row, onClose }: { row: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>({ note: row.note || '' });
  const [lines, setLines] = useState<RecordData[]>(row.lines.map((l: RecordData) => ({ ...l, counted_qty: l.counted_qty ?? '' })));
  const job = useStockSave(`/stock/counts/${row.id}`, 'PUT', onClose);
  return <Drawer title={t('edit')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ version: row.version, note: value.note || null, lines: lines.filter(l => l.counted_qty !== '').map(l => ({ id: l.id, counted_qty: l.counted_qty })) }); }}><Fields specs={[{ key: 'note', type: 'textarea' }]} value={value} onChange={setValue} />{lines.map((line, i) => <div className="line-editor" key={line.id}><h3>{line.code} · {line.name}</h3><p>{t('system_qty')}: {line.system_qty} · {line.lot_code || '—'}</p><Fields specs={[{ key: 'counted_qty', type: 'decimal' }]} value={line} onChange={v => setLines(lines.map((l, idx) => i === idx ? v : l))} /></div>)}<ErrorNotice error={job.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
