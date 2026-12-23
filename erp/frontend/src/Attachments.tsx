import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, download } from './api';
import { useLocale } from './i18n';
import { ErrorNotice } from './ui';
import type { RecordData } from './types';

export function Attachments({ ownerType, ownerId, write }: { ownerType: string; ownerId: number; write: boolean }) {
  const { t } = useLocale();
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const key = ['/core/attachments', ownerType, ownerId];
  const data = useQuery({ queryKey: key, queryFn: () => api<{ items: RecordData[]; can_download: boolean }>(`/core/attachments?owner_type=${encodeURIComponent(ownerType)}&owner_id=${ownerId}`) });
  const upload = useMutation({ mutationFn: () => {
    const body = new FormData();
    body.set('owner_type', ownerType); body.set('owner_id', String(ownerId)); body.set('file', file!);
    return api('/core/attachments', { method: 'POST', body });
  }, onSuccess: () => { setFile(null); if (input.current) input.current.value = ''; void client.invalidateQueries({ queryKey: key }); } });
  const fetchFile = useMutation({ mutationFn: (row: RecordData) => download(`/core/attachments/${row.id}/download`, row.filename) });
  const remove = useMutation({ mutationFn: (id: number) => api(`/core/attachments/${id}`, { method: 'DELETE' }), onSuccess: () => { void client.invalidateQueries({ queryKey: key }); } });
  return <section className="panel"><h2>{t('evidence')}</h2><ErrorNotice error={data.error || upload.error || fetchFile.error || remove.error} /><div className="approval-row">{data.data?.items.map(row => <div className="actions" key={row.id}><span>{row.filename}</span><small>{row.size} B</small>{data.data?.can_download && <button disabled={fetchFile.isPending} onClick={() => fetchFile.mutate(row)}>{t('download')}</button>}{write && <button disabled={remove.isPending} onClick={() => { if (window.confirm(t('removeEvidence'))) remove.mutate(row.id); }}>{t('remove')}</button>}</div>)}{data.isPending ? <p>{t('loading')}</p> : !data.data?.items.length && <p className="muted">{t('empty')}</p>}</div>{write && <form className="toolbar" onSubmit={e => { e.preventDefault(); if (file) upload.mutate(); }}><label className="field"><span>{t('upload')}</span><input ref={input} type="file" onChange={e => setFile(e.target.files?.[0] || null)} /></label><button disabled={!file || upload.isPending}>{t('upload')}</button></form>}</section>;
}
