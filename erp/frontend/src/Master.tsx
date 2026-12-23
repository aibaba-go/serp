import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './api';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Export, Fields, PageHead, Pagination, RecordForm, Reload, Table, type FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

export function Master({ entity, permissions }: { entity: 'products' | 'partners'; permissions: string[] }) {
  const { t, label } = useLocale();
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<RecordData | null>(null);
  const [viewing, setViewing] = useState<RecordData | null>(null);
  const [detailError, setDetailError] = useState<unknown>();
  const path = `/master/${entity}`;
  const data = useQuery({ queryKey: [path, q, offset], queryFn: ({ signal }) => api<PageData>(`${path}?limit=50&offset=${offset}&q=${encodeURIComponent(q)}`, { signal }) });
  const units = useQuery({ queryKey: ['/master/uoms'], queryFn: () => api('/master/uoms'), enabled: !!editing && entity === 'products' });
  const taxes = useQuery({ queryKey: ['/master/taxes'], queryFn: () => api('/master/taxes'), enabled: !!editing && entity === 'products' });
  const currencies = useQuery({ queryKey: ['/master/currencies'], queryFn: () => api('/master/currencies'), enabled: !!editing && entity === 'partners' });
  const choices = (keys: string[]) => keys.map(value => ({ value, label: t(value) }));
  const specs: FieldSpec[] = entity === 'products' ? [
    { key: 'code', required: true, maxLength: 60 }, { key: 'name', required: true, maxLength: 200 }, { key: 'spec', maxLength: 400 },
    { key: 'kind', type: 'select', required: true, default: 'raw', options: choices(['raw', 'part', 'semi', 'finished', 'auxiliary', 'service']) },
    { key: 'procurement', type: 'select', default: 'buy', options: choices(['buy', 'make', 'subcontract']) },
    { key: 'tracking', type: 'select', default: 'none', options: choices(['none', 'lot']) },
    { key: 'uom_id', type: 'select', required: true, integer: true, options: (units.data?.uoms || []).filter((u: RecordData) => u.active).map((u: RecordData) => ({ value: u.id, label: `${u.code} · ${label(u.name)}` })) },
    { key: 'barcode', maxLength: 60 }, { key: 'min_qty', type: 'decimal' }, { key: 'max_qty', type: 'decimal' },
    { key: 'multiple_qty', type: 'decimal' }, { key: 'lead_time_days', type: 'number', min: 0, max: 3650 },
    { key: 'default_tax_id', type: 'select', integer: true, options: (taxes.data || []).filter((x: RecordData) => x.active).map((x: RecordData) => ({ value: x.id, label: `${x.code} · ${x.rate}%` })) },
    ...(permissions.includes('field.cost') ? [{ key: 'standard_cost', type: 'decimal' as const }] : []),
    ...(permissions.includes('field.sales_price') ? [{ key: 'sales_price', type: 'decimal' as const }] : []),
    { key: 'active', type: 'checkbox', default: true }, { key: 'notes', type: 'textarea' },
  ] : [
    ...(!editing?.id ? [{ key: 'code', maxLength: 40 }] : []), { key: 'name', required: true, maxLength: 200 }, { key: 'is_customer', type: 'checkbox', default: true }, { key: 'is_supplier', type: 'checkbox' },
    { key: 'tax_id', maxLength: 40, nullable: true }, { key: 'phone', maxLength: 60, nullable: true }, { key: 'email', maxLength: 160, nullable: true }, { key: 'address', type: 'textarea', nullable: true },
    { key: 'delivery_address', type: 'textarea', nullable: true }, { key: 'country', maxLength: 2, nullable: true }, { key: 'notes', type: 'textarea', nullable: true },
    { key: 'currency_code', type: 'select', nullable: true, options: (currencies.data || []).filter((x: RecordData) => x.active).map((x: RecordData) => ({ value: x.code, label: `${x.code} · ${label(x.name)}` })) },
    { key: 'payment_terms_days', type: 'number', min: 0, max: 365, default: 30 },
    ...(permissions.includes('field.payment') ? [{ key: 'bank_name', maxLength: 120, nullable: true }, { key: 'bank_account', maxLength: 60, nullable: true }, { key: 'bank_account_name', maxLength: 160, nullable: true }, { key: 'credit_limit', type: 'decimal' as const, nullable: true }] : []),
    { key: 'active', type: 'checkbox', default: true },
  ];
  const columns = entity === 'products' ? ['code', 'name', 'spec', 'kind', 'uom_code', 'tracking', 'active'] : ['code', 'name', 'is_customer', 'is_supplier', 'phone', 'currency_code', 'active'];
  async function open(row: RecordData) { setDetailError(undefined); try { const detail = await api(`${path}/${row.id}`); if (permissions.includes('master.write')) setEditing(detail); else setViewing(detail); } catch (e) { setDetailError(e); } }
  return <><PageHead title={t(entity === 'products' ? 'product_id' : 'partner_name')} subtitle="MASTER"><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('data.export') && <Export path={`${path}/export`} filename={`${entity}.csv`} />}{permissions.includes('master.write') && <Create onClick={() => setEditing({})} />}</PageHead>
    <ErrorNotice error={data.error || detailError} /><section className="panel"><form className="toolbar" onSubmit={e => { e.preventDefault(); setOffset(0); setQ(search); }}><input aria-label={t('search')} placeholder={t('search')} value={search} onChange={e => setSearch(e.target.value)} /><button>{t('search')}</button></form>
      {data.isPending ? <div className="empty">{t('loading')}</div> : <Table rows={data.data?.items || []} columns={columns} onOpen={row => { void open(row); }} />}
      <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    </section>
    {editing && (entity === 'partners' ? <PartnerEditor row={editing} specs={specs} onClose={() => setEditing(null)} /> : <RecordForm title={t(editing.id ? 'edit' : 'create')} specs={specs} initial={editing} path={editing.id ? `${path}/${editing.id}` : path} method={editing.id ? 'PUT' : 'POST'} extra={editing.id ? { version: editing.version } : {}} onClose={() => setEditing(null)} />)}
    {viewing && <Drawer title={t('details')} onClose={() => setViewing(null)}><Table rows={[viewing]} columns={specs.map(spec => spec.key)} />{entity === 'partners' && <><h3>{t('contacts')}</h3><Table rows={viewing.contacts || []} columns={['name', 'title', 'phone', 'email']} /></>}</Drawer>}
  </>;
}
function PartnerEditor({ row, specs, onClose }: { row: RecordData; specs: FieldSpec[]; onClose: () => void }) {
  const { t } = useLocale();
  const client = useQueryClient();
  const [value, setValue] = useState<RecordData>(() => Object.fromEntries(specs.map(spec => [spec.key, row[spec.key] ?? spec.default ?? (spec.type === 'checkbox' ? false : '')])));
  const [contacts, setContacts] = useState<RecordData[]>(row.contacts || []);
  const submission = useRef({ content: '', key: '' });
  const job = useMutation({ mutationFn: () => {
    const body: RecordData = { contacts: contacts.map(contact => ({ name: contact.name, title: contact.title || null, phone: contact.phone || null, email: contact.email || null })), ...(row.id ? { version: row.version } : {}) };
    for (const spec of specs) {
      if (value[spec.key] !== '' && value[spec.key] !== undefined) body[spec.key] = value[spec.key];
      else if (spec.nullable) body[spec.key] = null;
    }
    const path = `/master/partners${row.id ? '/' + row.id : ''}`;
    const method = row.id ? 'PUT' : 'POST';
    const content = JSON.stringify({ path, method, body });
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api(path, { method, body, key: submission.current.key });
  }, onSuccess: async () => { await client.invalidateQueries(); onClose(); } });
  return <Drawer title={t(row.id ? 'edit' : 'create')} onClose={onClose}><form onSubmit={event => { event.preventDefault(); job.mutate(); }}>{row.id && <p>{row.code}</p>}<Fields specs={specs} value={value} onChange={setValue} /><h3>{t('contacts')}</h3>{contacts.map((contact, i) => <section className="line-editor" role="group" aria-label={`${t('contact')} ${i + 1}`} key={i}><Fields specs={[{ key: 'name', required: true, maxLength: 120 }, { key: 'title', maxLength: 80 }, { key: 'phone', maxLength: 60 }, { key: 'email', maxLength: 160 }]} value={contact} onChange={next => setContacts(contacts.map((item, index) => index === i ? next : item))} /><button type="button" onClick={() => setContacts(contacts.filter((_, index) => index !== i))}>{t('remove')}</button></section>)}<button type="button" disabled={contacts.length >= 50} onClick={() => setContacts([...contacts, {}])}>{t('addContact')}</button><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}

