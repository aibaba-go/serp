import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { api } from './api';
import { useLocale } from './i18n';
import { ErrorNotice, Export, PageHead, Pagination, Reload, Status, Table } from './ui';
import type { PageData, RecordData } from './types';

type Filters = {
  q: string;
  status: string;
  bom_id: string;
  revision_id: string;
  other_id: string;
  location_id: string;
  start_date: string;
  end_date: string;
  qty: string;
  batches: string;
};

type Offsets = { offset: number; production_offset: number; activity_offset: number; risk_offset: number };

const emptyOffsets: Offsets = { offset: 0, production_offset: 0, activity_offset: 0, risk_offset: 0 };

function readFilters(search: string): Filters {
  const sp = new URLSearchParams(search);
  return {
    q: sp.get('q') || '',
    status: sp.get('status') || '',
    bom_id: sp.get('bom_id') || '',
    revision_id: sp.get('revision_id') || '',
    other_id: sp.get('other_id') || '',
    location_id: sp.get('location_id') || '',
    start_date: sp.get('start_date') || '',
    end_date: sp.get('end_date') || '',
    qty: sp.get('qty') || '1',
    batches: sp.get('batches') || '1',
  };
}

function buildQuery(filters: Filters, offsets: Offsets) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) {
    if (v !== '' && v !== null && v !== undefined) sp.set(k, v);
  }
  for (const [k, v] of Object.entries(offsets)) {
    if (v > 0) sp.set(k, String(v));
  }
  return sp.toString();
}

function safeRoute(route: unknown): string | null {
  return typeof route === 'string' && route.startsWith('/') && !route.startsWith('//') ? route : null;
}

