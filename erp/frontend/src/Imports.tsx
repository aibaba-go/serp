import { useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from './api';
import { useLocale } from './i18n';
import { ErrorNotice, PageHead, Pagination, Table } from './ui';
import type { RecordData } from './types';

type Batch = { kind: 'products' | 'partners'; csv: string };
type Preview = { rows: { line: number; values: RecordData; errors: string[] }[]; total: number; invalid: number };
export function Imports({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const client = useQueryClient();
  const [kind, setKind] = useState<Batch['kind']>('products');
  const [csv, setCsv] = useState('');
  const [offset, setOffset] = useState(0);
  const [fileError, setFileError] = useState<unknown>();
  const submission = useRef({ content: '', key: '' });
  const revision = useRef(0);
  const preview = useMutation({ mutationFn: (batch: Batch) => api<Preview>(`/master/import/${batch.kind}/preview`, { method: 'POST', body: { csv: batch.csv } }) });
  const commit = useMutation({ mutationFn: (batch: Batch) => {
    const content = JSON.stringify(batch);
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api<{ imported: number }>(`/master/import/${batch.kind}/commit`, { method: 'POST', body: { csv: batch.csv }, key: submission.current.key });
  }, onSuccess: async () => { await client.invalidateQueries(); } });
  const current = preview.variables?.kind === kind && preview.variables?.csv === csv ? preview.data : undefined;
  const imported = commit.variables?.kind === kind && commit.variables?.csv === csv ? commit.data : undefined;
  function change(text: string) { revision.current += 1; setCsv(text); setOffset(0); setFileError(undefined); preview.reset(); commit.reset(); }
  async function load(file?: File) {
    if (!file) return;
    change('');
    const started = revision.current;
    try {
      if (file.size > 5_000_000) throw new Error(t('csvTooLarge'));
      const text = await file.text();
      if (started === revision.current) change(text);
    } catch (error) { if (started === revision.current) setFileError(error); }
  }
  if (!permissions.includes('master.write')) return <div className="empty">{t('noAccess')}</div>;
  return <><PageHead title={t('imports')} subtitle="MASTER" /><div className="tabs">{(['products', 'partners'] as const).map(value => <button key={value} disabled={commit.isPending} className={kind === value ? 'selected' : ''} onClick={() => { setKind(value); change(''); }}>{t(value)}</button>)}</div><section className="panel"><p>{t('importHint')}</p><p className="muted"><code>{kind === 'products' ? 'code,name,kind,uom,procurement,tracking,min_qty,max_qty,lead_time_days,standard_cost,sales_price' : 'code,name,is_customer,is_supplier,currency,payment_terms_days,tax_id,phone,email,address'}</code></p><label className="field"><span>{t('chooseCsv')}</span><input type="file" accept=".csv,text/csv" disabled={commit.isPending} onChange={e => { void load(e.target.files?.[0]); }} /></label><label className="field"><span>{t('csvContent')}</span><textarea rows={12} maxLength={5_000_000} disabled={commit.isPending} value={csv} onChange={e => change(e.target.value)} /></label><div className="actions"><button disabled={!csv.trim() || preview.isPending || commit.isPending} onClick={() => preview.mutate({ kind, csv })}>{t('previewImport')}</button><button className="primary" disabled={!current || current.invalid !== 0 || current.total === 0 || preview.isPending || commit.isPending || !!imported} onClick={() => commit.mutate({ kind, csv })}>{t('commitImport')}</button></div><ErrorNotice error={fileError || preview.error || commit.error} />{(current || imported) && <p role="status">{imported ? `${t('imported')}: ${imported.imported}` : `${t('total')}: ${current!.total} · ${t('invalidRows')}: ${current!.invalid}`}</p>}</section>{current && <section className="panel"><Table rows={current.rows.slice(offset, offset + 50).map(row => ({ line: row.line, code: row.values.code, name: row.values.name, errors: row.errors.join('; ') }))} columns={['line', 'code', 'name', 'errors']} /><Pagination total={current.total} offset={offset} limit={50} setOffset={setOffset} /></section>}</>;
}