type ReferenceKind = 'uoms' | 'currencies' | 'taxes';
export function References({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const [tab, setTab] = useState<ReferenceKind>('uoms');
  const [editing, setEditing] = useState<RecordData | null>(null);
  const data = useQuery({ queryKey: ['/master', tab], queryFn: () => api(`/master/${tab}`) });
  const rows = tab === 'uoms' ? data.data?.uoms : data.data;
  const writable = permissions.includes('master.write');
  return <><PageHead title={t('data')} subtitle="MASTER"><Reload onClick={() => { void data.refetch(); }} />{writable && <Create onClick={() => setEditing({})} />}</PageHead><div className="tabs">{(['uoms', 'currencies', 'taxes'] as const).map(key => <button className={key === tab ? 'selected' : ''} key={key} onClick={() => { setTab(key); setEditing(null); }}>{t(key === 'uoms' ? 'units' : key)}</button>)}</div><ErrorNotice error={data.error} /><section className="panel"><Table rows={rows || []} columns={tab === 'uoms' ? ['code', 'name', 'category_id', 'factor', 'decimals', 'active'] : tab === 'taxes' ? ['code', 'name', 'rate', 'scope', 'active'] : ['code', 'name', 'decimals', 'active']} onOpen={writable ? setEditing : undefined} /></section>{editing && <ReferenceEditor kind={tab} row={editing} categories={data.data?.categories || []} onClose={() => setEditing(null)} />}</>;
}
function ReferenceEditor({ kind, row, categories, onClose }: { kind: ReferenceKind; row: RecordData; categories: RecordData[]; onClose: () => void }) {
  const { t } = useLocale();
  const client = useQueryClient();
  const existing = kind === 'currencies' ? !!row.code : !!row.id;
  const [value, setValue] = useState<RecordData>({ code: row.code || '', zh: row.name?.zh || '', en: row.name?.en || '', th: row.name?.th || '', active: row.active ?? true, category_id: row.category_id || '', factor: row.factor ?? '1', decimals: row.decimals ?? (kind === 'currencies' ? 2 : 3), rate: row.rate ?? '0', scope: row.scope || 'both' });
  const submission = useRef({ content: '', key: '' });
  const specs: FieldSpec[] = [
    ...(!existing || kind === 'uoms' ? [{ key: 'code', required: true, maxLength: kind === 'currencies' ? 3 : 20 }] : []),
    { key: 'zh', label: '中文', required: true }, { key: 'en', label: 'English', required: true }, { key: 'th', label: 'ไทย', required: true },
    ...(kind === 'uoms' ? [{ key: 'category_id', type: 'select' as const, required: true, integer: true, options: categories.map(category => ({ value: category.id, label: category.code })) }, { key: 'factor', type: 'decimal' as const, required: true }] : []),
    ...(kind !== 'taxes' && !(kind === 'currencies' && existing) ? [{ key: 'decimals', type: 'number' as const, required: true, min: 0, max: kind === 'uoms' ? 6 : 4 }] : []),
    ...(kind === 'taxes' ? [...(!existing ? [{ key: 'rate', type: 'decimal' as const, required: true }] : []), { key: 'scope', type: 'select' as const, required: true, options: ['sale', 'purchase', 'both'].map(scope => ({ value: scope, label: t(scope) })) }] : []),
    { key: 'active', type: 'checkbox' },
  ];
  const job = useMutation({ mutationFn: () => {
    const body: RecordData = { name: { zh: value.zh, en: value.en, th: value.th }, active: value.active };
    if (kind === 'uoms') Object.assign(body, { code: value.code, category_id: value.category_id, factor: value.factor, decimals: value.decimals });
    if (kind === 'currencies') body.decimals = row.decimals ?? value.decimals;
    if (kind === 'taxes') Object.assign(body, { code: value.code, rate: row.rate ?? value.rate, scope: value.scope });
    if (existing && kind !== 'currencies') body.version = row.version;
    const method = existing || kind === 'currencies' ? 'PUT' : 'POST';
    const path = `/master/${kind}` + (kind === 'currencies' ? `/${encodeURIComponent(value.code.toUpperCase())}` : existing ? `/${row.id}` : '');
    const content = JSON.stringify({ path, method, body });
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api(path, { method, body, key: submission.current.key });
  }, onSuccess: async () => { await client.invalidateQueries(); onClose(); } });
  return <Drawer title={t(existing ? 'edit' : 'create')} onClose={onClose}><form onSubmit={event => { event.preventDefault(); job.mutate(); }}>{kind === 'currencies' && existing && <p>{row.code} · {t('decimals')}: {row.decimals}</p>}{kind === 'taxes' && existing && <p>{row.code} · {t('rate')}: {row.rate}%</p>}<Fields specs={specs} value={value} onChange={setValue} /><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{t('save')}</button></div></form></Drawer>;
}
