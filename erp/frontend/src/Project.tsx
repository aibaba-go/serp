import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { Attachments } from './Attachments';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useProjectWrite(onSaved: (doc: RecordData) => void) {
  const client = useQueryClient(), submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, body, method = 'POST' }: { path: string; body: RecordData; method?: string }) => {
    const content = JSON.stringify({ path, method, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: async doc => { await client.invalidateQueries({ queryKey: ['/project'] }); onSaved(doc); } });
}

export function Project({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), location = useLocation();
  const project = /^\/project\/projects\/([1-9][0-9]*)$/.exec(location.pathname);
  const measurement = /^\/project\/measurements\/([1-9][0-9]*)$/.exec(location.pathname);
  if (project) return <ProjectDetail key={project[1]} ident={project[1]} permissions={permissions} />;
  if (measurement) return <MeasurementDetail key={measurement[1]} ident={measurement[1]} permissions={permissions} />;
  if (location.pathname === '/project') return <ProjectList permissions={permissions} />;
  return <div className="empty">{t('noAccess')}</div>;
}

function ProjectList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [q, setQ] = useState(''), [offset, setOffset] = useState(0), [editing, setEditing] = useState(false);
  const path = `/project/projects?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/project', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const write = permissions.includes('project.write') && permissions.includes('field.cost');
  return <><PageHead title={t('engineeringProjects')} subtitle={t('projectBoundary')}><Reload onClick={() => { void data.refetch(); }} />{write && <Create onClick={() => setEditing(true)} />}</PageHead><input aria-label={t('search')} value={q} placeholder={t('search')} onChange={e => { setQ(e.target.value); setOffset(0); }} /><ErrorNotice error={data.error} /><Table rows={data.data?.items || []} columns={['code', 'title', 'status', 'boq_revision_id', 'contract_id']} onOpen={doc => navigate(`/project/projects/${doc.id}`)} /><Pagination total={data.data?.total || 0} limit={50} offset={offset} setOffset={setOffset} />{editing && <ProjectEditor permissions={permissions} onClose={() => setEditing(false)} onSaved={doc => navigate(`/project/projects/${doc.id}`)} />}</>;
}

function ProjectDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [action, setAction] = useState(''), [offset, setOffset] = useState(0);
  const data = useQuery({ queryKey: ['/project', 'agreement', ident], queryFn: ({ signal }) => api<RecordData>(`/project/projects/${ident}`, { signal }) });
  const history = useQuery({ queryKey: ['/project', 'measurements', ident, offset], queryFn: ({ signal }) => api<PageData>(`/project/projects/${ident}/measurements?limit=50&offset=${offset}`, { signal }) });
  const submit = useProjectWrite(() => {}), doc = data.data;
  const write = permissions.includes('project.write') && permissions.includes('field.cost');
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const editable = ['draft', 'rejected'].includes(doc.status);
  const tasks = doc.tasks.map((line: RecordData) => ({ ...line, unit: line.uom?.code, ...(doc.progress[line.key] || {}) }));
  return <><PageHead title={doc.code} subtitle={`${doc.title} · ${doc.contract.currency_code}`}><Link className="button" to="/project">{t('engineeringProjects')}</Link><Reload onClick={() => { void data.refetch(); }} />{write && editable && <button onClick={() => setAction('edit')}>{t('edit')}</button>}{write && doc.status === 'draft' && <button disabled={submit.isPending} onClick={() => submit.mutate({ path: `/project/projects/${ident}/submit`, body: { version: doc.version } })}>{t('submit')}</button>}{write && doc.status === 'active' && <button onClick={() => setAction('claim')}>{t('declareMeasuredWork')}</button>}</PageHead><Status value={doc.status} /><p className="muted">{t('projectBoundary')}</p><ErrorNotice error={data.error || history.error || submit.error} /><section className="panel"><h2>{t('projectAgreement')}</h2><Table rows={[doc]} columns={['boq_revision_id', 'contract_id', 'retention_percent', 'advance_recovery_percent', 'advance_cap_amount', 'version']} /><Table rows={[doc.contract]} columns={['number', 'partner_name', 'currency_code', 'payment_terms_days']} /><p className="contract-terms">{doc.contract.terms || '—'}</p></section><section className="panel"><h2>{t('projectTasks')}</h2><Table rows={tasks} columns={['key', 'name', 'unit', 'contracted_qty', 'recognized_qty', 'remaining_qty', 'unit_price', 'start_date', 'end_date']} /></section><section className="panel"><h2>{t('projectMaterials')}</h2><p className="muted">{t('projectMaterialHint')}</p><Table rows={doc.tasks.flatMap((task: RecordData) => (task.materials || []).map((material: RecordData) => ({ ...material, contractedTask: task.key, projectMaterialKey: material.key, projectMaterialProduct: material.product?.code || material.product_id, projectMaterialLocation: material.location_id, projectMaterialQty: material.qty, unit: material.product?.uom_code })))} columns={['contractedTask', 'projectMaterialKey', 'projectMaterialProduct', 'unit', 'projectMaterialLocation', 'projectMaterialQty', 'due_date', 'business_key']} /></section><section className="panel"><h2>{t('measurementHistory')}</h2><Table rows={history.data?.items || []} columns={['number', 'period', 'location', 'status', 'correction_of_id', 'gross_work_amount', 'payable_amount']} onOpen={row => navigate(`/project/measurements/${row.id}`)} /><Pagination total={history.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></section><Attachments ownerType="project.agreement" ownerId={doc.id} write={write && editable} />{action === 'edit' && <ProjectEditor permissions={permissions} doc={doc} onClose={() => setAction('')} onSaved={() => setAction('')} />}{action === 'claim' && <ClaimEditor project={doc} onClose={() => setAction('')} onSaved={row => navigate(`/project/measurements/${row.id}`)} />}</>;
}

function ProjectEditor({ doc, permissions, onClose, onSaved }: { doc?: RecordData; permissions: string[]; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>(doc ? { title: doc.title, note: doc.note } : { code: '', title: '', boq_revision_id: '', contract_id: '', retention_percent: '0', advance_recovery_percent: '0', advance_cap_amount: '0', note: '' });
  const [lines, setLines] = useState<RecordData[]>(doc ? doc.tasks.map((line: RecordData) => ({ key: line.key, qty: line.qty, start_date: line.start_date || '', end_date: line.end_date || '', materials: line.materials || [] })) : [{ key: '', qty: '1', start_date: '', end_date: '', materials: [] }]);
  const [version] = useState(doc?.version), [q, setQ] = useState(''), [offset, setOffset] = useState(0);
  const count = lines.reduce((total, line) => total + line.materials.length, 0);
  const productPath = `/master/products?active=true&q=${encodeURIComponent(q)}&limit=100&offset=${offset}`;
  const products = useQuery({ queryKey: ['/master/products', productPath], enabled: count > 0 && permissions.includes('master.read'), queryFn: ({ signal }) => api<PageData>(productPath, { signal }) });
  const locations = useQuery({ queryKey: ['/stock/locations'], enabled: count > 0 && permissions.includes('stock.read'), queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }) });
  const boqs = useQuery({ queryKey: ['/boq', 'project-selection'], enabled: !doc, queryFn: ({ signal }) => api<PageData>('/boq?status=published&limit=200', { signal }) });
  const contracts = useQuery({ queryKey: ['/trade/contracts', 'project-selection'], enabled: !doc, queryFn: ({ signal }) => api<PageData>('/trade/contracts?kind=sales&status=confirmed&limit=200', { signal }) });
  const selected = doc?.scope || boqs.data?.items.find(row => row.id === Number(value.boq_revision_id));
  const job = useProjectWrite(onSaved);
  const options = (selected?.lines || []).filter((line: RecordData) => line.kind === 'item').map((line: RecordData) => ({ value: line.key, label: `${line.key} · ${line.name}` }));
  const productOptions = (products.data?.items || []).filter(row => row.kind !== 'service').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` }));
  const locationOptions = (locations.data?.items || []).filter(row => row.active && row.usable && row.kind === 'internal').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` }));
  for (const material of lines.flatMap(line => line.materials)) {
    if (material.product_id && !productOptions.some(row => row.value === material.product_id)) productOptions.push({ value: material.product_id, label: material.product ? `${material.product.code} · ${label(material.product.name)}` : `#${material.product_id}` });
    if (material.location_id && !locationOptions.some(row => row.value === material.location_id)) locationOptions.push({ value: material.location_id, label: `#${material.location_id}` });
  }
  const specs: FieldSpec[] = [...(!doc ? [{ key: 'code', required: true, maxLength: 60 }, { key: 'boq_revision_id', type: 'select' as const, integer: true, required: true, options: (boqs.data?.items || []).filter(row => row.direction === 'income' && row.id === row.effective_revision_id).map(row => ({ value: row.id, label: `${row.code} R${row.revision}` })) }, { key: 'contract_id', type: 'select' as const, integer: true, required: true, options: (contracts.data?.items || []).filter(row => row.status === 'confirmed').map(row => ({ value: row.id, label: `${row.number} · ${row.title}` })) }] : []), { key: 'title', required: true, maxLength: 200 }, ...(!doc ? ['retention_percent', 'advance_recovery_percent', 'advance_cap_amount'].map(key => ({ key, type: 'decimal' as const, required: true })) : []), { key: 'note', type: 'textarea' }];
  return <Drawer title={t(doc ? 'edit' : 'create')} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    job.mutate({ path: doc ? `/project/projects/${doc.id}` : '/project/projects', method: doc ? 'PUT' : 'POST', body: { ...value, note: value.note || null, ...(doc ? { version } : {}), tasks: lines.map(line => ({ key: line.key, qty: line.qty, start_date: line.start_date || null, end_date: line.end_date || null, materials: line.materials.map((material: RecordData) => ({ key: material.key, product_id: Number(material.product_id), location_id: Number(material.location_id), qty: material.qty, due_date: material.due_date, business_key: material.business_key || null })) })) } });
  }}><Fields specs={specs} value={value} onChange={next => { if (next.boq_revision_id !== value.boq_revision_id) setLines([{ key: '', qty: '1', start_date: '', end_date: '', materials: [] }]); setValue(next); }} /><p className="muted">{t('projectAgreementFrozen')}</p><p className="muted">{t('projectMaterialHint')}</p>
    {count > 0 && permissions.includes('master.read') && <><label className="field"><span>{t('findProduct')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={products.data?.total || 0} offset={offset} limit={100} setOffset={setOffset} /></>}
    {lines.map((line, index) => <section className="panel" key={index}><Fields specs={[{ key: 'key', label: t('contractedTask'), type: 'select', required: true, options }, { key: 'qty', type: 'decimal', required: true }, { key: 'start_date', type: 'date' }, { key: 'end_date', type: 'date' }]} value={line} onChange={next => setLines(lines.map((row, i) => i === index ? next : row))} />
      {line.materials.map((material: RecordData, materialIndex: number) => <section className="panel" key={materialIndex}><Fields specs={[{ key: 'key', label: t('projectMaterialKey'), required: true, maxLength: 60 }, { key: 'product_id', label: t('projectMaterialProduct'), type: permissions.includes('master.read') ? 'select' : 'number', integer: true, required: true, min: 1, options: productOptions }, { key: 'location_id', label: t('projectMaterialLocation'), type: permissions.includes('stock.read') ? 'select' : 'number', integer: true, required: true, min: 1, options: locationOptions }, { key: 'qty', label: t('projectMaterialQty'), type: 'decimal', required: true }, { key: 'due_date', label: t('requiredDate'), type: 'date', required: true }, { key: 'business_key', maxLength: 100 }]} value={material} onChange={next => setLines(lines.map((row, i) => i === index ? { ...row, materials: row.materials.map((entry: RecordData, j: number) => j === materialIndex ? next : entry) } : row))} /><button type="button" onClick={() => setLines(lines.map((row, i) => i === index ? { ...row, materials: row.materials.filter((_: RecordData, j: number) => j !== materialIndex) } : row))}>{t('remove')}</button></section>)}
      <button type="button" disabled={count >= 1000} onClick={() => setLines(lines.map((row, i) => i === index ? { ...row, materials: [...row.materials, { key: '', product_id: '', location_id: '', qty: '', due_date: '', business_key: '' }] } : row))}>{t('addProjectMaterial')}</button><button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, i) => i !== index))}>{t('remove')}</button></section>)}
    <button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, { key: '', qty: '1', start_date: '', end_date: '', materials: [] }])}>{t('addLine')}</button><ErrorNotice error={boqs.error || contracts.error || products.error || locations.error || job.error} /><SaveButtons onClose={onClose} pending={job.isPending} /></form></Drawer>;
}

function MeasurementDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t } = useLocale(), navigate = useNavigate();
  const [action, setAction] = useState('');
  const data = useQuery({ queryKey: ['/project', 'measurement', ident], queryFn: ({ signal }) => api<RecordData>(`/project/measurements/${ident}`, { signal }) });
  const doc = data.data;
  const project = useQuery({ queryKey: ['/project', 'agreement', doc?.project_id], enabled: !!doc, queryFn: ({ signal }) => api<RecordData>(`/project/projects/${doc!.project_id}`, { signal }) });
  const write = permissions.includes('project.write') && permissions.includes('field.cost'), approve = permissions.includes('project.approve') && permissions.includes('field.cost');
  const job = useProjectWrite(() => {});
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  return <><PageHead title={doc.number} subtitle={`${doc.period} · ${doc.location}`}><Link className="button" to={`/project/projects/${doc.project_id}`}>{t('projectAgreement')}</Link><Reload onClick={() => { void data.refetch(); }} />{write && doc.status === 'draft' && <button disabled={job.isPending} onClick={() => job.mutate({ path: `/project/measurements/${ident}/submit`, body: { version: doc.version } })}>{t('submit')}</button>}{approve && doc.status === 'pending' && <button onClick={() => setAction('approve')}>{t('recognizeMeasuredWork')}</button>}{permissions.includes('project.approve') && doc.status === 'pending' && <button onClick={() => setAction('reject')}>{t('reject')}</button>}{write && doc.status === 'approved' && <button onClick={() => setAction('correct')}>{t('correctMeasurement')}</button>}</PageHead><Status value={doc.status} /><p className="muted">{t('measurementBoundary')}</p><ErrorNotice error={data.error || project.error || job.error} /><section className="panel"><Table rows={[doc]} columns={['period', 'location', 'correction_of_id', 'version', 'approved_at', 'reason', 'review_reason']} /><Table rows={doc.lines.map((line: RecordData) => ({ ...line, delta_qty: doc.delta_qty?.[line.key] }))} columns={['key', 'name', 'declared_input_qty', 'prior_recognized_qty', 'declared_qty', 'recognized_qty', 'disputed_qty', 'delta_qty', 'unit_price']} /></section><section className="panel"><h2>{t('measurementSettlementBasis')}</h2><Table rows={[doc]} columns={['gross_work_amount', 'retention_amount', 'advance_recovery_amount', 'deduction_amount', 'payable_amount']} />{doc.basis && doc.correction_of_id && <Table rows={[doc.basis.full_basis]} columns={['gross_work_amount', 'retention_amount', 'advance_recovery_amount', 'deduction_amount', 'payable_amount']} />}</section><Attachments ownerType="project.measurement" ownerId={doc.id} write={write && doc.status === 'draft'} />{(action === 'approve' || action === 'reject') && <ReviewEditor doc={doc} reject={action === 'reject'} onClose={() => setAction('')} onSaved={() => setAction('')} />}{action === 'correct' && project.data && <ClaimEditor project={project.data} original={doc} onClose={() => setAction('')} onSaved={row => navigate(`/project/measurements/${row.id}`)} />}</>;
}

