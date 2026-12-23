import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { X, Plus, RefreshCw, Download, ChevronLeft, ChevronRight } from 'lucide-react';
import { ApiError, api, download } from './api';
import { useLocale } from './i18n';
import type { RecordData } from './types';

export function ErrorNotice({ error }: { error: unknown }) {
  const { t } = useLocale();
  if (!error) return null;
  return <div className="alert error" role="alert">{error instanceof ApiError && error.status === 409 ? <strong>{t('conflictNotice')}<br /></strong> : null}{(error as Error).message}</div>;
}
export function Status({ value }: { value: string }) {
  const { t } = useLocale();
  return <span className={`tag status-${value}`}>{t(value)}</span>;
}
export function Cell({ value }: { value: unknown }) {
  const { t, label } = useLocale();
  if (value === null || value === undefined) return <span className="muted">—</span>;
  if (typeof value === 'boolean') return <span className={`tag ${value ? 'status-confirmed' : ''}`}>{t(value ? 'active' : 'inactive')}</span>;
  if (typeof value === 'object') return <>{label(value as Record<string, string>)}</>;
  return <>{String(value)}</>;
}
export function Table({ rows, columns, onOpen }: { rows: RecordData[]; columns: string[]; onOpen?: (r: RecordData) => void }) {
  const { t } = useLocale();
  return <div className="table-wrap"><table><thead><tr>{columns.map(col => <th key={col}>{t(col)}</th>)}{onOpen && <th />}</tr></thead><tbody>{rows.map((row, i) => <tr key={row.id || `${row.product_id}-${row.location_id}-${i}`}>
    {columns.map(col => <td key={col}>{row.masked?.includes(col) ? <span className="muted" title={t('masked')}>—</span> : col === 'status' ? <Status value={row[col]} /> : <Cell value={row[col]} />}</td>)}
    {onOpen && <td><button className="link-button" onClick={() => onOpen(row)}>{t('open')}</button></td>}
  </tr>)}</tbody></table>{!rows.length && <div className="empty">{t('empty')}</div>}</div>;
}
export function PageHead({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return <div className="page-head"><div><div className="eyebrow">AIBABA / ERP</div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div><div className="actions">{children}</div></div>;
}
export function Pagination({ total, offset, limit, setOffset }: { total: number; offset: number; limit: number; setOffset: (n: number) => void }) {
  const { t } = useLocale();
  return <div className="table-footer"><span>{total ? offset + 1 : 0}–{Math.min(offset + limit, total)} / {total}</span><div className="actions"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - limit))} aria-label={t('previous')}><ChevronLeft size={16} /></button><button disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)} aria-label={t('next')}><ChevronRight size={16} /></button></div></div>;
}
export function Reload({ onClick }: { onClick: () => void }) { const { t } = useLocale(); return <button onClick={onClick}><RefreshCw size={14} />{t('refresh')}</button>; }
export function Create({ onClick }: { onClick: () => void }) { const { t } = useLocale(); return <button className="primary" onClick={onClick}><Plus size={15} />{t('create')}</button>; }
export function Export({ path, filename }: { path: string; filename: string }) {
  const { t } = useLocale();
  const job = useMutation({ mutationFn: () => download(path, filename) });
  return <><button disabled={job.isPending} onClick={() => job.mutate()}><Download size={14} />{t('export')}</button><ErrorNotice error={job.error} /></>;
}
export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { t } = useLocale();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const el = ref.current!; const previous = document.activeElement as HTMLElement; if (el.showModal) el.showModal(); return () => { el.close?.(); previous?.focus(); }; }, []);
  return <dialog ref={ref} className="drawer" open={typeof HTMLDialogElement.prototype.showModal === 'undefined' || undefined} onCancel={e => { e.preventDefault(); onClose(); }}><div className="drawer-heading"><h2>{title}</h2><button aria-label={t('close')} onClick={onClose}><X size={18} /></button></div>{children}</dialog>;
}
export type FieldSpec = { key: string; type?: 'text' | 'textarea' | 'number' | 'decimal' | 'date' | 'password' | 'checkbox' | 'select' | 'multi'; label?: string; required?: boolean; options?: { value: string | number; label: string }[]; default?: unknown; min?: number; max?: number; integer?: boolean; maxLength?: number; nullable?: boolean };
export function Fields({ specs, value, onChange }: { specs: FieldSpec[]; value: RecordData; onChange: (v: RecordData) => void }) {
  const { t } = useLocale();
  return <div className="form-grid">{specs.map(s => <label className={`field ${s.type === 'textarea' ? 'wide' : ''} ${s.type === 'checkbox' ? 'check-field' : ''}`} key={s.key}><span>{s.label || t(s.key)}</span>{s.type === 'select' || s.type === 'multi'
    ? <select required={s.required} multiple={s.type === 'multi'} value={value[s.key] ?? (s.type === 'multi' ? [] : '')} onChange={e => onChange({ ...value, [s.key]: s.type === 'multi' ? Array.from(e.target.selectedOptions, o => Number(o.value)) : s.integer && e.target.value ? Number(e.target.value) : e.target.value })}>{s.type !== 'multi' && <option value="">—</option>}{s.options?.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
    : s.type === 'textarea' ? <textarea required={s.required} maxLength={s.maxLength || 2000} value={value[s.key] ?? ''} onChange={e => onChange({ ...value, [s.key]: e.target.value })} />
    : s.type === 'checkbox' ? <input type="checkbox" checked={!!value[s.key]} onChange={e => onChange({ ...value, [s.key]: e.target.checked })} />
    : <input type={s.type === 'decimal' ? 'text' : s.type || 'text'} inputMode={s.type === 'decimal' ? 'decimal' : undefined} pattern={s.type === 'decimal' ? '-?[0-9]+(\\.[0-9]+)?' : undefined} required={s.required} min={s.min} max={s.max} maxLength={s.maxLength} autoComplete={s.type === 'password' ? 'new-password' : undefined} value={value[s.key] ?? ''} onChange={e => onChange({ ...value, [s.key]: s.type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value })} />}</label>)}</div>;
}
export function RecordForm({ title, specs, initial = {}, path, method = 'POST', extra = {}, onClose, onSaved }: { title: string; specs: FieldSpec[]; initial?: RecordData; path: string; method?: string; extra?: RecordData; onClose: () => void; onSaved?: (row: RecordData) => void }) {
  const { t } = useLocale();
  const [value, setValue] = useState<RecordData>(() => Object.fromEntries(specs.map(s => [s.key, initial[s.key] ?? s.default ?? (s.type === 'checkbox' ? false : s.type === 'multi' ? [] : '')])));
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  const job = useMutation({ mutationFn: () => {
    const body: RecordData = { ...extra };
    for (const s of specs) {
      if (value[s.key] !== '' && value[s.key] !== undefined) body[s.key] = value[s.key];
      else if (s.nullable) body[s.key] = null;
    }
    const content = JSON.stringify({ path, method, body });
    if (submission.current.content !== content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method, body, key: submission.current.key });
  }, onSuccess: row => { void client.invalidateQueries(); onSaved?.(row); onClose(); } });
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => { e.preventDefault(); job.mutate(); }}><Fields specs={specs} value={value} onChange={setValue} /><ErrorNotice error={job.error} /><div className="drawer-actions"><button type="button" onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending}>{job.isPending ? t('loading') : t('save')}</button></div></form></Drawer>;
}
