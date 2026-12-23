import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { Attachments } from './Attachments';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useBoqWrite(onSaved: (doc: RecordData) => void) {
  const client = useQueryClient(), submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, body, method = 'POST' }: { path: string; body: RecordData; method?: string }) => {
    const content = JSON.stringify({ path, method, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: async doc => { await client.invalidateQueries({ queryKey: ['/boq'] }); onSaved(doc); } });
}

export function Boq({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), location = useLocation();
  const detail = /^\/boq\/revisions\/([1-9][0-9]*)$/.exec(location.pathname);
  if (detail) return <BoqDetail key={detail[1]} ident={detail[1]} permissions={permissions} />;
  if (location.pathname === '/boq') return <BoqList permissions={permissions} />;
  return <div className="empty">{t('noAccess')}</div>;
}

function BoqList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [q, setQ] = useState(''), [offset, setOffset] = useState(0), [editing, setEditing] = useState(false);
  const path = `/boq?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/boq', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <><PageHead title={t('boq')} subtitle={t('boqBoundary')}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('boq.write') && permissions.includes('field.cost') && <Create onClick={() => setEditing(true)} />}</PageHead><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={['code', 'title', 'project_ref', 'revision', 'status', 'original_revision_id', 'effective_revision_id']} onOpen={doc => navigate(`/boq/revisions/${doc.id}`)} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />{editing && <BoqEditor onClose={() => setEditing(false)} onSaved={doc => navigate(`/boq/revisions/${doc.id}`)} />}</>;
}

function BoqDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [action, setAction] = useState(''), [comparing, setComparing] = useState(false);
  const data = useQuery({ queryKey: ['/boq', ident], queryFn: ({ signal }) => api<RecordData>(`/boq/revisions/${ident}`, { signal }) });
  const doc = data.data, writable = permissions.includes('boq.write') && permissions.includes('field.cost'), editable = doc && ['draft', 'rejected'].includes(doc.status);
  const history = useQuery({ queryKey: ['/boq', 'history', doc?.boq_id], enabled: !!doc, queryFn: ({ signal }) => api<PageData>(`/boq?boq_id=${doc!.boq_id}&limit=200`, { signal }) });
  const comparison = useQuery({ queryKey: ['/boq', 'compare', ident, doc?.original_revision_id], enabled: comparing && !!doc?.original_revision_id,
    queryFn: ({ signal }) => api<RecordData>(`/boq/revisions/${ident}/compare?other_id=${doc!.original_revision_id}`, { signal }) });
  const submit = useBoqWrite(() => {});
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  return <><PageHead title={doc.code} subtitle={`${doc.title} · ${doc.project_ref} · ${t(doc.direction === 'income' ? 'boqIncome' : 'boqExpense')} · ${doc.currency_code}`}><Link className="button" to="/boq">{t('boq')}</Link><Reload onClick={() => { void data.refetch(); }} />{writable && editable && <button onClick={() => setAction('edit')}>{t('edit')}</button>}{writable && doc.status === 'draft' && <button disabled={submit.isPending} onClick={() => submit.mutate({ path: `/boq/revisions/${ident}/submit`, body: { version: doc.version } })}>{t('submit')}</button>}{writable && doc.status === 'published' && doc.effective_revision_id === doc.id && <button onClick={() => setAction('derive')}>{t('boqDerive')}</button>}{doc.original_revision_id && <button onClick={() => setComparing(!comparing)}>{t('boqCompare')}</button>}</PageHead><Status value={doc.status} /><p className="muted">{t('boqBoundary')}</p><ErrorNotice error={data.error || submit.error || comparison.error || history.error} /><section className="panel"><Table rows={[{ ...doc, tax_basis: t(doc.tax_basis === 'inclusive' ? 'boqInclusive' : 'boqExclusive') }]} columns={['revision', 'original_revision_id', 'effective_revision_id', 'tax_basis']} /><Table rows={[doc.summary]} columns={['budget_amount', 'contract_amount', 'estimate_amount']} /></section><section className="panel"><h2>{t('boqLines')}</h2><Table rows={doc.lines.map((line: RecordData) => ({ ...line, kind: t(line.kind === 'group' ? 'boqGroup' : 'boqItem'), unit: line.uom?.code }))} columns={['key', 'parent_key', 'kind', 'name', 'spec', 'unit', 'qty', 'budget_unit_price', 'contract_unit_price', 'estimate_unit_price']} /></section><section className="panel"><h2>{t('boqQuantityUnits')}</h2><Table rows={Object.entries(doc.summary.quantities_by_uom).map(([uom_id, qty]) => ({ uom_id, qty }))} columns={['uom_id', 'qty']} /></section><section className="panel"><h2>{t('boqGroupedAmounts')}</h2><Table rows={Object.entries(doc.summary.groups).map(([key, amounts]) => ({ key, ...(amounts as RecordData) }))} columns={['key', 'budget_amount', 'contract_amount', 'estimate_amount']} /></section>{comparing && comparison.data && <section className="panel"><h2>{t('boqCompare')}</h2><Table rows={comparison.data.lines.map((line: RecordData) => ({ key: line.key, change: t(line.change), before: line.before ? JSON.stringify(line.before) : null, after: line.after ? JSON.stringify(line.after) : null }))} columns={['key', 'change', 'before', 'after']} /></section>}<section className="panel"><h2>{t('boqHistory')}</h2><Table rows={history.data?.items || []} columns={['revision', 'status', 'reason', 'published_at']} onOpen={row => navigate(`/boq/revisions/${row.id}`)} /></section><Attachments ownerType="boq.revision" ownerId={doc.id} write={writable && !!editable} />{action === 'edit' && <BoqEditor doc={doc} onClose={() => setAction('')} onSaved={() => setAction('')} />}{action === 'derive' && <DeriveEditor doc={doc} onClose={() => setAction('')} onSaved={row => navigate(`/boq/revisions/${row.id}`)} />}</>;
}

const newLine = (): RecordData => ({ key: crypto.randomUUID(), parent_key: '', kind: 'item', name: '', spec: '', uom_id: '', qty: '1', budget_unit_price: '', contract_unit_price: '', estimate_unit_price: '' });
function lineBody(line: RecordData): RecordData {
  return { key: line.key, parent_key: line.parent_key || null, kind: line.kind, name: line.name, spec: line.spec || null,
    uom_id: line.kind === 'item' ? Number(line.uom_id) : null, qty: line.kind === 'item' ? line.qty : null,
    ...Object.fromEntries(['budget', 'contract', 'estimate'].map(kind => [`${kind}_unit_price`, line.kind === 'item' && line[`${kind}_unit_price`] !== '' ? line[`${kind}_unit_price`] ?? null : null])) };
}
function BoqEditor({ doc, onClose, onSaved }: { doc?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>(doc ? { title: doc.title, note: doc.note } : { code: '', title: '', project_ref: '', direction: 'expense', currency_code: 'THB', tax_basis: 'exclusive', note: '' });
  const [lines, setLines] = useState<RecordData[]>(doc ? doc.lines.map((line: RecordData) => ({ ...line, parent_key: line.parent_key || '', spec: line.spec || '', qty: line.qty ?? '', uom_id: line.uom_id ?? '', budget_unit_price: line.budget_unit_price ?? '', contract_unit_price: line.contract_unit_price ?? '', estimate_unit_price: line.estimate_unit_price ?? '' })) : [newLine()]);
  const [version] = useState(doc?.version), units = useQuery({ queryKey: ['/master/uoms'], queryFn: ({ signal }) => api<RecordData>('/master/uoms', { signal }) });
  const job = useBoqWrite(onSaved);
  const specs: FieldSpec[] = [...(!doc ? [{ key: 'code', required: true, maxLength: 60 }, { key: 'project_ref', required: true, maxLength: 120 }, { key: 'direction', label: t('boqDirection'), type: 'select' as const, required: true, options: ['expense', 'income'].map(value => ({ value, label: t(value === 'income' ? 'boqIncome' : 'boqExpense') })) }, { key: 'currency_code', required: true, maxLength: 3 }, { key: 'tax_basis', type: 'select' as const, required: true, options: ['exclusive', 'inclusive'].map(value => ({ value, label: t(value === 'exclusive' ? 'boqExclusive' : 'boqInclusive') })) }] : []), { key: 'title', required: true, maxLength: 200 }, { key: 'note', type: 'textarea' }];
  return <Drawer title={t(doc ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: doc ? `/boq/revisions/${doc.id}` : '/boq', method: doc ? 'PUT' : 'POST', body: { ...value, note: value.note || null, ...(doc ? { version } : {}), lines: lines.map(lineBody) } }); }}><Fields specs={specs} value={value} onChange={setValue} /><p className="muted">{t('boqFrozen')}</p>{lines.map((line, index) => <section className="panel" key={index}><Fields specs={[{ key: 'key', required: true, maxLength: 60 }, { key: 'kind', label: t('boqKind'), type: 'select', required: true, options: ['item', 'group'].map(value => ({ value, label: t(value === 'group' ? 'boqGroup' : 'boqItem') })) }, { key: 'parent_key', type: 'select', options: lines.filter(row => row.kind === 'group' && row.key !== line.key).map(row => ({ value: row.key, label: row.name || row.key })) }, { key: 'name', required: true, maxLength: 200 }, { key: 'spec', type: 'textarea' }, ...(line.kind === 'item' ? [{ key: 'uom_id', label: t('boqUnit'), type: 'select' as const, required: true, options: (units.data?.uoms || []).map((unit: RecordData) => ({ value: unit.id, label: `${unit.code} · ${label(unit.name)}` })) }, { key: 'qty', type: 'decimal' as const, required: true }, ...['budget', 'contract', 'estimate'].map(kind => ({ key: `${kind}_unit_price`, type: 'decimal' as const }))] : [])]} value={line} onChange={next => setLines(lines.map((row, i) => i === index ? next : row))} /><button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, i) => i !== index))}>{t('remove')}</button></section>)}<button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, newLine()])}>{t('addLine')}</button><ErrorNotice error={units.error || job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}

function DeriveEditor({ doc, onClose, onSaved }: { doc: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale(), [reason, setReason] = useState<RecordData>({ reason: '' }), job = useBoqWrite(onSaved);
  return <Drawer title={t('boqDerive')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/boq/revisions/${doc.id}/derive`, body: { version: doc.version, reason: reason.reason } }); }}><Fields specs={[{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }]} value={reason} onChange={setReason} /><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