function ClaimEditor({ project, original, onClose, onSaved }: { project: RecordData; original?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>({ period: original?.period || '', location: original?.location || '', reason: '', deduction_amount: original?.deduction_amount || '0' });
  const [lines, setLines] = useState<RecordData[]>(original ? original.lines.map((line: RecordData) => ({ key: line.key, declared_qty: line.recognized_qty, mode: 'incremental' })) : [{ key: '', declared_qty: '1', mode: 'incremental' }]);
  const job = useProjectWrite(onSaved);
  return <Drawer title={t(original ? 'correctMeasurement' : 'declareMeasuredWork')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/project/projects/${project.id}/measurements`, body: { ...value, lines, ...(original ? { correction_of_id: original.id } : {}) } }); }}><Fields specs={[{ key: 'period', required: true, maxLength: 7 }, { key: 'location', label: t('siteLocation'), required: true, maxLength: 200 }, { key: 'reason', type: 'textarea', required: true }, { key: 'deduction_amount', type: 'decimal', required: true }]} value={value} onChange={setValue} /><p className="muted">{t('measurementBoundary')}</p>{lines.map((line, index) => <section className="panel" key={index}><Fields specs={[{ key: 'key', label: t('contractedTask'), type: 'select', required: true, options: (original ? original.lines : project.tasks).map((row: RecordData) => ({ value: row.key, label: `${row.key} · ${row.name}` })) }, ...(!original ? [{ key: 'mode', label: t('declarationMode'), type: 'select' as const, required: true, options: [{ value: 'incremental', label: t('incrementalDeclaration') }, { value: 'cumulative', label: t('cumulativeDeclaration') }] }] : []), { key: 'declared_qty', type: 'decimal', required: true }]} value={line} onChange={next => setLines(lines.map((row, i) => i === index ? next : row))} />{!original && <button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, i) => i !== index))}>{t('remove')}</button>}</section>)}{!original && <button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, { key: '', declared_qty: '1', mode: 'incremental' }])}>{t('addLine')}</button>}<ErrorNotice error={job.error} /><SaveButtons onClose={onClose} pending={job.isPending} /></form></Drawer>;
}

function ReviewEditor({ doc, reject, onClose, onSaved }: { doc: RecordData; reject: boolean; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale(), [value, setValue] = useState<RecordData>({ reason: '' });
  const [version] = useState(doc.version), [lines, setLines] = useState<RecordData[]>(doc.lines.map((line: RecordData) => ({ key: line.key, recognized_qty: line.declared_qty })));
  const job = useProjectWrite(onSaved);
  return <Drawer title={t(reject ? 'reject' : 'recognizeMeasuredWork')} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/project/measurements/${doc.id}/${reject ? 'reject' : 'approve'}`, body: { version, reason: value.reason, ...(!reject ? { lines } : {}) } }); }}><Fields specs={[{ key: 'reason', type: 'textarea', required: true }]} value={value} onChange={setValue} />{!reject && lines.map((line, index) => <section className="panel" key={line.key}><p>{line.key}</p><Fields specs={[{ key: 'recognized_qty', type: 'decimal', required: true }]} value={line} onChange={next => setLines(lines.map((row, i) => i === index ? next : row))} /></section>)}<ErrorNotice error={job.error} /><SaveButtons onClose={onClose} pending={job.isPending} /></form></Drawer>;
}

function SaveButtons({ onClose, pending }: { onClose: () => void; pending: boolean }) {
  const { t } = useLocale();
  return <div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={pending}>{t('save')}</button></div>;
}
