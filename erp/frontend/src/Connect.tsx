import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import { Drawer, ErrorNotice, Fields, PageHead, Pagination, RecordForm, Reload, Status, Table } from './ui';
import type { PageData, RecordData } from './types';

function useConnectWrite(onSaved: (doc: RecordData) => void) {
  const client = useQueryClient(), submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, body }: { path: string; body: RecordData }) => {
    const content = JSON.stringify({ path, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method: 'POST', body, key: submission.current.key });
  }, onSuccess: async doc => { await client.invalidateQueries({ queryKey: ['/connect'] }); onSaved(doc); } });
}

export function Connect({ permissions }: { permissions: string[] }) {
  const location = useLocation(), { t } = useLocale();
  const match = /^\/connect\/inbox\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <InboxDetail key={location.pathname} ident={match[1]} permissions={permissions} />;
  if (location.pathname === '/connect') return <InboxList permissions={permissions} />;
  return <div className="empty">{t('noAccess')}</div>;
}

function InboxList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [kind, setKind] = useState('inbox'), [q, setQ] = useState(''), [offset, setOffset] = useState(0);
  const [action, setAction] = useState(''), [selected, setSelected] = useState<RecordData>();
  const path = `/connect/${kind}?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/connect', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const stats = useQuery({ queryKey: ['/connect', 'stats'], queryFn: ({ signal }) => api<RecordData>('/connect/stats', { signal }) });
  return <><PageHead title={t('documentInbox')} subtitle={t('connectBoundary')}><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('connect.manage') && <button onClick={() => setAction('source')}>{t('authorizeSource')}</button>}{permissions.includes('connect.receive') && <button onClick={() => setAction('receive')}>{t('deliverDocument')}</button>}</PageHead><ErrorNotice error={stats.error} />{stats.data && <section className="panel"><h2>{t('inboxProcessing')}</h2><Table rows={[{ total: stats.data.total, superseded: stats.data.superseded, conflict_count: stats.data.conflicting }]} columns={['total', 'superseded', 'conflict_count']} /><Table rows={Object.entries(stats.data.statuses || {}).map(([status, count]) => ({ status, count }))} columns={['status', 'count']} /></section>}<div className="tabs">{['inbox', 'sources'].map(tab => <button key={tab} className={kind === tab ? 'active' : ''} onClick={() => { setKind(tab); setOffset(0); }}>{t(tab === 'sources' ? 'connectSources' : tab)}</button>)}</div><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><ErrorNotice error={data.error} /><Table rows={(data.data?.items || []).map(row => ({ ...row, paused: t(row.paused ? 'sourcePaused' : 'sourceReady') }))} columns={kind === 'inbox' ? ['source_document_id', 'source_revision', 'document_sequence', 'document_type', 'status', 'conflict_count'] : ['code', 'name', 'source_system', 'source_org_id', 'paused', 'version']} onOpen={row => { if (kind === 'inbox') navigate(`/connect/inbox/${row.id}`); else { setSelected(row); setAction('control'); } }} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />{action === 'source' && <RecordForm title={t('authorizeSource')} path="/connect/sources" specs={[{ key: 'code', required: true, maxLength: 60 }, { key: 'name', required: true, maxLength: 200 }, { key: 'source_system', required: true, maxLength: 100 }, { key: 'source_org_id', required: true, maxLength: 100 }, { key: 'reason', type: 'textarea', required: true }]} onClose={() => setAction('')} onSaved={() => { void data.refetch(); }} />}{action === 'control' && selected && <SourceControl row={(data.data?.items || []).find(row => row.id === selected.id) || selected} permissions={permissions} onClose={() => setAction('')} />}{action === 'receive' && <ReceiveEditor onClose={() => setAction('')} onSaved={row => navigate(`/connect/inbox/${row.id}`)} />}</>;
}

function SourceControl({ row, permissions, onClose }: { row: RecordData; permissions: string[]; onClose: () => void }) {
  const { t } = useLocale();
  if (!permissions.includes('connect.manage')) return <Drawer title={row.code} onClose={onClose}><Table rows={[row]} columns={['code', 'name', 'source_system', 'source_org_id', 'version']} /></Drawer>;
  return <RecordForm title={t(row.paused ? 'resumeSource' : 'pauseSource')} path={`/connect/sources/${row.id}/${row.paused ? 'resume' : 'pause'}`} extra={{ version: row.version }} specs={[{ key: 'reason', type: 'textarea', required: true }]} onClose={onClose} />;
}

function InboxDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(), [mapping, setMapping] = useState(false);
  const path = `/connect/inbox/${ident}`;
  const data = useQuery({ queryKey: ['/connect', path], queryFn: ({ signal }) => api<RecordData>(path, { signal }) });
  const source = useQuery({ queryKey: ['/connect', path, 'payload'], enabled: permissions.includes('connect.payload'), queryFn: ({ signal }) => api<RecordData>(`${path}/payload`, { signal }) });
  const job = useConnectWrite(() => {}), doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const targetPermission = (permissions.includes('bom.read') && permissions.includes('bom.write')) || (permissions.includes('boq.read') && permissions.includes('boq.write') && permissions.includes('field.cost'));
  const transform = permissions.includes('connect.transform') && permissions.includes('connect.payload') && targetPermission && !doc.superseded && !doc.has_conflict && !['withdrawn', 'imported'].includes(doc.status);
  const process = transform && ['bom', 'boq'].includes(doc.target) && permissions.includes(doc.target + '.read') && permissions.includes(doc.target + '.write') && (doc.target !== 'boq' || permissions.includes('field.cost'));
  return <><PageHead title={`${doc.source_document_id} · ${doc.source_revision}`} subtitle={t('connectBoundary')}><Link className="button" to="/connect">{t('documentInbox')}</Link><Reload onClick={() => { void data.refetch(); if (permissions.includes('connect.payload')) void source.refetch(); }} />{transform && <button disabled={!source.data} onClick={() => setMapping(true)}>{t('mapDocument')}</button>}{process && ['mapped', 'failed'].includes(doc.status) && <button disabled={job.isPending} onClick={() => job.mutate({ path: `${path}/validate`, body: { version: doc.version } })}>{t('validateMapping')}</button>}{process && doc.status === 'validated' && <button disabled={job.isPending} onClick={() => job.mutate({ path: `${path}/import`, body: { version: doc.version } })}>{t('createBusinessDraft')}</button>}</PageHead><Status value={doc.status} /><ErrorNotice error={data.error || source.error || job.error} /><Table rows={[doc]} columns={['source_system', 'source_org_id', 'document_sequence', 'latest_sequence', 'conflict_count', 'version']} />{doc.superseded && <div className="alert">{t('supersededEvidence')}</div>}{doc.has_conflict && <div className="alert">{t('sourceConflict')}</div>}{doc.target_route && <Link className="button" to={doc.target_route}>{t('openBusinessDraft')}</Link>}{doc.validation_errors?.length > 0 && <section className="panel"><h2>{t('validationErrors')}</h2><Table rows={doc.validation_errors} columns={['field', 'message']} /></section>}{source.data && <><section className="panel"><h2>{t('sourcePayload')}</h2><pre className="source-payload" aria-label={t('sourcePayload')}>{JSON.stringify(source.data.payload, null, 2)}</pre></section><section className="panel"><h2>{t('attachments')}</h2><Table rows={(source.data.attachments || []).map((item: RecordData) => ({ name: item.name || item.id, availability: t('originalUnavailable') }))} columns={['name', 'availability']} /></section></>}<InboxEvidence ident={ident} permissions={permissions} />{mapping && source.data && <MappingEditor doc={doc} payload={source.data.payload} permissions={permissions} onClose={() => setMapping(false)} />}</>;
}

function InboxEvidence({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [offset, setOffset] = useState(0), [conflictOffset, setConflictOffset] = useState(0), [selected, setSelected] = useState<RecordData>();
  const path = `/connect/inbox/${ident}`;
  const versions = useQuery({ queryKey: ['/connect', path, 'versions', offset], queryFn: ({ signal }) => api<PageData>(`${path}/versions?limit=50&offset=${offset}`, { signal }) });
  const conflicts = useQuery({ queryKey: ['/connect', path, 'conflicts', conflictOffset], queryFn: ({ signal }) => api<PageData>(`${path}/conflicts?limit=50&offset=${conflictOffset}`, { signal }) });
  const payload = useQuery({ queryKey: ['/connect', path, 'conflict-payload', selected?.id], enabled: !!selected && permissions.includes('connect.payload'), queryFn: ({ signal }) => api<RecordData>(`${path}/conflicts/${selected?.id}/payload`, { signal }) });
  return <><ErrorNotice error={versions.error || conflicts.error} /><section className="panel"><h2>{t('sourceVersionHistory')}</h2><Table rows={versions.data?.items || []} columns={['source_revision', 'document_sequence', 'status', 'conflict_count']} onOpen={row => navigate(`/connect/inbox/${row.id}`)} /><Pagination total={versions.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></section>{!!conflicts.data?.total && <section className="panel"><h2>{t('conflictEvidence')}</h2><Table rows={(conflicts.data?.items || []).map(row => ({ ...row, kind: t(row.kind) }))} columns={['id', 'kind', 'payload_hash', 'created_at']} />{permissions.includes('connect.payload') && <div className="actions">{conflicts.data.items.map(row => <button key={row.id} title={String(row.id)} onClick={() => setSelected(row)}>{t('viewConflictEvidence')}</button>)}</div>}<Pagination total={conflicts.data.total} offset={conflictOffset} limit={50} setOffset={setConflictOffset} /></section>}{selected && <Drawer title={t('conflictEvidence')} onClose={() => setSelected(undefined)}><ErrorNotice error={payload.error} />{payload.data && <pre className="source-payload" aria-label={t('conflictingPayload')}>{JSON.stringify(payload.data.payload, null, 2)}</pre>}</Drawer>}</>;
}

function ReceiveEditor({ onClose, onSaved }: { onClose: () => void; onSaved: (doc: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ source_id: '', document: '' }), [error, setError] = useState<unknown>();
  const sources = useQuery({ queryKey: ['/connect', 'source-selection'], queryFn: ({ signal }) => api<PageData>('/connect/sources?limit=200', { signal }) });
  const job = useConnectWrite(onSaved);
  return <Drawer title={t('deliverDocument')} onClose={onClose}><form onSubmit={event => { event.preventDefault(); try { const body = JSON.parse(value.document); setError(undefined); job.mutate({ path: `/connect/sources/${value.source_id}/receive`, body }); } catch (failure) { setError(failure); } }}><Fields specs={[{ key: 'source_id', label: t('authorizedSource'), type: 'select', integer: true, required: true, options: (sources.data?.items || []).filter(row => !row.paused).map(row => ({ value: row.id, label: `${row.code} · ${row.name}` })) }, { key: 'document', label: t('documentJSON'), type: 'textarea', required: true, maxLength: 2000000 }]} value={value} onChange={setValue} /><p className="muted">{t('connectExactJSON')}</p><ErrorNotice error={error || sources.error || job.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function MappingEditor({ doc, payload, permissions, onClose }: { doc: RecordData; payload: RecordData; permissions: string[]; onClose: () => void }) {
  const { t } = useLocale();
  const targets = ['bom', 'boq'].filter(target => permissions.includes(target + '.read') && permissions.includes(target + '.write') && (target !== 'boq' || permissions.includes('field.cost')));
  const [value, setValue] = useState<RecordData>({ target: targets.includes(doc.document_type) ? doc.document_type : targets[0], code: '', product_id: '', base_qty: typeof payload.header.qty === 'string' ? payload.header.qty : '1', uom_id: '', reason: '', title: '', project_ref: '', direction: 'expense', currency_code: 'THB', tax_basis: 'exclusive' });
  const [lines, setLines] = useState<RecordData[]>((payload.lines || []).map((row: RecordData) => ({ source_line_id: row.id, product_id: '', qty: typeof row.qty === 'string' ? row.qty : '', kind: row.kind === 'group' ? 'group' : 'item', name: typeof row.name === 'string' ? row.name : '', parent_key: '', uom_id: '', budget_unit_price: '', contract_unit_price: '', estimate_unit_price: '' })));
  const boq = value.target === 'boq';
  const units = useQuery({ queryKey: ['/master', 'connect-units'], enabled: boq, queryFn: ({ signal }) => api<RecordData>('/master/uoms', { signal }) });
  const job = useConnectWrite(onClose);
  return <Drawer title={t('mapDocument')} onClose={onClose}><form onSubmit={event => {
    event.preventDefault();
    const header = Object.fromEntries((boq ? ['code', 'title', 'project_ref', 'direction', 'currency_code', 'tax_basis'] : ['code', 'product_id', 'base_qty', 'uom_id']).map(key => [key, { value: value[key] }]));
    const mapped = lines.map(row => ({ source_line_id: row.source_line_id, fields: Object.fromEntries((boq ? ['kind', 'name', 'parent_key', ...(row.kind === 'item' ? ['uom_id', 'qty', 'budget_unit_price', 'contract_unit_price', 'estimate_unit_price'] : [])] : ['product_id', 'qty']).filter(key => row[key] !== '').map(key => [key, { value: row[key] }])) }));
    job.mutate({ path: `/connect/inbox/${doc.id}/mapping`, body: { version: doc.version, target: value.target, reason: value.reason, header, lines: mapped } });
  }}><p className="muted">{t(boq ? 'connectBoqMappingHint' : 'connectMappingHint')}</p>
    <Fields specs={[{ key: 'target', label: t('draftTarget'), type: 'select', required: true, options: targets.map(target => ({ value: target, label: t(target) })) }, { key: 'code', required: true, maxLength: 60 }]} value={value} onChange={setValue} />
    {boq ? <Fields specs={[{ key: 'title', required: true }, { key: 'project_ref', required: true, maxLength: 120 }, { key: 'direction', label: t('boqDirection'), type: 'select', required: true, options: ['expense', 'income'].map(value => ({ value, label: t(value === 'income' ? 'boqIncome' : 'boqExpense') })) }, { key: 'currency_code', required: true, maxLength: 3 }, { key: 'tax_basis', type: 'select', required: true, options: ['exclusive', 'inclusive'].map(value => ({ value, label: t(value === 'inclusive' ? 'boqInclusive' : 'boqExclusive') })) }]} value={value} onChange={setValue} /> : <Fields specs={[{ key: 'product_id', type: 'number', required: true }, { key: 'base_qty', type: 'decimal', required: true }, { key: 'uom_id', type: 'number', required: true }]} value={value} onChange={setValue} />}
    <Fields specs={[{ key: 'reason', type: 'textarea', required: true }]} value={value} onChange={setValue} />
    {lines.map((row, index) => <section className="panel" key={row.source_line_id}><h2>{row.source_line_id}</h2>{boq ? <Fields specs={[{ key: 'kind', label: t('boqKind'), type: 'select', required: true, options: ['group', 'item'].map(value => ({ value, label: t(value === 'group' ? 'boqGroup' : 'boqItem') })) }, { key: 'name', required: true }, { key: 'parent_key', type: 'select', options: lines.filter(line => line.source_line_id !== row.source_line_id && line.kind === 'group').map(line => ({ value: line.source_line_id, label: line.source_line_id })) }, ...(row.kind === 'item' ? [{ key: 'uom_id', label: t('uom_id'), type: 'select' as const, integer: true, required: true, options: (units.data?.uoms || []).map((unit: RecordData) => ({ value: unit.id, label: unit.code })) }, { key: 'qty', type: 'decimal' as const, required: true }, ...['budget_unit_price', 'contract_unit_price', 'estimate_unit_price'].map(key => ({ key, type: 'decimal' as const }))] : [])]} value={row} onChange={next => setLines(lines.map((line, i) => i === index ? next : line))} /> : <Fields specs={[{ key: 'product_id', type: 'number', required: true }, { key: 'qty', type: 'decimal', required: true }]} value={row} onChange={next => setLines(lines.map((line, i) => i === index ? next : line))} />}</section>)}
    <ErrorNotice error={job.error || units.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function SaveButtons({ pending, onClose }: { pending: boolean; onClose: () => void }) {
  const { t } = useLocale();
  return <div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={pending}>{t('save')}</button></div>;
}
