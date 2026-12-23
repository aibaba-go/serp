import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { Attachments } from './Attachments';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

const lineFields = ['key', 'product_id', 'child_revision_id', 'qty', 'loss_type', 'loss_rate', 'fixed_qty'];
const newLine = () => ({ key: crypto.randomUUID(), product_id: '', child_revision_id: null, qty: '', loss_type: 'none', loss_rate: '0', fixed_qty: '0' });

function useBomWrite(onSaved: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({
    mutationFn: ({ path, method = 'POST', body }: { path: string; method?: string; body: RecordData }) => {
      const content = JSON.stringify({ path, method, body });
      if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
      return api<RecordData>(path, { method, body, key: submission.current.key });
    },
    onSuccess: async row => {
      client.setQueryData(['/bom', 'revision', String(row.id)], row);
      await client.invalidateQueries({ queryKey: ['/bom'] });
      onSaved(row);
    },
  });
}

export function Bom({ permissions }: { permissions: string[] }) {
  const location = useLocation();
  const match = /^\/bom\/revisions\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <BomDetail key={match[1]} ident={match[1]} permissions={permissions} />;
  if (location.pathname !== '/bom') return <BomUnavailable />;
  return <BomList permissions={permissions} />;
}

function BomUnavailable() {
  const { t } = useLocale();
  return <div className="empty">{t('noAccess')}</div>;
}