export function BomActivity({ permissions, themes, onTheme }: { permissions: string[]; themes: string[]; onTheme: (value: string) => void }) {
  const { t, label } = useLocale();
  const location = useLocation();
  const navigate = useNavigate();
  const [applied, setApplied] = useState<Filters>(() => readFilters(location.search));
  const [draft, setDraft] = useState<Filters>(() => readFilters(location.search));
  const [offsets, setOffsets] = useState<Offsets>(emptyOffsets);
  const [simTab, setSimTab] = useState<'materials' | 'structure'>('materials');

  useEffect(() => {
    const next = readFilters(location.search);
    setApplied(next);
    setDraft(next);
    setOffsets(emptyOffsets);
  }, [location.search]);

  const query = buildQuery(applied, offsets);
  const path = `/bom/activity${query ? `?${query}` : ''}`;
  const data = useQuery({
    queryKey: ['/bom/activity', path],
    queryFn: ({ signal }) => api<RecordData>(path, { signal }),
    refetchInterval: 60000,
    refetchIntervalInBackground: false,
  });

  const locations = useQuery({
    queryKey: ['/stock/locations', 'bom-activity'],
    queryFn: ({ signal }) => api<PageData>('/stock/locations?active=true&limit=100', { signal }),
    enabled: permissions.includes('stock.read'),
  });

  const usableLocations = (locations.data?.items || []).filter((loc: RecordData) => loc.kind === 'internal' && loc.usable && loc.active);
  const doc = data.data;
  const showCosts = permissions.includes('field.cost') && doc?.simulation?.completeness !== 'restricted';
  const sameBomRevisions = doc?.selected
    ? (doc.revisions?.items || []).filter((row: RecordData) => row.bom_id === doc.selected.bom_id && row.id !== doc.selected.id)
    : [];

  function syncUrl(next: Filters) {
    const sp = new URLSearchParams();
    sp.set('theme', 'bom');
    for (const [k, v] of Object.entries(next)) {
      if (v && !(k === 'qty' && v === '1') && !(k === 'batches' && v === '1')) sp.set(k, v);
    }
    navigate(`/analytics?${sp.toString()}`, { replace: true });
  }

  function applyNext(next: Filters) {
    setDraft(next);
    setApplied(next);
    setOffsets(emptyOffsets);
    syncUrl(next);
  }

  const mrpStateKey = doc?.mrp?.state ? `bomMrp_${doc.mrp.state}` : 'bomMrp_not_calculated';
  const materialColumns = ['code', 'name', 'qty', 'uom_code', ...(showCosts ? ['unit_cost', 'cost'] : []), ...(doc?.simulation?.inventory_state === 'available' ? ['available', 'reference_gap'] : [])];
  const structureColumns = ['depth', 'code', 'name', 'qty', 'uom_code', ...(showCosts ? ['unit_cost', 'cost'] : []), 'child_revision_id'];
  const summary = doc?.summary;

  return <>
    <PageHead title={t('bomActivity')} subtitle={t('bomActivityIntro')}>
      <Link className="button" to="/bom">{t('bom')}</Link>
      <Reload onClick={() => { void data.refetch(); }} />
      {permissions.includes('data.export') && <Export path={`/bom/activity/export${query ? `?${query}` : ''}`} filename="bom-activity.csv" />}
    </PageHead>

    <div className="panel bom-activity-bar">
      <div className="toolbar">
        <div className="actions">
          <select aria-label={t('analytics')} value="bom" onChange={e => onTheme(e.target.value)}>
            <option value="">{t('all')}</option>
            {[...new Set(['bom', ...themes])].map(key => <option key={key} value={key}>{t(key)}</option>)}
          </select>
          {doc?.scope && <span className="tag">{t('scope')}: {t(doc.scope)}</span>}
          {doc?.period && <span className="muted">{t('bomPeriod')}: {doc.period.start_date} – {doc.period.end_date} ({doc.period.timezone})</span>}
        </div>
        <span className="muted">{t('cutoff')}: {doc?.cutoff || '—'}</span>
      </div>

      <form className="bom-filter-form" onSubmit={e => {
        e.preventDefault();
        const cleaned: Filters = { ...draft, other_id: draft.revision_id !== applied.revision_id || draft.bom_id !== applied.bom_id ? '' : draft.other_id };
        applyNext(cleaned);
      }}>
        <label className="field"><span>{t('searchBom')}</span><input value={draft.q} onChange={e => setDraft({ ...draft, q: e.target.value })} placeholder="BOM-..." /></label>
        <label className="field"><span>{t('status')}</span>
          <select value={draft.status} onChange={e => setDraft({ ...draft, status: e.target.value })}>
            <option value="">{t('all')}</option>
            {['published', 'pending', 'draft', 'inactive', 'rejected'].map(s => <option key={s} value={s}>{t(s)}</option>)}
          </select>
        </label>
        <label className="field"><span>{t('start_date')}</span><input type="date" value={draft.start_date} onChange={e => setDraft({ ...draft, start_date: e.target.value })} /></label>
        <label className="field"><span>{t('end_date')}</span><input type="date" value={draft.end_date} onChange={e => setDraft({ ...draft, end_date: e.target.value })} /></label>
        <label className="field"><span>{t('bomOutputQty')}</span><input type="text" inputMode="decimal" pattern="[0-9]+(\.[0-9]+)?" required value={draft.qty} onChange={e => setDraft({ ...draft, qty: e.target.value })} /></label>
        <label className="field"><span>{t('batches')}</span><input type="number" min={1} max={1000000} required value={draft.batches} onChange={e => setDraft({ ...draft, batches: e.target.value })} /></label>
        {permissions.includes('stock.read') && <label className="field"><span>{t('location_id')}</span>
          <select value={draft.location_id} onChange={e => setDraft({ ...draft, location_id: e.target.value })}>
            <option value="">—</option>
            {usableLocations.map((loc: RecordData) => <option key={loc.id} value={loc.id}>{loc.code} · {label(loc.name)}</option>)}
          </select>
        </label>}
        <div className="bom-filter-actions">
          <button className="primary" type="submit" disabled={data.isFetching}>{t('applyFilters')}</button>
          <button type="button" onClick={() => applyNext({ q: '', status: '', bom_id: '', revision_id: '', other_id: '', location_id: '', start_date: '', end_date: '', qty: '1', batches: '1' })}>{t('resetFilters')}</button>
        </div>
      </form>
    </div>

    <ErrorNotice error={data.error || locations.error} />
    {data.isPending && !doc ? <div className="empty">{t('loading')}</div> : doc && <>
      <section className="bom-kpi-grid" aria-label={t('bomActivity')}>
        <article className="panel bom-kpi"><div className="eyebrow">{t('bomCurrentState')}</div><h2>{t('bomDistinctProducts')}</h2><div className="metric-value">{summary.products}</div><p className="muted">{t('bomRevisionsTotal')}: {summary.revisions}</p></article>
        <article className="panel bom-kpi"><div className="eyebrow">{t('bomCurrentState')}</div><h2>{t('published')}</h2><div className="metric-value">{summary.published}</div><p className="muted">{t('pending')}: {summary.pending ?? 0} · {t('draft')}: {summary.draft ?? 0} · {t('inactive')}: {summary.inactive ?? 0}</p></article>
        <article className="panel bom-kpi"><div className="eyebrow">{t('bomPeriodActivity')}</div><h2>{t('bomPublishedInPeriod')}</h2><div className="metric-value">{summary.published_in_period}</div><p className="muted">{doc.period.start_date} – {doc.period.end_date}</p></article>
        <article className="panel bom-kpi"><div className="eyebrow">MFG</div><h2>{t('bomOpenOrders')}</h2><div className="metric-value">{doc.production.state === 'available' ? doc.production.open_count : '—'}</div><p className="muted">{doc.production.state === 'available' ? t('bomOrdersLockedHint') : t('unknown')}</p></article>
        <article className="panel bom-kpi"><div className="eyebrow">PLAN · MRP</div><h2>{t('bomMrpRiskMaterials')}</h2><div className="metric-value">{doc.mrp.state === 'current' ? doc.mrp.risk_materials : '—'}</div><p className="muted">{doc.mrp.run_id ? `${t('runNumber')} #${doc.mrp.run_id}` : t('unknown')}</p></article>
      </section>

      <div className="bom-dashboard-grid">
        <section className="panel">
          <div className="toolbar"><h2>{t('bomRevisionScope')}</h2><span className="muted">{doc.revisions.total}</span></div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('code')}</th><th>{t('product_name')}</th><th>{t('revision')}</th><th>{t('status')}</th><th /></tr></thead>
              <tbody>
                {(doc.revisions.items || []).map((row: RecordData) => (
                  <tr key={row.id} className={doc.selected?.id === row.id ? 'selected-row' : undefined}>
                    <td>{row.code}</td>
                    <td>{label(row.product_name)}</td>
                    <td>R{row.revision}</td>
                    <td><Status value={row.status} /></td>
                    <td className="actions">
                      <button type="button" className="link-button" onClick={() => applyNext({ ...applied, bom_id: String(row.bom_id), revision_id: String(row.id), other_id: '' })}>{t('bomInspect')}</button>
                      <Link className="link-button" to={`/bom/revisions/${row.id}`}>{t('open')}<ArrowRight size={13} /></Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!doc.revisions.items?.length && <div className="empty">{t('empty')}</div>}
          </div>
          <Pagination total={doc.revisions.total || 0} offset={offsets.offset} limit={50} setOffset={n => setOffsets({ ...offsets, offset: n })} />
        </section>

        <section className="panel">
          <div className="toolbar">
            <div>
              <h2>{t('bomSimulationPanel')}</h2>
              {doc.selected && <p className="muted">{doc.selected.code} · R{doc.selected.revision} · {label(doc.selected.product_name)}</p>}
            </div>
            {doc.selected && <div className="actions"><Status value={doc.selected.status} /><Link className="link-button" to={`/bom/revisions/${doc.selected.id}`}>{t('open')}<ArrowRight size={13} /></Link></div>}
          </div>
          {!doc.simulation ? <div className="empty">{t('bomSelectPublished')}</div> : <>
            <div className="bom-sim-meta">
              {showCosts && <section className="bom-estimate" aria-label={t('costEstimate')}>
                <h3>{t('costEstimate')}</h3>
                <strong>{doc.simulation.cost_total ?? t('unknown')} {doc.simulation.currency && <small>{doc.simulation.currency}</small>}</strong>
                <p>{t(doc.simulation.completeness === 'missing' ? 'costIncomplete' : 'complete')}</p>
                <small>{t('bomFrozenCostBasis')}</small>
              </section>}
              <div className="bom-basis-note">
                <Status value={doc.simulation.inventory_state === 'available' ? 'complete' : 'pending'} />
                <p>{t(`bomInv_${doc.simulation.inventory_state}`)}</p>
                <small className="muted">{t('bomInventoryHint')}</small>
              </div>
            </div>
            <div className="tabs bom-subtabs">
              <button type="button" className={simTab === 'materials' ? 'selected' : ''} onClick={() => setSimTab('materials')}>{t('rawExplosion')}</button>
              <button type="button" className={simTab === 'structure' ? 'selected' : ''} onClick={() => setSimTab('structure')}>{t('expandedStructure')}</button>
            </div>
            {simTab === 'materials'
              ? <Table rows={doc.simulation.materials || []} columns={materialColumns} />
              : <Table rows={doc.simulation.structure || []} columns={structureColumns} />}
          </>}
        </section>
      </div>

      {doc.selected && <section className="panel">
        <div className="toolbar">
          <h2>{t('compareRevision')}</h2>
          <label className="actions">
            <span className="muted">{t('compareRevision')}</span>
            <select aria-label={t('compareRevision')} value={applied.other_id} onChange={e => applyNext({ ...applied, other_id: e.target.value })}>
              <option value="">—</option>
              {sameBomRevisions.map((row: RecordData) => <option key={row.id} value={row.id}>R{row.revision} ({t(row.status)})</option>)}
            </select>
          </label>
        </div>
        {!doc.comparison ? <div className="empty">{t('bomCompareEmpty')}</div> : <>
          <div className="toolbar">
            <span>R{doc.comparison.from_revision} → R{doc.comparison.to_revision} · {t('headerChanged')}: {t(doc.comparison.header_changed ? 'yes' : 'no')}</span>
            {showCosts && doc.comparison.completeness !== 'restricted' && <span>{t('bomCostDelta')}: <strong>{doc.comparison.cost_delta ?? t('unknown')}</strong></span>}
          </div>
          <Table rows={(doc.comparison.lines || []).map((line: RecordData) => ({ ...line, before: line.before ? JSON.stringify(line.before) : '—', after: line.after ? JSON.stringify(line.after) : '—' }))} columns={['key', 'change', 'before', 'after']} />
        </>}
      </section>}

      <div className="bom-dashboard-grid">
        <section className="panel">
          <div className="toolbar">
            <div><h2>{t('bomMrpRiskPanel')}</h2>{doc.mrp.state === 'current' && <p className="muted">{t(mrpStateKey)}</p>}</div>
            <div className="actions">
              {doc.mrp.run_id && <span className="tag">{t('runNumber')} #{doc.mrp.run_id}</span>}
              {permissions.includes('plan.read') && <Link className="link-button" to="/plan">{t('plan')}<ArrowRight size={13} /></Link>}
            </div>
          </div>
          {doc.mrp.state !== 'current'
            ? <div className="empty">{t(mrpStateKey)}</div>
            : <>
                <p className="bom-panel-hint muted">{t('bomMrpSharedHint')}</p>
                <Table rows={doc.mrp.items || []} columns={['code', 'name', 'net_qty', 'excess_qty', 'uom_code', 'supply_kind', 'due_date', 'release_date', 'status']} />
                <Pagination total={doc.mrp.total || 0} offset={offsets.risk_offset} limit={50} setOffset={n => setOffsets({ ...offsets, risk_offset: n })} />
              </>}
        </section>

        <section className="panel">
          <div className="toolbar">
            <div><h2>{t('bomProductionPanel')}</h2>{doc.production.state === 'available' && <p className="muted">{t('bomOpenOrders')}: {doc.production.open_count}</p>}</div>
            {permissions.includes('mfg.read') && <Link className="link-button" to="/mfg">{t('mfg')}<ArrowRight size={13} /></Link>}
          </div>
          {doc.production.state !== 'available' ? <div className="empty">{t(`bomModule_${doc.production.state}`)}</div> : <>
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t('number')}</th><th>{t('revision')}</th><th>{t('qty')}</th><th>{t('completed_qty')}</th><th>{t('status')}</th></tr></thead>
                <tbody>
                  {(doc.production.items || []).map((row: RecordData) => (
                    <tr key={row.id}>
                      <td><Link to={`/mfg/orders/${row.id}`}>{row.number}</Link></td>
                      <td>{row.bom_access ? <Link to={`/bom/revisions/${row.bom_revision_id}`}>R{row.revision}</Link> : `R${row.revision}`}</td>
                      <td>{row.qty} {row.uom_code || ''}</td>
                      <td>{row.completed_qty}</td>
                      <td><Status value={row.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!doc.production.items?.length && <div className="empty">{t('empty')}</div>}
            </div>
            <Pagination total={doc.production.total || 0} offset={offsets.production_offset} limit={50} setOffset={n => setOffsets({ ...offsets, production_offset: n })} />
          </>}
        </section>
      </div>

      <section className="panel">
        <div className="toolbar"><h2>{t('bomActivityTimeline')}</h2><span className="muted">{doc.activities.total}</span></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t('at')}</th><th>{t('module')}</th><th>{t('action')}</th><th /></tr></thead>
            <tbody>
              {(doc.activities.items || []).map((row: RecordData) => {
                const target = safeRoute(row.route);
                return <tr key={row.id}>
                  <td>{row.at}</td>
                  <td>{row.module}</td>
                  <td>{t(`act_${row.action.replace('.', '_')}`)}</td>
                  <td>{target ? <Link className="link-button" to={target}>#{row.entity_id}<ArrowRight size={13} /></Link> : `#${row.entity_id}`}</td>
                </tr>;
              })}
            </tbody>
          </table>
          {!doc.activities.items?.length && <div className="empty">{t('empty')}</div>}
        </div>
        <Pagination total={doc.activities.total || 0} offset={offsets.activity_offset} limit={50} setOffset={n => setOffsets({ ...offsets, activity_offset: n })} />
      </section>
    </>}
  </>;
}
