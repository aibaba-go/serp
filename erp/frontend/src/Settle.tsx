import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { Attachments } from './Attachments';
import { useLocale } from './i18n';
import type { PageData, RecordData } from './types';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, RecordForm, Reload, Table, type FieldSpec } from './ui';

const columns: Record<string, string[]> = {
  sources: ['number', 'source_type', 'side', 'partner_name', 'currency_code', 'posted_date', 'gross_amount'],
  documents: ['number', 'side', 'partner_name', 'currency_code', 'status', 'gross_amount', 'due_date', 'invoice_status'],
  debts: ['number', 'side', 'kind', 'partner_name', 'currency_code', 'amount', 'allocated', 'balance', 'due_date'],
  payments: ['number', 'side', 'kind', 'partner_name', 'currency_code', 'amount', 'allocated', 'unallocated', 'refunded', 'paid_date', 'reference'],
  allocations: ['id', 'debt_id', 'payment_id', 'credit_id', 'amount', 'allocated_date', 'reversed_date', 'reason'],
  aging: ['side', 'partner_name', 'currency_code', 'debit_balance', 'credit_balance', 'not_due', 'days_1_30', 'days_31_60', 'days_61_90', 'days_over_90'],
};
function useSettleSave(path: string, method: string, done: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: (body: RecordData) => {
    const content = JSON.stringify({ path, method, body });
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: async row => { await client.invalidateQueries(); done(row); } });
}
export function Settle({ permissions }: { permissions: string[] }) {
  const location = useLocation();
  const id = /^\/settle\/(?:documents\/)?(\d+)\/?$/.exec(location.pathname)?.[1];
  return id ? <SettlementDocument id={id} permissions={permissions} /> : <SettlementList permissions={permissions} />;
}
function SettlementList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [tab, setTab] = useState('sources');
  const [side, setSide] = useState('');
  const [asOf, setAsOf] = useState('');
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<RecordData | null>(null);
  const [mode, setMode] = useState('');
  const money = permissions.includes('field.payment');
  const write = permissions.includes('settle.write') && money;
  const params = new URLSearchParams({ limit: '50', offset: String(offset) });
  if (side) params.set('side', side);
  if (tab === 'aging' && asOf) params.set('as_of', asOf);
  const data = useQuery({ queryKey: ['/settle', tab, offset, side, asOf], queryFn: () => api<PageData & { as_of?: string }>(`/settle/${tab}?${params}`), enabled: tab !== 'aging' || money });
  const partners = useQuery({ queryKey: ['/master/partners', 'settle', side], queryFn: () => api<PageData>(`/master/partners?role=${side === 'AP' ? 'supplier' : 'customer'}&limit=500`), enabled: mode === 'manual' });
  const currencies = useQuery({ queryKey: ['/master/currencies'], queryFn: () => api<RecordData[]>('/master/currencies'), enabled: mode === 'manual' });
  function close() { setMode(''); setSelected(null); }
  const manualSpecs: FieldSpec[] = [
    { key: 'partner_id', label: t('partner_name'), type: 'select', integer: true, required: true, options: partners.data?.items.map(p => ({ value: p.id, label: p.name })) },
    { key: 'currency_code', type: 'select', required: true, options: currencies.data?.filter(c => c.active).map(c => ({ value: c.code, label: c.code })) },
    { key: 'amount', type: 'decimal', required: true }, { key: 'origin_type', required: true, default: 'external.opening', maxLength: 80 }, { key: 'origin_id', type: 'number', min: 1, required: true },
    { key: 'reference', required: true, maxLength: 80 }, { key: 'posted_date', type: 'date', required: true }, { key: 'due_date', type: 'date', required: true }, { key: 'reason', type: 'textarea', required: true, maxLength: 1000 },
  ];
  return <><PageHead title={t('settle')} subtitle="SETTLE"><Reload onClick={() => { void data.refetch(); }} />{write && ['documents', 'payments'].includes(tab) && <Create onClick={() => setMode(tab === 'documents' ? 'document' : 'payment')} />}{write && tab === 'documents' && <button onClick={() => setMode('manual')}>{t('manual')}</button>}</PageHead><div className="tabs">{Object.keys(columns).filter(v => v !== 'aging' || money).map(v => <button key={v} className={v === tab ? 'selected' : ''} onClick={() => { setTab(v); setOffset(0); setSelected(null); }}>{t(v)}</button>)}</div><section className="panel"><div className="toolbar">{tab !== 'allocations' && <label className="field"><span>{t('side')}</span><select value={side} onChange={e => { setSide(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['AR', 'AP'].map(v => <option value={v} key={v}>{t(v)}</option>)}</select></label>}{tab === 'aging' && <label className="field"><span>{t('as_of')}</span><input type="date" value={asOf} onChange={e => setAsOf(e.target.value)} /></label>}</div><ErrorNotice error={data.error} />{tab === 'aging' && <p className="muted">{t('as_of')}: {data.data?.as_of || '—'} · {t('agingBasis')}</p>}<Table rows={data.data?.items || []} columns={columns[tab]} onOpen={tab === 'aging' ? undefined : row => tab === 'documents' ? navigate(`/settle/${row.id}`) : setSelected(row)} />{tab !== 'aging' && <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />}</section>
    {selected && !mode && <Drawer title={selected.number || t('details')} onClose={() => setSelected(null)}><Table rows={[selected]} columns={columns[tab]} />{tab === 'sources' && <><Table rows={selected.lines || []} columns={['id', 'description', 'qty', 'unit_price', 'tax_rate', 'gross_amount', 'available']} />{write && <button className="primary" onClick={() => setMode('document')}>{t('create')}</button>}</>}{tab === 'debts' && <><Link className="link-button" to={`/settle/${selected.settlement_id}`}>{t('documents')}</Link>{write && <button className="primary" onClick={() => setMode('allocate')}>{t('allocate')}</button>}<DebtAllocations id={selected.id} /></>}{tab === 'payments' && money && <><Attachments ownerType="settle.payment" ownerId={selected.id} write={write} />{write && selected.kind !== 'refund' && <button onClick={() => setMode('refund')}>{t('refund')}</button>}</>}{tab === 'allocations' && write && !selected.reversal_id && <button onClick={() => setMode('reverse')}>{t('reverse')}</button>}</Drawer>}
    {mode === 'document' && <SourcePicker side={side} onClose={close} onSaved={r => navigate(`/settle/${r.id}`)} />}
    {(mode === 'payment' || mode === 'refund') && <PaymentEditor side={side || 'AR'} original={mode === 'refund' ? selected! : undefined} onClose={close} />}
    {mode === 'allocate' && selected && <AllocationEditor debt={selected} onClose={close} />}
    {mode === 'reverse' && selected && <RecordForm title={t('reverse')} path={`/settle/allocations/${selected.id}/reverse`} specs={[{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }, { key: 'reversed_date', type: 'date', nullable: true }]} onClose={close} />}
    {mode === 'manual' && <><ErrorNotice error={partners.error || currencies.error} /><RecordForm title={t('manual')} path="/settle/manual" extra={{ side: side || 'AR' }} specs={manualSpecs} onSaved={r => navigate(`/settle/${r.id}`)} onClose={close} /></>}
  </>;
}
function SourcePicker({ side, onClose, onSaved }: { side: string; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale();
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Record<string, RecordData>>({});
  const [value, setValue] = useState<RecordData>({});
  const data = useQuery({ queryKey: ['/settle/sources', 'select', side, offset], queryFn: () => api<PageData>(`/settle/sources?limit=50&offset=${offset}${side ? '&side=' + side : ''}`) });
  const job = useSettleSave('/settle/documents', 'POST', row => { onSaved(row); onClose(); });
  const first = Object.values(selected)[0];
  return <Drawer title={t('create')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ source_line_ids: Object.keys(selected).map(Number), due_date: value.due_date || null, note: value.note || null }); }}><p className="muted">{t('sourceSelectionHint')}</p>{data.data?.items.map(source => <div className="line-editor" key={source.id}><h3>{source.number} · {source.partner_name} · {source.currency_code}</h3>{source.lines.map((line: RecordData) => <label className="permission-row" key={line.id}><input type="checkbox" checked={!!selected[line.id]} disabled={!line.available || Object.keys(selected).length >= 500 && !selected[line.id] || !!first && (first.side !== source.side || first.partner_id !== source.partner_id || first.currency_code !== source.currency_code)} onChange={e => setSelected(prev => { const next = { ...prev }; if (e.target.checked) next[line.id] = source; else delete next[line.id]; return next; })} /><span>{source.number} · {line.description} · {line.qty}</span></label>)}</div>)}<Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /><Fields specs={[{ key: 'due_date', type: 'date' }, { key: 'note', type: 'textarea' }]} value={value} onChange={setValue} /><ErrorNotice error={data.error || job.error} /><div className="drawer-actions"><button className="primary" disabled={!Object.keys(selected).length || job.isPending}>{t('save')}</button></div></form></Drawer>;
}
function PaymentEditor({ side, original, onClose }: { side: string; original?: RecordData; onClose: () => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>({ side: original?.side || side, kind: original ? 'refund' : 'payment', partner_id: original?.partner_id || '', currency_code: original?.currency_code || '' });
  const partners = useQuery({ queryKey: ['/master/partners', 'settle', value.side], queryFn: () => api<PageData>(`/master/partners?role=${value.side === 'AP' ? 'supplier' : 'customer'}&limit=500`) });
  const currencies = useQuery({ queryKey: ['/master/currencies'], queryFn: () => api<RecordData[]>('/master/currencies') });
  const job = useSettleSave('/settle/payments', 'POST', onClose);
  const specs: FieldSpec[] = [
    ...(!original ? [{ key: 'side', type: 'select' as const, required: true, options: ['AR', 'AP'].map(v => ({ value: v, label: t(v) })) }, { key: 'kind', type: 'select' as const, required: true, options: ['payment', 'advance', 'deposit'].map(v => ({ value: v, label: t(v) })) }, { key: 'partner_id', label: t('partner_name'), type: 'select' as const, required: true, integer: true, options: partners.data?.items.map(p => ({ value: p.id, label: p.name })) }, { key: 'currency_code', type: 'select' as const, required: true, options: currencies.data?.filter(c => c.active).map(c => ({ value: c.code, label: `${c.code} · ${label(c.name)}` })) }] : []),
    { key: 'amount', type: 'decimal', required: true }, { key: 'reference', required: true, maxLength: 80 }, { key: 'paid_date', type: 'date', required: true }, { key: 'reason', type: 'textarea', required: true, maxLength: 1000 },
  ];
  return <Drawer title={t(original ? 'refund' : 'create')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ ...value, ...(original ? { refund_of_id: original.id } : {}) }); }}><p className="muted">{t('immutableCashHint')}</p>{original && <p>{original.number} · {original.partner_name} · {original.currency_code} · {original.unallocated}</p>}<Fields specs={specs} value={value} onChange={v => setValue(v.side !== value.side ? { ...v, partner_id: '' } : v)} /><ErrorNotice error={job.error || partners.error || currencies.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending || partners.isPending || currencies.isPending}>{t('save')}</button></div></form></Drawer>;
}
function AllocationEditor({ debt, onClose }: { debt: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const [resource, setResource] = useState('payment');
  const [value, setValue] = useState<RecordData>({});
  const params = `side=${debt.side}&partner_id=${debt.partner_id}&limit=200`;
  const payments = useQuery({ queryKey: ['/settle/payments', 'funds', debt.side, debt.partner_id], queryFn: () => api<PageData>(`/settle/payments?${params}`) });
  const credits = useQuery({ queryKey: ['/settle/debts', 'funds', debt.side, debt.partner_id], queryFn: () => api<PageData>(`/settle/debts?${params}`), enabled: debt.kind === 'debit' });
  const job = useSettleSave('/settle/allocations', 'POST', onClose);
  const options = (resource === 'payment' ? payments.data?.items : credits.data?.items)?.filter(r => r.currency_code === debt.currency_code && r.side === debt.side && r.partner_id === debt.partner_id && (resource === 'credit' ? r.kind === 'credit' : debt.kind === 'credit' ? r.kind === 'refund' : r.kind !== 'refund')).map(r => ({ value: r.id, label: `${r.number} · ${r.currency_code} · ${r.unallocated ?? r.balance ?? '—'}` }));
  return <Drawer title={t('allocations')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ debt_id: debt.id, ...(resource === 'payment' ? { payment_id: value.payment_id } : { credit_id: value.credit_id }), amount: value.amount, allocated_date: value.allocated_date, reason: value.reason }); }}><p>{debt.number} · {debt.currency_code} · {t('balance')}: {debt.balance}</p>{debt.kind === 'debit' && <div className="tabs">{['payment', 'credit'].map(v => <button key={v} type="button" className={v === resource ? 'selected' : ''} onClick={() => { setResource(v); setValue({ ...value, payment_id: '', credit_id: '' }); }}>{t(v === 'credit' ? 'credit_id' : 'payments')}</button>)}</div>}<Fields specs={[{ key: resource === 'payment' ? 'payment_id' : 'credit_id', type: 'select', integer: true, required: true, options }, { key: 'amount', type: 'decimal', required: true }, { key: 'allocated_date', type: 'date', required: true }, { key: 'reason', type: 'textarea', required: true, maxLength: 1000 }]} value={value} onChange={setValue} /><ErrorNotice error={job.error || payments.error || credits.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
function DebtAllocations({ id }: { id: number }) {
  const data = useQuery({ queryKey: ['/settle/allocations', id], queryFn: () => api<PageData>(`/settle/allocations?debt_id=${id}&limit=200`) });
  return <><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={columns.allocations} /></>;
}
function SettlementDocument({ id, permissions }: { id: string; permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [mode, setMode] = useState('');
  const data = useQuery({ queryKey: ['/settle/documents', id], queryFn: () => api<RecordData>(`/settle/documents/${id}`) });
  const doc = data.data;
  const money = permissions.includes('field.payment');
  const write = permissions.includes('settle.write') && money;
  const draft = doc && ['draft', 'rejected'].includes(doc.status);
  return <><PageHead title={doc?.number || t('loading')} subtitle="SETTLE"><Link className="link-button" to="/settle">{t('settle')}</Link><Reload onClick={() => { void data.refetch(); }} />{draft && write && <><button onClick={() => setMode('invoice')}>{t('invoice')}</button><button className="primary" onClick={() => setMode('submit')}>{t('submit')}</button></>}{doc && write && !['confirmed', 'cancelled'].includes(doc.status) && <button onClick={() => setMode('cancel')}>{t('cancel')}</button>}{doc && write && doc.status === 'confirmed' && <button onClick={() => setMode('adjustment')}>{t('adjustment')}</button>}</PageHead><ErrorNotice error={data.error} />{doc && <><section className="panel"><Table rows={[doc]} columns={['number', 'side', 'partner_name', 'currency_code', 'status', 'version', 'source_kind', 'original_id', 'due_date', 'gross_amount', 'variance_amount', 'invoice_number', 'invoice_date', 'note', 'reject_reason']} /><Table rows={doc.lines || []} columns={['source_line_id', 'qty', 'unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount']} /></section>{money && doc.match && <section className="panel"><h2>{t('invoice')}</h2><p>{t(doc.match.status)} · {t('tolerance_pct')}: {doc.match.tolerance_pct}%</p><Table rows={doc.match.lines} columns={['source_line_id', 'order_id', 'accepted_qty', 'invoice_qty', 'order_unit_price', 'invoice_unit_price', 'gross_delta']} /></section>}{doc.debt && <section className="panel"><h2>{t('debts')}</h2><Table rows={[doc.debt]} columns={columns.debts} />{write && <button onClick={() => setMode('allocate')}>{t('allocate')}</button>}<DebtAllocations id={doc.debt.id} /></section>}{money && <Attachments ownerType="settle.document" ownerId={doc.id} write={write} />}</>}
    {doc && mode === 'invoice' && <InvoiceEditor doc={doc} onClose={() => setMode('')} />}
    {doc?.debt && mode === 'allocate' && <AllocationEditor debt={doc.debt} onClose={() => setMode('')} />}
    {doc && ['submit', 'cancel'].includes(mode) && <RecordForm title={t(mode)} path={`/settle/documents/${id}/${mode}`} extra={{ version: doc.version }} specs={mode === 'cancel' ? [{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }] : []} onClose={() => setMode('')} />}
    {doc && mode === 'adjustment' && <RecordForm title={t('adjustment')} path={`/settle/documents/${id}/adjustments`} specs={[{ key: 'amount', type: 'decimal', required: true }, { key: 'origin_id', type: 'number', min: 1, required: true }, { key: 'reference', required: true, maxLength: 80 }, { key: 'reason', type: 'textarea', required: true, maxLength: 1000 }]} onSaved={r => navigate(`/settle/${r.id}`)} onClose={() => setMode('')} />}
  </>;
}
function InvoiceEditor({ doc, onClose }: { doc: RecordData; onClose: () => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>({ number: doc.invoice_number || '', date: doc.invoice_date || '' });
  const [lines, setLines] = useState<RecordData[]>(doc.lines.map((r: RecordData) => ({ source_line_id: r.source_line_id, qty: r.qty, unit_price: r.unit_price, tax_rate: r.tax_rate })));
  const job = useSettleSave(`/settle/documents/${doc.id}/invoice`, 'PUT', onClose);
  return <Drawer title={t('invoice')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ version: doc.version, number: value.number, date: value.date, lines }); }}><Fields specs={[{ key: 'number', label: t('invoice_number'), required: true, maxLength: 80 }, { key: 'date', label: t('invoice_date'), type: 'date', required: true }]} value={value} onChange={setValue} />{lines.map((line, i) => <div className="line-editor" key={line.source_line_id}><h3>{t('source_line_id')}: {line.source_line_id}</h3><Fields specs={[{ key: 'qty', type: 'decimal', required: true }, { key: 'unit_price', type: 'decimal', required: true }, { key: 'tax_rate', type: 'decimal', required: true }]} value={line} onChange={v => setLines(lines.map((l, idx) => idx === i ? v : l))} /></div>)}<ErrorNotice error={job.error} /><div className="drawer-actions"><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
