import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useLocation } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import type { PageData, RecordData } from './types';
import { Create, Drawer, ErrorNotice, PageHead, Pagination, RecordForm, Reload, Table, type FieldSpec } from './ui';

export function Contracts({ permissions }: { permissions: string[] }) {
  const { t, label } = useLocale();
  const location = useLocation();
  const id = /^\/contracts\/(\d+)\/?$/.exec(location.pathname)?.[1];
  const [offset, setOffset] = useState(0);
  const [kind, setKind] = useState('sales');
  const [selected, setSelected] = useState<RecordData | null>(null);
  const [editing, setEditing] = useState<RecordData | null>(null);
  const [action, setAction] = useState('');
  const data = useQuery({ queryKey: ['/trade/contracts', kind, offset], queryFn: () => api<PageData>(`/trade/contracts?kind=${kind}&limit=50&offset=${offset}`) });
  const detail = useQuery({ queryKey: ['/trade/contracts', id], queryFn: () => api<RecordData>(`/trade/contracts/${id}`), enabled: !!id });
  const doc = selected || detail.data;
  const partners = useQuery({ queryKey: ['/master/partners', editing?.kind], queryFn: () => api<PageData>(`/master/partners?role=${editing?.kind === 'purchase' ? 'supplier' : 'customer'}&limit=500`), enabled: !!editing });
  const currencies = useQuery({ queryKey: ['/master/currencies'], queryFn: () => api<RecordData[]>('/master/currencies'), enabled: !!editing });
  const write = permissions.includes('trade.write');
  const visibleTerms = permissions.includes(kind === 'purchase' ? 'field.quote' : 'field.sales_price');
  const specs: FieldSpec[] = [
    { key: 'partner_id', label: t('partner_name'), type: 'select', integer: true, required: true, options: partners.data?.items.map(p => ({ value: p.id, label: p.name })) },
    { key: 'title', required: true, maxLength: 200 },
    { key: 'currency_code', type: 'select', required: true, options: currencies.data?.filter(c => c.active).map(c => ({ value: c.code, label: `${c.code} · ${label(c.name)}` })) },
    { key: 'payment_terms_days', type: 'number', default: 30, required: true, min: 0, max: 365 },
    { key: 'start_date', type: 'date', nullable: true }, { key: 'end_date', type: 'date', nullable: true },
    { key: 'terms', type: 'textarea', maxLength: 10000, nullable: true },
  ];
  return <><PageHead title={t('contracts')} subtitle="TRADE"><Reload onClick={() => { void data.refetch(); }} />{write && visibleTerms && <Create onClick={() => setEditing({ kind })} />}</PageHead><div className="tabs">{['sales', 'purchase'].map(v => <button key={v} className={kind === v ? 'selected' : ''} onClick={() => { setKind(v); setOffset(0); }}>{t(v)}</button>)}</div><ErrorNotice error={data.error || detail.error} /><section className="panel"><Table rows={data.data?.items || []} columns={['number', 'title', 'partner_name', 'status', 'currency_code', 'start_date', 'end_date']} onOpen={setSelected} /><Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} /></section>
    {doc && !editing && !action && <Drawer title={doc.number} onClose={() => setSelected(null)}><Table rows={[doc]} columns={['kind', 'title', 'partner_name', 'status', 'currency_code', 'payment_terms_days', 'version']} /><p className="contract-terms">{doc.terms || '—'}</p><div className="actions">{write && ['draft', 'rejected'].includes(doc.status) && <><button onClick={() => setAction('submit')}>{t('submit')}</button>{permissions.includes(doc.kind === 'purchase' ? 'field.quote' : 'field.sales_price') && <button onClick={() => setEditing(doc)}>{t('edit')}</button>}</>}{write && doc.status !== 'cancelled' && <button onClick={() => setAction('cancel')}>{t('cancel')}</button>}</div></Drawer>}
    {editing && <><ErrorNotice error={partners.error || currencies.error} /><RecordForm key={editing.id || 'new'} title={t(editing.id ? 'edit' : 'create')} specs={specs} initial={editing} path={editing.id ? `/trade/contracts/${editing.id}` : '/trade/contracts'} method={editing.id ? 'PUT' : 'POST'} extra={{ kind: editing.kind, ...(editing.id ? { version: editing.version } : {}) }} onSaved={row => setSelected(row)} onClose={() => setEditing(null)} /></>}
    {doc && action && <RecordForm title={t(action)} path={`/trade/contracts/${doc.id}/${action}`} extra={{ version: doc.version }} specs={action === 'cancel' ? [{ key: 'reason', type: 'textarea', required: true, maxLength: 1000 }] : []} onSaved={setSelected} onClose={() => setAction('')} />}
  </>;
}
