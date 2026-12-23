import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { Attachments } from './Attachments';
import { useLocale } from './i18n';
import { Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useQualityWrite(onSaved: (doc: RecordData) => void) {
  const client = useQueryClient(), submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, body }: { path: string; body: RecordData }) => {
    const content = JSON.stringify({ path, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method: 'POST', body, key: submission.current.key });
  }, onSuccess: async doc => { await client.invalidateQueries({ queryKey: ['/quality'] }); onSaved(doc); } });
}

export function Quality({ permissions }: { permissions: string[] }) {
  const location = useLocation(), { t } = useLocale();
  const match = /^\/quality\/(inspections|standards|dispositions)\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <QualityDetail key={location.pathname} kind={match[1]} ident={match[2]} permissions={permissions} />;
  if (location.pathname === '/quality') return <QualityList permissions={permissions} />;
  return <div className="empty">{t('noAccess')}</div>;
}

function QualityList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [kind, setKind] = useState('inspections'), [q, setQ] = useState(''), [offset, setOffset] = useState(0), [editing, setEditing] = useState('');
  const path = `/quality/${kind}?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/quality', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const write = permissions.includes('quality.write');
  return <><PageHead title={t('qualityManagement')} subtitle={t('qualityBoundary')}><Reload onClick={() => { void data.refetch(); }} />{write && <><button onClick={() => setEditing('inspection')}>{t('recordInspection')}</button><button onClick={() => setEditing('standard')}>{t('createStandard')}</button></>}</PageHead><div className="tabs">{['inspections', 'standards'].map(tab => <button key={tab} className={kind === tab ? 'active' : ''} onClick={() => { setKind(tab); setOffset(0); }}>{t(tab)}</button>)}</div><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={kind === 'inspections' ? ['number', 'product_id', 'qty', 'result', 'remaining_qty', 'status'] : ['code', 'name', 'status', 'version']} onOpen={doc => navigate(`/quality/${kind}/${doc.id}`)} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />{editing === 'inspection' && <InspectionEditor onClose={() => setEditing('')} onSaved={doc => navigate(`/quality/inspections/${doc.id}`)} />}{editing === 'standard' && <StandardEditor onClose={() => setEditing('')} onSaved={doc => navigate(`/quality/standards/${doc.id}`)} />}</>;
}

function QualityDetail({ kind, ident, permissions }: { kind: string; ident: string; permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate(), [action, setAction] = useState('');
  const path = `/quality/${kind}/${ident}`;
  const data = useQuery({ queryKey: ['/quality', path], queryFn: ({ signal }) => api<RecordData>(path, { signal }) });
  const decisions = useQuery({ queryKey: ['/quality', 'dispositions', ident], enabled: kind === 'inspections', queryFn: ({ signal }) => api<PageData>(`${path}/dispositions`, { signal }) });
  const job = useQualityWrite(() => {}), doc = data.data;
  const write = permissions.includes('quality.write'), approve = permissions.includes('quality.approve');
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const title = doc.number || doc.code;
  const canSubmit = write && doc.status === 'draft' && kind !== 'standards' && (doc.kind !== 'concession' || permissions.includes('quality.concession'));
  return <><PageHead title={title} subtitle={doc.name || doc.reason}><Link className="button" to="/quality">{t('qualityManagement')}</Link><Reload onClick={() => { void data.refetch(); }} />{canSubmit && <button disabled={job.isPending} onClick={() => job.mutate({ path: `${path}/submit`, body: { version: doc.version } })}>{t('submit')}</button>}{kind === 'standards' && approve && doc.status === 'draft' && <button onClick={() => setAction('publish')}>{t('publishStandard')}</button>}{kind === 'inspections' && approve && doc.status === 'pending' && <><button onClick={() => setAction('approve')}>{t('approveInspection')}</button><button onClick={() => setAction('reject')}>{t('reject')}</button></>}{kind === 'inspections' && write && doc.status === 'approved' && doc.source_move_id && <button onClick={() => setAction('disposition')}>{t('createDisposition')}</button>}</PageHead><Status value={doc.status} /><p className="muted">{t('qualityBoundary')}</p><ErrorNotice error={data.error || decisions.error || job.error} />{kind === 'standards' ? <Table rows={doc.checks} columns={['key', 'name', 'minimum', 'maximum']} /> : kind === 'inspections' ? <><Table rows={[{ ...doc, result: t(doc.result) }]} columns={['product_id', 'source_move_id', 'qty', 'result', 'remaining_qty', 'version', 'review_reason']} /><section className="panel"><h2>{t('frozenInspectionEvidence')}</h2><Table rows={doc.checks.map((check: RecordData) => ({ ...check, measuredValue: check.value, passed: t(check.passed ? 'pass' : 'fail') }))} columns={['key', 'name', 'minimum', 'maximum', 'measuredValue', 'passed']} /><p>{doc.standard.code} · {doc.standard.name}</p></section><section className="panel"><h2>{t('dispositions')}</h2><Table rows={(decisions.data?.items || []).map(row => ({ ...row, kind: t(row.kind) }))} columns={['number', 'kind', 'qty', 'status', 'move_id', 'reason']} onOpen={row => navigate(`/quality/dispositions/${row.id}`)} /></section></> : <><Link className="button" to={`/quality/inspections/${doc.inspection_id}`}>{t('inspection')}</Link><Table rows={[doc]} columns={['kind', 'qty', 'to_location_id', 'status', 'move_id', 'reason', 'reject_reason', 'version']} /><p className="muted">{t('dispositionApprovalHint')}</p></>}{kind !== 'standards' && <Attachments ownerType={kind === 'inspections' ? 'quality.inspection' : 'quality.disposition'} ownerId={doc.id} write={write && doc.status === 'draft'} />}{action === 'disposition' && <DispositionEditor doc={doc} permissions={permissions} onClose={() => setAction('')} onSaved={row => navigate(`/quality/dispositions/${row.id}`)} />}{['publish', 'approve', 'reject'].includes(action) && <ReasonEditor path={`${path}/${action}`} version={doc.version} action={action} onClose={() => setAction('')} onSaved={() => setAction('')} />}</>;
}

function StandardEditor({ onClose, onSaved }: { onClose: () => void; onSaved: (doc: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ code: '', name: '' });
  const [checks, setChecks] = useState<RecordData[]>([{ key: '', name: '', minimum: '', maximum: '' }]);
  const job = useQualityWrite(onSaved);
  return <Drawer title={t('createStandard')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: '/quality/standards', body: { ...value, checks: checks.map(check => ({ ...check, minimum: check.minimum || null, maximum: check.maximum || null })) } }); }}><Fields specs={[{ key: 'code', required: true, maxLength: 60 }, { key: 'name', required: true, maxLength: 200 }]} value={value} onChange={setValue} />{checks.map((check, index) => <section className="panel" key={index}><Fields specs={[{ key: 'key', required: true, maxLength: 60 }, { key: 'name', required: true, maxLength: 200 }, { key: 'minimum', type: 'decimal' }, { key: 'maximum', type: 'decimal' }]} value={check} onChange={next => setChecks(checks.map((row, i) => i === index ? next : row))} /><button type="button" disabled={checks.length === 1} onClick={() => setChecks(checks.filter((_, i) => i !== index))}>{t('remove')}</button></section>)}<button type="button" disabled={checks.length >= 100} onClick={() => setChecks([...checks, { key: '', name: '', minimum: '', maximum: '' }])}>{t('addLine')}</button><ErrorNotice error={job.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function InspectionEditor({ onClose, onSaved }: { onClose: () => void; onSaved: (doc: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ standard_id: '', source_move_id: '', product_id: '', qty: '1', reason: '' });
  const [samples, setSamples] = useState<RecordData>({});
  const standards = useQuery({ queryKey: ['/quality', 'standard-selection'], queryFn: ({ signal }) => api<PageData>('/quality/standards?limit=200', { signal }) });
  const selected = standards.data?.items.find(row => row.id === Number(value.standard_id));
  const job = useQualityWrite(onSaved);
  const specs: FieldSpec[] = [{ key: 'standard_id', label: t('inspectionStandard'), type: 'select', integer: true, required: true, options: (standards.data?.items || []).filter(row => row.status === 'published').map(row => ({ value: row.id, label: `${row.code} · ${row.name}` })) }, { key: 'source_move_id', label: t('stock_move_id'), type: 'number', integer: true }, { key: 'product_id', label: t('manualInspectionProduct'), type: 'number', integer: true }, { key: 'qty', type: 'decimal', required: true }, { key: 'reason', type: 'textarea', required: true }];
  return <Drawer title={t('recordInspection')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: '/quality/inspections', body: { standard_id: value.standard_id, qty: value.qty, reason: value.reason, ...(value.source_move_id ? { source_move_id: value.source_move_id } : { product_id: value.product_id }), samples: (selected?.checks || []).map((check: RecordData) => ({ key: check.key, value: samples[check.key] })) } }); }}><Fields specs={specs} value={value} onChange={next => { if (next.standard_id !== value.standard_id) setSamples({}); setValue(next); }} /><p className="muted">{t('manualInspectionHint')}</p><Fields specs={(selected?.checks || []).map((check: RecordData) => ({ key: check.key, label: check.name, type: 'decimal', required: true }))} value={samples} onChange={setSamples} /><ErrorNotice error={standards.error || job.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function DispositionEditor({ doc, permissions, onClose, onSaved }: { doc: RecordData; permissions: string[]; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ kind: 'scrap', qty: doc.remaining_qty, reason: '', to_location_id: '' });
  const job = useQualityWrite(onSaved);
  const kinds = [...(doc.result === 'pass' ? ['release'] : []), ...(permissions.includes('quality.concession') ? ['concession'] : []), 'return', 'scrap', 'rework'];
  return <Drawer title={t('createDisposition')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/quality/inspections/${doc.id}/dispositions`, body: { kind: value.kind, qty: value.qty, reason: value.reason, ...(value.to_location_id ? { to_location_id: value.to_location_id } : {}) } }); }}><Fields specs={[{ key: 'kind', label: t('dispositionKind'), type: 'select', required: true, options: kinds.map(kind => ({ value: kind, label: t(kind) })) }, { key: 'qty', type: 'decimal', required: true }, { key: 'reason', type: 'textarea', required: true }, { key: 'to_location_id', label: t('dispositionDestination'), type: 'number', integer: true }]} value={value} onChange={setValue} /><p className="muted">{t('dispositionApprovalHint')}</p><ErrorNotice error={job.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function ReasonEditor({ path, version, action, onClose, onSaved }: { path: string; version: number; action: string; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ reason: '' }), [initialVersion] = useState(version);
  const job = useQualityWrite(onSaved);
  return <Drawer title={t(action === 'publish' ? 'publishStandard' : action === 'approve' ? 'approveInspection' : 'reject')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path, body: { version: initialVersion, reason: value.reason } }); }}><Fields specs={[{ key: 'reason', type: 'textarea', required: true }]} value={value} onChange={setValue} /><ErrorNotice error={job.error} /><SaveButtons pending={job.isPending} onClose={onClose} /></form></Drawer>;
}

function SaveButtons({ pending, onClose }: { pending: boolean; onClose: () => void }) {
  const { t } = useLocale();
  return <div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={pending}>{t('save')}</button></div>;
}