function BomList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/bom?q=${encodeURIComponent(q)}&status=${status}&offset=${offset}&limit=50`;
  const data = useQuery({ queryKey: ['/bom', 'list', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <>
    <PageHead title={t('bom')} subtitle={t('bomIntro')}>{permissions.includes('analytics.read') && <Link className="button" to="/analytics?theme=bom">{t('bomActivity')}</Link>}<Reload onClick={() => { void data.refetch(); }} />{permissions.includes('bom.write') && <Create onClick={() => setEditing(true)} />}</PageHead>
    <div className="toolbar"><input aria-label={t('searchBom')} placeholder={t('searchBom')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><select aria-label={t('status')} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['draft', 'pending', 'published', 'rejected', 'inactive'].map(s => <option key={s} value={s}>{t(s)}</option>)}</select></div>
    <ErrorNotice error={data.error} />
    {data.isPending ? <div className="empty">{t('loading')}</div> : <Table rows={data.data?.items || []} columns={['code', 'product_name', 'revision', 'base_qty', 'status']} onOpen={row => navigate(`/bom/revisions/${row.id}`)} />}
    <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    {editing && <BomEditor onClose={() => setEditing(false)} onSaved={row => navigate(`/bom/revisions/${row.id}`)} />}
  </>;
}

function BomEditor({ doc, onClose, onSaved }: { doc?: RecordData; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const [version] = useState(doc?.version);
  const [value, setValue] = useState<RecordData>(() => ({ code: doc?.code || '', product_id: doc?.product_id || '', base_qty: doc?.base_qty || '1', uom_id: doc?.uom_id || '', note: doc?.note || '' }));
  const [lines, setLines] = useState<RecordData[]>(() => doc?.lines.map((line: RecordData) => ({ ...line })) || [newLine()]);
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const productsPath = `/master/products?active=true&q=${encodeURIComponent(search)}&limit=100&offset=${offset}`;
  const products = useQuery({ queryKey: ['/master/products', productsPath], queryFn: ({ signal }) => api<PageData>(productsPath, { signal }) });
  const units = useQuery({ queryKey: ['/master/uoms'], queryFn: ({ signal }) => api<{ uoms: RecordData[] }>('/master/uoms', { signal }) });
  const selected = doc ? [{ id: doc.product_id, name: doc.product_name, code: doc.code, uom_id: doc.product.uom_id }, ...doc.lines.map((line: RecordData) => ({ id: line.product_id, name: line.name, code: line.code }))] : [];
  const choices = [...new Map([...selected, ...(products.data?.items || []).filter(p => p.kind !== 'service')].map(p => [p.id, p])).values()];
  const options = choices.map(p => ({ value: p.id, label: `${p.code} · ${label(p.name)}${p.uom_code ? ` · ${p.uom_code}` : ''}` }));
  const specs: FieldSpec[] = [
    ...(!doc ? [{ key: 'code', label: t('bomCode'), required: true, maxLength: 60 }, { key: 'product_id', label: t('outputProduct'), type: 'select' as const, integer: true, required: true, options }] : []),
    { key: 'base_qty', label: t('base_qty'), type: 'decimal', required: true },
    { key: 'uom_id', type: 'select', integer: true, required: true, options: (units.data?.uoms || []).map(u => ({ value: u.id, label: `${u.code} · ${label(u.name)}` })) },
    { key: 'note', type: 'textarea' },
  ];
  const job = useBomWrite(row => { onSaved(row); onClose(); });
  return <Drawer title={t(doc ? 'edit' : 'create')} onClose={onClose}>
    <form onSubmit={e => {
      e.preventDefault();
      const body = { ...(!doc ? { code: value.code, product_id: value.product_id } : { version }), base_qty: value.base_qty, uom_id: value.uom_id, note: value.note || null,
        lines: lines.map(line => Object.fromEntries(lineFields.map(key => [key, key === 'child_revision_id' ? line[key] || null : line[key]]))) };
      job.mutate({ path: doc ? `/bom/revisions/${doc.id}` : '/bom', method: doc ? 'PUT' : 'POST', body });
    }}>
      <label className="field"><span>{t('findProduct')}</span><input value={search} onChange={e => { setSearch(e.target.value); setOffset(0); }} /></label>
      <Pagination total={products.data?.total || 0} offset={offset} limit={100} setOffset={setOffset} />
      <Fields specs={specs} value={value} onChange={next => {
        if (!doc && next.product_id !== value.product_id) next.uom_id = choices.find(p => p.id === next.product_id)?.uom_id || '';
        setValue(next);
      }} />
      <p className="muted">{t('bomQuantityHint')}</p>
      {lines.map((line, index) => <BomLine key={line.key} line={line} options={options} onChange={next => setLines(lines.map((v, i) => i === index ? next : v))} onRemove={() => setLines(lines.filter((_, i) => i !== index))} />)}
      <button type="button" disabled={lines.length >= 500} onClick={() => setLines([...lines, newLine()])}>{t('addLine')}</button>
      <ErrorNotice error={products.error || units.error || job.error} />
      <div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t(job.isPending ? 'loading' : 'save')}</button></div>
    </form>
  </Drawer>;
}

function BomLine({ line, options, onChange, onRemove }: { line: RecordData; options: { value: number; label: string }[]; onChange: (line: RecordData) => void; onRemove: () => void }) {
  const { t, label } = useLocale();
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/bom?status=published&product_id=${line.product_id}&q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const children = useQuery({ queryKey: ['/bom', 'children', path], queryFn: ({ signal }) => api<PageData>(path, { signal }), enabled: !!line.product_id });
  const childOptions = (children.data?.items || []).map(row => ({ value: row.id, label: `${row.code} · R${row.revision} · ${label(row.product_name)}` }));
  if (line.child_revision_id && !childOptions.some(o => o.value === line.child_revision_id)) childOptions.push({ value: line.child_revision_id, label: `#${line.child_revision_id}` });
  return <fieldset className="bom-line"><legend>{t('component')}{line.uom_code ? ` · ${line.uom_code}` : ''}</legend>
    <Fields specs={[
      { key: 'product_id', label: t('component'), type: 'select', integer: true, required: true, options },
      { key: 'qty', label: t('componentQty'), type: 'decimal', required: true },
      { key: 'child_revision_id', label: t('childRevision'), type: 'select', integer: true, options: childOptions },
      { key: 'loss_type', label: t('lossType'), type: 'select', required: true, options: ['none', 'addition', 'yield'].map(s => ({ value: s, label: t(s) })) },
      { key: 'loss_rate', label: t('lossRate'), type: 'decimal', required: true },
      { key: 'fixed_qty', label: t('fixedLoss'), type: 'decimal', required: true },
    ]} value={line} onChange={next => {
      if (next.product_id !== line.product_id) { next.child_revision_id = null; next.uom_code = ''; }
      if (next.loss_type !== line.loss_type) next.loss_rate = next.loss_type === 'yield' ? '1' : '0';
      onChange(next);
    }} />
    {!!line.product_id && <><label className="field"><span>{t('findChildRevision')}</span><input value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label><Pagination total={children.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></>}
    <ErrorNotice error={children.error} /><button type="button" onClick={onRemove}>{t('remove')}</button>
  </fieldset>;
}

function BomDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t, label } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [action, setAction] = useState<'derive' | 'retire' | null>(null);
  const data = useQuery({ queryKey: ['/bom', 'revision', ident], queryFn: ({ signal }) => api<RecordData>(`/bom/revisions/${ident}`, { signal }) });
  const job = useBomWrite(() => {});
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const editable = permissions.includes('bom.write') && ['draft', 'rejected'].includes(doc.status);
  const published = ['published', 'inactive'].includes(doc.status);
  return <>
    <PageHead title={`${doc.code} · R${doc.revision}`} subtitle={label(doc.product_name)}><Link className="button" to="/bom">{t('bom')}</Link>{permissions.includes('analytics.read') && <Link className="button" to={`/analytics?theme=bom&bom_id=${doc.bom_id}&revision_id=${doc.id}`}>{t('bomActivity')}</Link>}<Reload onClick={() => { void data.refetch(); }} />
      {editable && <button disabled={job.isPending} onClick={() => setEditing(true)}>{t('edit')}</button>}
      {editable && doc.status === 'draft' && <button disabled={job.isPending || !doc.lines.length} onClick={() => job.mutate({ path: `/bom/revisions/${ident}/submit`, body: { version: doc.version } })}>{t('submit')}</button>}
      {published && permissions.includes('bom.write') && <button onClick={() => setAction('derive')}>{t('deriveRevision')}</button>}
      {doc.status === 'published' && permissions.includes('bom.publish') && <button onClick={() => setAction('retire')}>{t('retireRevision')}</button>}
    </PageHead>
    <ErrorNotice error={data.error || job.error} />
    <section className="panel"><div className="toolbar"><Status value={doc.status} /><span>{t('base_qty')}: {doc.base_qty} · {t('uom_id')} #{doc.uom_id}</span><span>{t('version')}: {doc.version}</span>{doc.source_revision_id && <Link to={`/bom/revisions/${doc.source_revision_id}`}>{t('sourceRevision')} #{doc.source_revision_id}</Link>}</div>
      {doc.note && <p>{doc.note}</p>}{doc.reason && <p>{t('reason')}: {doc.reason}</p>}{doc.reject_reason && <p className="alert error">{doc.reject_reason}</p>}
      {!editable && <p className="muted">{t('bomLockedHint')}</p>}
      <h2>{t('bomStructure')}</h2><Table rows={doc.lines} columns={['code', 'name', 'qty', 'uom_code', 'loss_type', 'loss_rate', 'fixed_qty', 'child_revision_id']} />
      <div className="actions">{doc.lines.filter((line: RecordData) => line.child_revision_id).map((line: RecordData) => <Link key={line.key} to={`/bom/revisions/${line.child_revision_id}`}>{line.code} · {t('childRevision')} #{line.child_revision_id}</Link>)}</div>
    </section>
    {published && <BomExpansion doc={doc} costs={permissions.includes('field.cost')} />}
    <BomHistory doc={doc} />
    <BomWhereUsed products={doc.lines} />
    <Attachments ownerType="bom.revision" ownerId={doc.id} write={editable} />
    {editing && <BomEditor doc={doc} onClose={() => setEditing(false)} onSaved={() => {}} />}
    {action && <BomAction doc={doc} action={action} onClose={() => setAction(null)} onSaved={row => { setAction(null); if (action === 'derive') navigate(`/bom/revisions/${row.id}`); }} />}
  </>;
}

function BomAction({ doc, action, onClose, onSaved }: { doc: RecordData; action: 'derive' | 'retire'; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t } = useLocale();
  const [reason, setReason] = useState('');
  const job = useBomWrite(onSaved);
  const title = t(action === 'derive' ? 'deriveRevision' : 'retireRevision');
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate({ path: `/bom/revisions/${doc.id}/${action}`, body: { version: doc.version, reason } }); }}><label className="field"><span>{t('reason')}</span><textarea required maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} /></label><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending || !reason.trim()}>{title}</button></div></form></Drawer>;
}

