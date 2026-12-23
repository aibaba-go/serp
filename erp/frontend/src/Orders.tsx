import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import type { PageData, RecordData } from './types';
import { Create, Drawer, ErrorNotice, Export, Fields, PageHead, Pagination, RecordForm, Reload, Status, Table, type FieldSpec } from './ui';

type Side = 'sales' | 'purchase';
function root(side: Side) { return side === 'sales' ? '/trade/sales' : '/purchase/orders'; }
function useSave(path: string, method: string, done: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: (body: RecordData) => {
    const content = JSON.stringify({ path, method, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: row => { void client.invalidateQueries(); done(row); } });
}

export function Orders({ side, permissions }: { side: Side; permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const location = useLocation();
  const id = /^\/(?:sales|purchase)\/(\d+)\/?$/.exec(location.pathname)?.[1];
  const [tab, setTab] = useState('documents');
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState(false);
  const [opened, setOpened] = useState<RecordData | null>(null);
  const receipt = side === 'sales' ? 'deliveries' : 'receipts';
  const path = tab === 'documents' ? root(side) : `${side === 'sales' ? '/trade' : '/purchase'}/${tab}`;
  const data = useQuery({ queryKey: [path, q, status, offset], queryFn: () => api<PageData>(`${path}?q=${encodeURIComponent(q)}&status=${status}&limit=50&offset=${offset}`), enabled: !id });
  const canEdit = permissions.includes(side === 'sales' ? 'trade.write' : 'purchase.write') && permissions.includes(side === 'sales' ? 'field.sales_price' : 'field.quote');
  if (id) return <OrderDetail side={side} id={id} permissions={permissions} />;
  return <><PageHead title={t(side)} subtitle={side === 'sales' ? 'TRADE' : 'PURCHASE'}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('data.export') && tab === 'documents' && <Export path={`${root(side)}/export`} filename={`${side}.csv`} />}{canEdit && tab === 'documents' && <Create onClick={() => setEditing(true)} />}</PageHead>
    <div className="tabs">{['documents', receipt, 'returns'].map(v => <button className={v === tab ? 'selected' : ''} key={v} onClick={() => { setTab(v); setOffset(0); }}>{t(v)}</button>)}</div><ErrorNotice error={data.error} />
    <section className="panel"><form className="toolbar" onSubmit={e => { e.preventDefault(); setQ(search); setOffset(0); }}><input aria-label={t('search')} value={search} onChange={e => setSearch(e.target.value)} /><button>{t('search')}</button>{tab === 'documents' && <select aria-label={t('status')} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['draft', 'pending', 'rejected', 'confirmed', 'partial', 'done', 'closed', 'cancelled'].map(v => <option value={v} key={v}>{t(v)}</option>)}</select>}</form>
      <Table rows={data.data?.items || []} columns={tab === 'documents' ? ['number', ...(side === 'sales' ? ['kind'] : []), 'partner_name', 'status', 'currency_code', side === 'sales' ? 'delivery_date' : 'requested_date', 'gross_amount'] : ['number', 'status', 'posted_at', 'note', 'reason']} onOpen={row => tab === 'documents' ? navigate(`/${side}/${row.id}`) : setOpened(row)} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    </section>{editing && <OrderEditor side={side} permissions={permissions} onClose={() => setEditing(false)} onSaved={row => navigate(`/${side}/${row.id}`)} />}{opened && <MovementDetail side={side} kind={tab} row={opened} permissions={permissions} onClose={() => setOpened(null)} />}</>;
}
function OrderDetail({ side, id, permissions }: { side: Side; id: string; permissions: string[] }) {
  const { t } = useLocale();
  const data = useQuery({ queryKey: [root(side), id], queryFn: () => api<RecordData>(`${root(side)}/${id}`) });
  const [mode, setMode] = useState('');
  const doc = data.data;
  const write = permissions.includes(side === 'sales' ? 'trade.write' : 'purchase.write');
  const price = permissions.includes(side === 'sales' ? 'field.sales_price' : 'field.quote');
  const fulfill = permissions.includes(side === 'sales' ? 'trade.deliver' : 'purchase.receive');
  const open = doc && ['confirmed', 'partial'].includes(doc.status);
  const draft = doc && ['draft', 'rejected'].includes(doc.status);
  return <><PageHead title={doc?.number || t('loading')} subtitle={doc?.partner_name}><Link className="link-button" to={`/${side}`}>{t(side)}</Link><Reload onClick={() => { void data.refetch(); }} />{draft && write && <><button onClick={() => setMode('submit')}>{t('submit')}</button>{price && <button onClick={() => setMode('edit')}>{t('edit')}</button>}</>}{doc && write && ['draft', 'rejected', 'pending'].includes(doc.status) && <button onClick={() => setMode('cancel')}>{t('cancel')}</button>}{open && side === 'sales' && doc.kind === 'quote' && write && <button onClick={() => setMode('convert')}>{t('convert')}</button>}{open && (side === 'purchase' || doc.kind === 'order') && <>{fulfill && <button className="primary" onClick={() => setMode('fulfill')}>{t(side === 'sales' ? 'deliver' : 'receive')}</button>}{write && <><button onClick={() => setMode(side === 'sales' ? 'cancel-remaining' : 'close-balance')}>{t('closeBalance')}</button>{side === 'sales' ? <button onClick={() => setMode('reserve')}>{t('reserve')}</button> : <><button onClick={() => setMode('supplier-confirmation')}>{t('supplierConfirmation')}</button>{price && <button onClick={() => setMode('revise')}>{t('revise')}</button>}</>}</>}</>}</PageHead><ErrorNotice error={data.error} />
    {doc && <><section className="panel document-summary"><Status value={doc.status} /><Table rows={[doc]} columns={['partner_name', 'currency_code', 'payment_terms_days', side === 'sales' ? 'delivery_date' : 'requested_date', 'net_amount', 'tax_amount', 'gross_amount', 'version']} />{doc.reject_reason && <p className="alert error">{doc.reject_reason}</p>}{doc.note && <p>{doc.note}</p>}</section><section className="panel"><Table rows={doc.lines} columns={['product_code', 'product_name', 'spec', 'uom_code', 'qty', 'unit_price', 'tax_rate', side === 'sales' ? 'delivered_qty' : 'received_qty', 'returned_qty', side === 'sales' ? 'remaining_qty' : 'open_qty', ...(side === 'sales' ? ['reserved_qty'] : ['supplier_confirmed_date'])]} /></section><LinkedMovements side={side} id={id} permissions={permissions} /></>}
    {mode === 'edit' && doc && <OrderEditor side={side} row={doc} permissions={permissions} onClose={() => setMode('')} onSaved={() => { void data.refetch(); }} />}
    {mode === 'fulfill' && doc && <Fulfillment side={side} row={doc} onClose={() => setMode('')} />}
    {doc && ['supplier-confirmation', 'revise'].includes(mode) && <PurchaseChange mode={mode} row={doc} onClose={() => setMode('')} />}
    {doc && mode && !['edit', 'fulfill', 'supplier-confirmation', 'revise'].includes(mode) && <RecordForm title={t(mode === 'close-balance' || mode === 'cancel-remaining' ? 'closeBalance' : mode)} path={`${root(side)}/${id}/${mode}`} extra={{ version: doc.version }} specs={['cancel', 'cancel-remaining', 'close-balance'].includes(mode) ? [{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }] : []} onClose={() => setMode('')} />}
  </>;
}
function OrderEditor({ side, row, permissions, onClose, onSaved }: { side: Side; row?: RecordData; permissions: string[]; onClose: () => void; onSaved: (r: RecordData) => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>(row || { kind: 'order' });
  const [lines, setLines] = useState<RecordData[]>(row?.lines.map((r: RecordData) => ({ product_id: r.product_id, qty: r.qty, unit_price: r.unit_price, tax_id: r.tax_id })) || [{}]);
  const partners = useQuery({ queryKey: ['/master/partners', side], queryFn: () => api<PageData>(`/master/partners?role=${side === 'sales' ? 'customer' : 'supplier'}&limit=500`) });
  const products = useQuery({ queryKey: ['/master/products', 'select'], queryFn: () => api<PageData>('/master/products?limit=500') });
  const currencies = useQuery({ queryKey: ['/master/currencies'], queryFn: () => api<RecordData[]>('/master/currencies') });
  const taxes = useQuery({ queryKey: ['/master/taxes'], queryFn: () => api<RecordData[]>('/master/taxes') });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: () => api<PageData>('/stock/locations'), enabled: side === 'sales' });
  const contracts = useQuery({ queryKey: ['/trade/contracts', side], queryFn: () => api<PageData>(`/trade/contracts?kind=${side === 'sales' ? 'sales' : 'purchase'}&limit=200`), enabled: permissions.includes('trade.read') });
  const specs: FieldSpec[] = [
    ...(side === 'sales' ? [{ key: 'kind', type: 'select' as const, required: true, options: ['quote', 'order'].map(v => ({ value: v, label: t(v) })) }] : []),
    { key: 'partner_id', label: t('partner_name'), type: 'select', integer: true, required: true, options: partners.data?.items.map(p => ({ value: p.id, label: p.name })) },
    { key: 'currency_code', type: 'select', required: true, options: currencies.data?.filter(c => c.active).map(c => ({ value: c.code, label: `${c.code} · ${label(c.name)}` })) },
    ...(side === 'purchase' ? [{ key: 'exchange_rate', type: 'decimal' as const, nullable: true }] : [{ key: 'location_id', type: 'select' as const, integer: true, nullable: true, options: locations.data?.items.filter(l => l.active && l.kind === 'internal').map(l => ({ value: l.id, label: `${l.code} · ${l.name}` })) }]),
    ...(permissions.includes('trade.read') ? [{ key: 'contract_id', type: 'select' as const, integer: true, nullable: true, options: contracts.data?.items.filter(c => c.status === 'confirmed' && c.partner_id === value.partner_id).map(c => ({ value: c.id, label: c.number })) }] : []),
    { key: 'payment_terms_days', type: 'number', min: 0, max: 365, nullable: true },
    { key: side === 'sales' ? 'delivery_date' : 'requested_date', type: 'date', nullable: true },
    { key: side === 'sales' ? 'customer_reference' : 'supplier_reference', maxLength: 80, nullable: true },
    { key: 'note', type: 'textarea', maxLength: 2000, nullable: true },
  ];
  const job = useSave(row ? `${root(side)}/${row.id}` : root(side), row ? 'PUT' : 'POST', r => { onSaved(r); onClose(); });
  function save() {
    const body: RecordData = { lines: lines.map(l => ({ product_id: l.product_id, qty: l.qty, unit_price: l.unit_price, tax_id: l.tax_id || null })), ...(row ? { version: row.version } : {}) };
    for (const s of specs) if (value[s.key] !== undefined && value[s.key] !== '') body[s.key] = value[s.key]; else if (s.nullable) body[s.key] = null;
    job.mutate(body);
  }
  return <Drawer title={t(row ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); save(); }}><Fields specs={specs} value={value} onChange={setValue} /><h3>{t('lines')}</h3>{lines.map((line, i) => <div className="line-editor" key={i}><Fields specs={[{ key: 'product_id', type: 'select', integer: true, required: true, options: products.data?.items.map(p => ({ value: p.id, label: `${p.code} · ${p.name}` })) }, { key: 'qty', type: 'decimal', required: true }, { key: 'unit_price', type: 'decimal', required: true }, { key: 'tax_id', label: t('taxes'), type: 'select', integer: true, options: taxes.data?.filter(tx => tx.active).map(tx => ({ value: tx.id, label: `${label(tx.name)} · ${tx.rate}%` })) }]} value={line} onChange={v => setLines(lines.map((l, idx) => idx === i ? v : l))} /><button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, idx) => idx !== i))}>{t('remove')}</button></div>)}<button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, {}])}>{t('addLine')}</button><ErrorNotice error={job.error || partners.error || products.error || currencies.error || taxes.error || locations.error || contracts.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending || partners.isPending || products.isPending || currencies.isPending}>{t('save')}</button></div></form></Drawer>;
}
function Fulfillment({ side, row, onClose }: { side: Side; row: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>({ location_id: row.location_id || '' });
  const [lines, setLines] = useState<RecordData[]>(row.lines.filter((r: RecordData) => Number(side === 'sales' ? r.remaining_qty : r.open_qty) > 0).map((r: RecordData) => ({ order_line_id: r.id, product_code: r.product_code, product_name: r.product_name, remaining_qty: side === 'sales' ? r.remaining_qty : r.open_qty, qty: '', lot_code: '' })));
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: () => api<PageData>('/stock/locations') });
  const job = useSave(`${root(side)}/${row.id}/${side === 'sales' ? 'deliveries' : 'receipts'}`, 'POST', onClose);
  return <Drawer title={t(side === 'sales' ? 'deliver' : 'receive')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ version: row.version, location_id: value.location_id, ...(value.note ? { note: value.note } : {}), lines: lines.filter(l => l.qty !== '').map(l => ({ order_line_id: l.order_line_id, qty: l.qty, ...(l.lot_code ? { lot_code: l.lot_code } : {}) })) }); }}><Fields specs={[{ key: 'location_id', type: 'select', integer: true, required: true, options: locations.data?.items.filter(l => l.active && l.kind === 'internal').map(l => ({ value: l.id, label: `${l.code} · ${l.name}` })) }, { key: 'note', type: 'textarea' }]} value={value} onChange={setValue} /><p className="muted">{t('partialQuantityHint')}</p>{lines.map((line, i) => <div className="line-editor" key={line.order_line_id}><h3>{line.product_code} · {line.product_name}</h3><p>{t('remaining_qty')}: {line.remaining_qty}</p><Fields specs={[{ key: 'qty', type: 'decimal' }, { key: 'lot_code', maxLength: 60 }]} value={line} onChange={v => setLines(lines.map((l, idx) => i === idx ? v : l))} /></div>)}<ErrorNotice error={job.error || locations.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending || !lines.some(l => l.qty !== '')}>{t('save')}</button></div></form></Drawer>;
}
function LinkedMovements({ side, id, permissions }: { side: Side; id: string; permissions: string[] }) {
  const { t } = useLocale();
  const [opened, setOpened] = useState<RecordData | null>(null);
  const kind = side === 'sales' ? 'deliveries' : 'receipts';
  const path = side === 'sales' ? `/trade/deliveries?sale_id=${id}` : `/purchase/receipts?order_id=${id}`;
  const data = useQuery({ queryKey: [path], queryFn: () => api<PageData>(path) });
  return <section className="panel"><h2>{t(kind)}</h2><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={['number', 'status', 'posted_at', 'location_id']} onOpen={setOpened} />{opened && <MovementDetail side={side} kind={kind} row={opened} permissions={permissions} onClose={() => setOpened(null)} />}</section>;
}
function MovementDetail({ side, kind, row, permissions, onClose }: { side: Side; kind: string; row: RecordData; permissions: string[]; onClose: () => void }) {
  const { t } = useLocale();
  const [returning, setReturning] = useState(false);
  const [value, setValue] = useState<RecordData>({ disposition: 'close', reason: '' });
  const [lines, setLines] = useState<RecordData[]>(row.lines.map((r: RecordData) => ({ ...r, return_qty: '' })));
  const job = useSave(`${side === 'sales' ? '/trade/deliveries' : '/purchase/receipts'}/${row.id}/returns`, 'POST', onClose);
  return <Drawer title={row.number} onClose={onClose}><Table rows={[row]} columns={['number', 'status', 'posted_at', 'reason']} /><Table rows={row.lines} columns={['product_code', 'product_name', 'qty', 'returned_qty', 'lot_code', 'gross_amount']} />{kind !== 'returns' && permissions.includes(side === 'sales' ? 'trade.deliver' : 'purchase.receive') && !returning && <button onClick={() => setReturning(true)}>{t('returns')}</button>}{returning && <form onSubmit={e => { e.preventDefault(); job.mutate({ reason: value.reason, ...(side === 'sales' ? { disposition: value.disposition } : {}), lines: lines.filter(l => l.return_qty !== '').map(l => ({ [side === 'sales' ? 'delivery_line_id' : 'receipt_line_id']: l.id, qty: l.return_qty })) }); }}><Fields specs={[{ key: 'reason', required: true, type: 'textarea', maxLength: 1000 }, ...(side === 'sales' ? [{ key: 'disposition', type: 'select' as const, required: true, options: ['close', 'replace'].map(v => ({ value: v, label: t(v) })) }] : [])]} value={value} onChange={setValue} />{lines.map((line, i) => <div className="line-editor" key={line.id}><h3>{line.product_code} · {line.product_name}</h3><Fields specs={[{ key: 'return_qty', label: t('qty'), type: 'decimal' }]} value={line} onChange={v => setLines(lines.map((r, idx) => i === idx ? v : r))} /></div>)}<ErrorNotice error={job.error} /><button className="primary" disabled={job.isPending || !lines.some(l => l.return_qty !== '')}>{t('save')}</button></form>}</Drawer>;
}
function PurchaseChange({ mode, row, onClose }: { mode: string; row: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>({ reason: '', requested_date: row.requested_date });
  const [lines, setLines] = useState<RecordData[]>(row.lines.map((l: RecordData) => ({ id: l.id, product_code: l.product_code, qty: l.qty, unit_price: l.unit_price, supplier_confirmed_date: l.supplier_confirmed_date || '' })));
  const job = useSave(`/purchase/orders/${row.id}/${mode}`, 'POST', onClose);
  return <Drawer title={t(mode === 'revise' ? 'revise' : 'supplierConfirmation')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ version: row.version, reason: value.reason, ...(mode === 'revise' ? { requested_date: value.requested_date || null } : {}), lines: lines.map(l => mode === 'revise' ? { id: l.id, qty: l.qty, unit_price: l.unit_price } : { id: l.id, supplier_confirmed_date: l.supplier_confirmed_date }) }); }}><Fields specs={[{ key: 'reason', required: true, type: 'textarea', maxLength: 1000 }, ...(mode === 'revise' ? [{ key: 'requested_date', type: 'date' as const }] : [])]} value={value} onChange={setValue} />{lines.map((line, i) => <div className="line-editor" key={line.id}><h3>{line.product_code}</h3><Fields specs={mode === 'revise' ? [{ key: 'qty', type: 'decimal', required: true }, { key: 'unit_price', type: 'decimal', required: true }] : [{ key: 'supplier_confirmed_date', type: 'date', required: true }]} value={line} onChange={v => setLines(lines.map((l, idx) => idx === i ? v : l))} /></div>)}<ErrorNotice error={job.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
