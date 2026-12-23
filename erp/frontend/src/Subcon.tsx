import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from './api';
import { useLocale } from './i18n';
import { Create, Drawer, ErrorNotice, Fields, PageHead, Pagination, Reload, Status, Table, type FieldSpec } from './ui';
import type { PageData, RecordData } from './types';

function useSubconWrite(onSaved: (row: RecordData) => void) {
  const client = useQueryClient();
  const submission = useRef({ content: '', key: '' });
  return useMutation({ mutationFn: ({ path, body }: { path: string; body: RecordData }) => {
    const content = JSON.stringify({ path, body });
    if (content !== submission.current.content) submission.current = { content, key: crypto.randomUUID() };
    return api<RecordData>(path, { method: 'POST', body, key: submission.current.key });
  }, onSuccess: async row => {
    client.setQueryData(['/subcon', 'task', String(row.id)], row);
    await Promise.all(['/subcon', '/purchase/orders', '/stock', '/quality', '/cost'].map(key => client.invalidateQueries({ queryKey: [key] })));
    onSaved(row);
  } });
}
const has = (permissions: string[], ...needed: string[]) => needed.every(p => permissions.includes(p));

export function Subcon({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const location = useLocation();
  if (!has(permissions, 'subcon.read')) return <div className="empty">{t('noAccess')}</div>;
  const match = /^\/subcon\/tasks\/([1-9][0-9]*)$/.exec(location.pathname);
  if (match) return <SubconDetail key={match[1]} ident={match[1]} permissions={permissions} />;
  if (location.pathname !== '/subcon') return <div className="empty">{t('noAccess')}</div>;
  return <SubconList permissions={permissions} />;
}
function SubconList({ permissions }: { permissions: string[] }) {
  const { t } = useLocale();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [q, setQ] = useState(''), [status, setStatus] = useState(''), [offset, setOffset] = useState(0);
  const path = `/subcon/tasks?q=${encodeURIComponent(q)}&status=${status}&offset=${offset}&limit=50`;
  const data = useQuery({ queryKey: ['/subcon', 'list', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  return <><PageHead title={t('subcon')} subtitle={t('subconIntro')}><Reload onClick={() => { void data.refetch(); }} />{has(permissions, 'subcon.write', 'purchase.read', 'field.quote', 'stock.read', 'stock.write') && <Create onClick={() => setEditing(true)} />}</PageHead>
    <p className="muted">{t('subconBoundary')}</p><div className="toolbar"><input aria-label={t('search')} placeholder={t('search')} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /><select aria-label={t('status')} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="">{t('all')}</option>{['draft', 'pending', 'released', 'partial', 'done', 'closed', 'cancelled', 'rejected'].map(s => <option key={s} value={s}>{t(s === 'released' ? 'subconReleased' : s)}</option>)}</select></div><ErrorNotice error={data.error} />
    {data.isPending ? <div className="empty">{t('loading')}</div> : <Table rows={(data.data?.items || []).map(row => ({ ...row, product_name: row.product.name, status: row.status === 'released' ? 'subconReleased' : row.status }))} columns={['number', 'partner_name', 'product_name', 'qty', 'completed_qty', 'due_date', 'reference', 'status']} onOpen={row => navigate(`/subcon/tasks/${row.id}`)} />}
    <Pagination total={data.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />{editing && <SubconEditor permissions={permissions} onClose={() => setEditing(false)} onSaved={row => navigate(`/subcon/tasks/${row.id}`)} />}</>;
}
function SubconEditor({ permissions, onClose, onSaved }: { permissions: string[]; onClose: () => void; onSaved: (row: RecordData) => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>({ purchase_order_id: '', purchase_order_line_id: '', product_id: '', qty: '', service_qty: '', location_id: '', due_date: new Date().toISOString().slice(0, 10), reference: '', note: '' });
  const [lines, setLines] = useState<RecordData[]>([{ product_id: '', qty: '', ownership: 'company' }]);
  const [q, setQ] = useState(''), [offset, setOffset] = useState(0);
  const [productQ, setProductQ] = useState(''), [productOffset, setProductOffset] = useState(0);
  const path = `/purchase/orders?q=${encodeURIComponent(q)}&limit=50&offset=${offset}`;
  const orders = useQuery({ queryKey: ['/purchase/orders', 'subcon', path], queryFn: ({ signal }) => api<PageData>(path, { signal }) });
  const purchase = useQuery({ queryKey: ['/purchase/orders', String(value.purchase_order_id)], queryFn: ({ signal }) => api<RecordData>(`/purchase/orders/${value.purchase_order_id}`, { signal }), enabled: !!value.purchase_order_id });
  const productsPath = `/master/products?q=${encodeURIComponent(productQ)}&limit=50&offset=${productOffset}`;
  const products = useQuery({ queryKey: ['/master/products', 'subcon', productsPath], queryFn: ({ signal }) => api<PageData>(productsPath, { signal }), enabled: has(permissions, 'master.read') });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }) });
  const productOptions = (products.data?.items || []).filter(row => row.kind !== 'service' && row.active !== false).map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` }));
  const productType = has(permissions, 'master.read') ? 'select' as const : 'number' as const;
  const job = useSubconWrite(onSaved);
  return <Drawer title={t('createSubcon')} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    job.mutate({ path: '/subcon/tasks', body: { ...value, partner_id: purchase.data!.partner_id, materials: lines } });
  }}><p className="muted">{t('subconFrozenHint')}</p><Fields specs={[{ key: 'search', label: t('subconSearchPurchase') }]} value={{ search: q }} onChange={v => { setQ(v.search); setOffset(0); }} /><Pagination total={orders.data?.total || 0} offset={offset} limit={50} setOffset={setOffset} />
    <Fields specs={[{ key: 'purchase_order_id', type: 'select', integer: true, required: true, options: (orders.data?.items || []).filter(row => ['confirmed', 'partial'].includes(row.status)).map(row => ({ value: row.id, label: `${row.number} · ${label(row.partner_name)}` })) }]} value={value} onChange={v => setValue({ ...v, purchase_order_line_id: '' })} />
    <Fields specs={[{ key: 'purchase_order_line_id', label: t('subconServiceLine'), type: 'select', integer: true, required: true, options: (purchase.data?.lines || []).filter((row: RecordData) => row.product_kind === 'service').map((row: RecordData) => ({ value: row.id, label: `${row.product_code} · ${label(row.product_name)} · ${t('open_qty')}: ${row.open_qty}` })) }]} value={value} onChange={setValue} />
    {has(permissions, 'master.read') && <><Fields specs={[{ key: 'search', label: t('findProduct') }]} value={{ search: productQ }} onChange={v => { setProductQ(v.search); setProductOffset(0); }} /><Pagination total={products.data?.total || 0} offset={productOffset} limit={50} setOffset={setProductOffset} /></>}
    <Fields specs={[{ key: 'product_id', label: t('outputProduct'), type: productType, integer: true, required: true, min: 1, options: productOptions }, { key: 'qty', type: 'decimal', required: true }, { key: 'service_qty', type: 'decimal', required: true },
      { key: 'location_id', type: 'select', integer: true, required: true, options: (locations.data?.items || []).filter(row => row.active && row.usable && row.kind === 'internal').map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) }, { key: 'due_date', type: 'date', required: true }, { key: 'reference', maxLength: 200, required: true }, { key: 'note', type: 'textarea', maxLength: 2000 }]} value={value} onChange={setValue} />
    <h3>{t('subconMaterials')}</h3>{lines.map((line, i) => <div className="line-editor" key={i}><Fields specs={[{ key: 'product_id', label: t('subconMaterialProduct'), type: productType, integer: true, min: 1, required: true, options: productOptions }, { key: 'qty', label: t('subconMaterialQty'), type: 'decimal', required: true }, { key: 'ownership', type: 'select', required: true, options: ['company', 'supplier'].map(v => ({ value: v, label: t(v === 'company' ? 'companyOwned' : 'supplierOwned') })) }]} value={line} onChange={v => setLines(lines.map((row, index) => index === i ? v : row))} /><button type="button" disabled={lines.length === 1} onClick={() => setLines(lines.filter((_, index) => index !== i))}>{t('remove')}</button></div>)}<button type="button" disabled={lines.length >= 200} onClick={() => setLines([...lines, { product_id: '', qty: '', ownership: 'company' }])}>{t('addLine')}</button>
    <ErrorNotice error={orders.error || purchase.error || products.error || locations.error || job.error} /><div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending || !purchase.data || purchase.isFetching || !!purchase.error}>{t(job.isPending ? 'loading' : 'save')}</button></div></form></Drawer>;
}
type Action = 'submit' | 'send' | 'return-material' | 'loss' | 'receive' | 'close' | 'cancel';
const actionLabels: Record<Action, string> = { submit: 'submit', send: 'subconSend', 'return-material': 'subconReturn', loss: 'subconLoss', receive: 'subconReceive', close: 'subconClose', cancel: 'subconCancel' };
function SubconDetail({ ident, permissions }: { ident: string; permissions: string[] }) {
  const { t, label } = useLocale();
  const [action, setAction] = useState<Action | null>(null);
  const [moveOffset, setMoveOffset] = useState(0), [receiptOffset, setReceiptOffset] = useState(0);
  const data = useQuery({ queryKey: ['/subcon', 'task', ident], queryFn: ({ signal }) => api<RecordData>(`/subcon/tasks/${ident}`, { signal }) });
  const doc = data.data;
  if (!doc) return <><ErrorNotice error={data.error} />{data.isPending && <div className="empty">{t('loading')}</div>}</>;
  const open = ['released', 'partial'].includes(doc.status), done = doc.status === 'done';
  const execute = has(permissions, 'subcon.execute', 'stock.write');
  const actions: Action[] = [
    ...(has(permissions, 'subcon.write', 'purchase.read', 'field.quote') && ['draft', 'rejected'].includes(doc.status) ? ['submit' as const] : []),
    ...(execute && open && doc.materials.some((row: RecordData) => row.ownership === 'company') ? ['send' as const] : []),
    ...(execute && (open || done) && doc.movements.some((row: RecordData) => row.kind === 'send') ? ['return-material' as const] : []),
    ...(execute && has(permissions, 'subcon.approve') && (open || done) ? ['loss' as const] : []),
    ...(execute && has(permissions, 'purchase.receive', 'field.quote') && open ? ['receive' as const] : []),
    ...(has(permissions, 'subcon.execute') && (open || done) ? ['close' as const] : []),
    ...(has(permissions, 'subcon.write') && ['draft', 'pending', 'rejected'].includes(doc.status) ? ['cancel' as const] : []),
  ];
  return <><PageHead title={doc.number} subtitle={`${doc.product.code} · ${label(doc.product.name)} · ${label(doc.partner_name)}`}><Link className="button" to="/subcon">{t('subcon')}</Link><Reload onClick={() => { void data.refetch(); }} />{actions.map(choice => <button key={choice} onClick={() => setAction(choice)}>{t(actionLabels[choice])}</button>)}</PageHead><ErrorNotice error={data.error} /><Status value={doc.status === 'released' ? 'subconReleased' : doc.status} /><p className="muted">{t('subconBoundary')}</p>
    <section className="panel"><h2>{t('subconBasis')}</h2><Table rows={[doc]} columns={['reference', 'qty', 'completed_qty', 'service_qty', 'due_date', 'location_id', 'custody_location_id', 'purchase_order_id', 'purchase_order_line_id', 'version']} />{doc.note && <p>{doc.note}</p>}{doc.reason && <p>{doc.reason}</p>}<Link to={`/purchase/${doc.purchase_order_id}`}>{doc.fee_basis.number}</Link><Table rows={[doc.fee_basis]} columns={['currency_code', ...(has(permissions, 'field.quote') ? ['unit_price', 'tax_rate', 'exchange_rate'] : [])]} /></section>
    <section className="panel"><h2>{t('subconMaterials')}</h2><Table rows={doc.materials.map((row: RecordData) => ({ ...row, code: row.product.code, name: row.product.name, uom_code: row.product.uom_code, ownership: t(row.ownership === 'company' ? 'companyOwned' : 'supplierOwned'), subconConsumedQty: row.consumed_qty }))} columns={['code', 'name', 'uom_code', 'ownership', 'qty', 'sent_qty', 'returned_qty', 'subconConsumedQty', 'lost_qty', 'at_supplier_qty']} /></section>
    <section className="panel"><h2>{t('subconMovements')}</h2><Table rows={doc.movements.slice(moveOffset, moveOffset + 50).map((row: RecordData) => ({ ...row, kind: t(`subconKind_${row.kind}`) }))} columns={['id', 'material_id', 'kind', 'qty', 'send_id', 'receipt_number', 'lot_code', 'reason', 'stock_move_id', ...(has(permissions, 'field.cost') ? ['value'] : [])]} /><Pagination total={doc.movements.length} offset={moveOffset} limit={50} setOffset={setMoveOffset} /></section>
    <section className="panel"><h2>{t('subconReceipts')}</h2><Table rows={doc.receipts.slice(receiptOffset, receiptOffset + 50)} columns={['number', 'qty', 'service_qty', 'lot_code', 'stock_move_id', 'purchase_receipt_id', 'purchase_receipt_line_id', ...(has(permissions, 'field.cost') ? ['material_value', 'fee_value', 'stock_value'] : [])]} /><Pagination total={doc.receipts.length} offset={receiptOffset} limit={50} setOffset={setReceiptOffset} /></section>
    {action && <SubconAction doc={doc} action={action} permissions={permissions} onClose={() => setAction(null)} />}</>;
}
function SubconAction({ doc, action, permissions, onClose }: { doc: RecordData; action: Action; permissions: string[]; onClose: () => void }) {
  const { t, label } = useLocale();
  const [value, setValue] = useState<RecordData>({ qty: '', material_id: '', send_id: '', reason: '', lot_code: '', to_location_id: doc.location_id, purchase_version: '' });
  const [consumption, setConsumption] = useState<RecordData[]>(doc.materials.map((row: RecordData) => ({ material_id: row.id, qty: '', lot_code: '' })));
  const finish = action === 'receive';
  const readPurchase = has(permissions, 'purchase.read');
  const purchase = useQuery({ queryKey: ['/purchase/orders', 'subcon-receive', String(doc.purchase_order_id)], queryFn: ({ signal }) => api<RecordData>(`/purchase/orders/${doc.purchase_order_id}`, { signal }), enabled: finish && readPurchase, staleTime: 0 });
  const locations = useQuery({ queryKey: ['/stock/locations'], queryFn: ({ signal }) => api<PageData>('/stock/locations', { signal }), enabled: finish && has(permissions, 'stock.read') });
  const specs: FieldSpec[] = [
    ...(['send', 'loss'].includes(action) ? [{ key: 'material_id', type: 'select' as const, integer: true, required: true, options: doc.materials.filter((row: RecordData) => action === 'loss' || row.ownership === 'company').map((row: RecordData) => ({ value: row.id, label: `${row.product.code} · ${label(row.product.name)}` })) }] : []),
    ...(action === 'return-material' ? [{ key: 'send_id', type: 'select' as const, integer: true, required: true, options: doc.movements.filter((row: RecordData) => row.kind === 'send').map((row: RecordData) => ({ value: row.id, label: `#${row.id} · ${row.qty} · ${row.lot_code || '—'}` })) }] : []),
    ...(finish ? [{ key: 'to_location_id', type: has(permissions, 'stock.read') ? 'select' as const : 'number' as const, integer: true, min: 1, required: true, options: (locations.data?.items || []).filter(row => row.active && (row.kind === 'quality' || row.kind === 'internal' && row.usable)).map(row => ({ value: row.id, label: `${row.code} · ${label(row.name)}` })) }, ...(!readPurchase ? [{ key: 'purchase_version', type: 'number' as const, min: 1, integer: true, required: true }] : [])] : []),
    ...(['send', 'loss', 'return-material', 'receive'].includes(action) ? [{ key: 'qty', type: 'decimal' as const, required: true }] : []),
    ...(['send', 'loss', 'receive'].includes(action) ? [{ key: 'lot_code', maxLength: 60 }] : []),
    ...(['loss', 'return-material', 'receive', 'close', 'cancel'].includes(action) ? [{ key: 'reason', type: 'textarea' as const, required: true, maxLength: 1000 }] : []),
  ];
  const job = useSubconWrite(onClose);
  const title = t(actionLabels[action]);
  return <Drawer title={title} onClose={onClose}><form onSubmit={e => {
    e.preventDefault();
    const body: RecordData = { version: doc.version };
    for (const spec of specs) body[spec.key] = spec.key === 'lot_code' ? value[spec.key] || null : value[spec.key];
    if (finish) { body.purchase_version = readPurchase ? purchase.data!.version : value.purchase_version; body.consumption = consumption.map(row => ({ ...row, lot_code: row.lot_code || null })); }
    job.mutate({ path: `/subcon/tasks/${doc.id}/${action}`, body });
  }}><p>{doc.number} · {t('version')} {doc.version}</p><p className="muted">{t(finish ? 'subconReceiveHint' : 'subconActionHint')}</p>{finish && readPurchase && <p>{t('purchase_version')}: {purchase.data?.version || '—'} <button type="button" onClick={() => { void purchase.refetch(); }}>{t('refresh')}</button></p>}<Fields specs={specs} value={value} onChange={setValue} />
    {finish && doc.materials.map((material: RecordData, i: number) => <div className="line-editor" key={material.id}><h3>{material.product.code} · {label(material.product.name)}</h3><Fields specs={[{ key: 'qty', label: `${t('subconConsumption')} · ${material.product.code}`, type: 'decimal', required: true }, { key: 'lot_code', label: `${t('lot_code')} · ${material.product.code}`, maxLength: 60 }]} value={consumption[i]} onChange={v => setConsumption(consumption.map((row, index) => index === i ? v : row))} /></div>)}
    <ErrorNotice error={purchase.error || locations.error || job.error} /><div className="drawer-actions"><button type="button" disabled={job.isPending} onClick={onClose}>{t('cancel')}</button><button className="primary" disabled={job.isPending || finish && readPurchase && (purchase.isFetching || !purchase.data || !!purchase.error)}>{job.isPending ? t('loading') : title}</button></div></form></Drawer>;
}