function BomExpansion({ doc, costs }: { doc: RecordData; costs: boolean }) {
  const { t } = useLocale();
  const [input, setInput] = useState({ qty: '1', batches: 1 });
  const [params, setParams] = useState(input);
  const path = `/bom/revisions/${doc.id}/expand?qty=${encodeURIComponent(params.qty)}&batches=${params.batches}`;
  const data = useQuery({ queryKey: ['/bom', 'expand', path], queryFn: ({ signal }) => api<RecordData>(path, { signal }) });
  const columns = ['code', 'name', 'qty', 'uom_code', ...(costs ? ['unit_cost', 'cost'] : [])];
  return <section className="panel"><h2>{t('explosion')}</h2><form className="toolbar" onSubmit={e => { e.preventDefault(); setParams({ ...input }); }}><Fields specs={[{ key: 'qty', label: `${t('outputQty')} · ${doc.product.uom_code}`, type: 'decimal', required: true }, { key: 'batches', label: t('batches'), type: 'number', min: 1, max: 1000000, required: true }]} value={input} onChange={v => setInput({ qty: v.qty, batches: v.batches })} /><button disabled={data.isFetching}>{t('calculate')}</button></form><p className="muted">{t('fixedLossHint')}</p><ErrorNotice error={data.error} />
    {data.isPending ? <p>{t('loading')}</p> : data.data && <><h3>{t('expandedStructure')}</h3><Table rows={data.data.structure || []} columns={['depth', ...columns, 'child_revision_id']} /><h3>{t('rawExplosion')}</h3><Table rows={data.data.leaves || []} columns={columns} />
      {costs && <section className="bom-estimate" aria-label={t('costEstimate')}><h3>{t('costEstimate')}</h3><strong>{data.data.cost_total ?? t('unknown')}</strong><p>{t(data.data.completeness === 'missing' ? 'costIncomplete' : data.data.completeness === 'restricted' ? 'masked' : 'complete')}</p><small>{t('standardCostHint')}</small></section>}
    </>}
  </section>;
}

function BomHistory({ doc }: { doc: RecordData }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [other, setOther] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/bom?bom_id=${doc.bom_id}&limit=50&offset=${offset}`;
  const history = useQuery({ queryKey: ['/bom', 'history', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const compare = useQuery({ queryKey: ['/bom', 'compare', doc.id, other], queryFn: ({ signal }) => api<RecordData>(`/bom/revisions/${doc.id}/compare?other_id=${other}`, { signal }), enabled: !!other });
  return <section className="panel"><h2>{t('revisionHistory')}</h2><ErrorNotice error={history.error || compare.error} /><Table rows={history.data?.items || []} columns={['revision', 'status', 'reason']} onOpen={row => navigate(`/bom/revisions/${row.id}`)} /><Pagination total={history.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /><label className="field"><span>{t('compareRevision')}</span><select value={other} onChange={e => setOther(e.target.value)}><option value="">—</option>{(history.data?.items || []).filter(row => row.id !== doc.id).map(row => <option key={row.id} value={row.id}>R{row.revision}</option>)}</select></label>
    {compare.isFetching && <p>{t('loading')}</p>}{compare.data && <><p>R{compare.data.from_revision} → R{compare.data.to_revision} · {t('headerChanged')}: {t(compare.data.header_changed ? 'yes' : 'no')}</p><Table rows={compare.data.lines.map((line: RecordData) => ({ ...line, before: line.before ? JSON.stringify(line.before) : '—', after: line.after ? JSON.stringify(line.after) : '—' }))} columns={['key', 'change', 'before', 'after']} /></>}
  </section>;
}

function BomWhereUsed({ products }: { products: RecordData[] }) {
  const { t, label } = useLocale();
  const navigate = useNavigate();
  const [product, setProduct] = useState('');
  const [offset, setOffset] = useState(0);
  const path = `/bom/where-used?product_id=${product}&limit=50&offset=${offset}`;
  const data = useQuery({ queryKey: ['/bom', 'where-used', path], queryFn: ({ signal }) => api<PageData>(path, { signal }), enabled: !!product });
  const options = [...new Map(products.map(p => [p.product_id, p])).values()];
  return <section className="panel"><h2>{t('whereUsed')}</h2><label className="field"><span>{t('component')}</span><select value={product} onChange={e => { setProduct(e.target.value); setOffset(0); }}><option value="">—</option>{options.map(p => <option key={p.product_id} value={p.product_id}>{p.code} · {label(p.name)}</option>)}</select></label><ErrorNotice error={data.error} />{data.isFetching ? <p>{t('loading')}</p> : data.data && <><Table rows={data.data.items} columns={['code', 'product_name', 'revision', 'status']} onOpen={row => navigate(`/bom/revisions/${row.id}`)} /><Pagination total={data.data.total || 0} offset={offset} limit={50} setOffset={setOffset} /></>}</section>;
}
