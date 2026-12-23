import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Star, History } from 'lucide-react';
import type { Me, RecordData } from './types';
import { api } from './api';
import { BomActivity } from './BomActivity';
import { useLocale } from './i18n';
import { AppIcon } from './Shell';
import { ErrorNotice, Export, PageHead, Reload, Status } from './ui';

export function Home({ me }: { me: Me }) {
  const { t, label } = useLocale();
  const [search, setSearch] = useState('');
  const [group, setGroup] = useState('all');
  const [favorites, setFavorites] = useState<string[]>(() => JSON.parse(window.localStorage.getItem(`erp:favorites:${me.user.id}`) || '[]'));
  const overview = useQuery({ queryKey: ['/analytics/overview'], queryFn: () => api('/analytics/overview'), enabled: me.permissions.includes('analytics.read') });
  const approvals = useQuery({ queryKey: ['/core/approvals', 'todo'], queryFn: () => api('/core/approvals?box=todo') });
  const apps = me.apps.filter(a => (group === 'all' || (group === 'favorites' ? favorites.includes(a.id) : a.group === group)) && `${label(a.name)} ${label(a.description)} ${a.module}`.toLowerCase().includes(search.toLowerCase()));
  const groups = ['all', 'favorites', ...new Set(me.apps.map(a => a.group))];
  const metrics = (overview.data?.metrics || []).filter((m: RecordData) => ['stock.low_stock_products', 'trade.open_orders', 'purchase.open_orders'].includes(m.key));
  function toggle(id: string) { const next = favorites.includes(id) ? favorites.filter(v => v !== id) : [...favorites, id]; setFavorites(next); window.localStorage.setItem(`erp:favorites:${me.user.id}`, JSON.stringify(next)); }
  return <><section className="home-intro"><div className="hero-copy"><div className="eyebrow"><span />{me.user.name} · {t('welcome')}</div><h1>{t('hero1')}<br /><span>{t('hero2')}</span></h1><p>{t('heroNote')}</p><div className="hero-actions">{me.apps.some(a => a.id === 'analytics') && <Link className="button primary" to="/analytics">{t('analytics')}<ArrowRight size={16} /></Link>}<small>DATA · PEOPLE · POSSIBILITIES</small></div></div><div className="business-orbit" aria-hidden="true"><div className="orbit-track" /><div className="orbit-track second" /><div className="orbit-core"><small>AIBABA</small><strong>ERP</strong><span>CONNECTED CORE</span></div>{me.modules.filter(m => m.id !== 'CORE').slice(0, 4).map((m, i) => <div key={m.id} className={`orbit-node orbit-${i}`}><AppIcon name={me.apps.find(a => a.module === m.id)?.icon || 'database'} /><span>{m.id}<small>{label(m.name)}</small></span></div>)}</div></section>
    <ErrorNotice error={overview.error || approvals.error} /><section className="focus-rail"><Link to="/approvals"><strong>{approvals.data?.items.length ?? '—'}</strong><span>{t('todo')}<small>CORE · {t('scope')}</small></span><ArrowRight size={15} /></Link>{metrics.slice(0, 2).map((m: RecordData) => <Link to={m.drilldown} key={m.key}><strong>{m.value}</strong><span>{label(m.label)}<small>{m.module} · {t(m.completeness)}</small></span><ArrowRight size={15} /></Link>)}</section>
    <div className="recent"><History size={14} />{t('recent')} · {me.apps.slice(0, 3).map(a => <Link key={a.id} to={a.route}>{label(a.name)}</Link>)}</div>
    <div className="app-toolbar"><div><h2>{t('yourApps')} <span className="tag">{me.apps.length}</span></h2><p className="muted">{t('authorized')}</p></div><input aria-label={t('searchApps')} placeholder={t('searchApps')} value={search} onChange={e => setSearch(e.target.value)} /></div>
    <div className="category-bar">{groups.map(g => <button className={g === group ? 'selected' : ''} aria-pressed={g === group} key={g} onClick={() => setGroup(g)}>{t(g)}</button>)}</div>
    <section className="app-grid">{apps.map(a => <article className="app-tile" key={a.id}><Link to={a.route} className="app-open"><span className="app-icon"><AppIcon name={a.icon} /></span><strong>{label(a.name)}</strong><p>{label(a.description)}</p><span className="app-meta">{a.module}<ArrowRight size={12} /></span></Link><button className={`favorite ${favorites.includes(a.id) ? 'selected' : ''}`} aria-label={`${t('favorites')} ${label(a.name)}`} aria-pressed={favorites.includes(a.id)} onClick={() => toggle(a.id)}><Star size={15} /></button></article>)}</section>{!apps.length && <div className="empty">{t('empty')}</div>}
  </>;
}

export function Analytics({ permissions }: { permissions: string[] }) {
  const { t, label } = useLocale();
  const location = useLocation();
  const navigate = useNavigate();
  const [theme, setTheme] = useState(() => new URLSearchParams(location.search).get('theme') || '');
  useEffect(() => setTheme(new URLSearchParams(location.search).get('theme') || ''), [location.search]);
  const bomTopic = theme === 'bom' && permissions.includes('bom.read');
  const path = '/analytics/overview' + (theme ? `?theme=${encodeURIComponent(theme)}` : '');
  const data = useQuery({ queryKey: [path], queryFn: ({ signal }) => api(path, { signal }), enabled: !bomTopic });
  const themeList = useQuery({ queryKey: ['/analytics/themes'], queryFn: ({ signal }) => api<{ items: { id: string }[] }>('/analytics/themes', { signal }), enabled: !!theme });
  const themes = [...new Set<string>([...(themeList.data?.items || []).map(item => item.id), ...(data.data?.metrics || []).map((m: RecordData) => m.theme)])];
  function selectTheme(next: string) {
    setTheme(next);
    navigate(next ? `/analytics?theme=${encodeURIComponent(next)}` : '/analytics');
  }
  if (bomTopic) return <BomActivity permissions={permissions} themes={themes} onTheme={selectTheme} />;
  return <><PageHead title={t('analytics')} subtitle="ANALYTICS"><Reload onClick={() => { void data.refetch(); }} />{permissions.includes('data.export') && <Export path={'/analytics/export' + (theme ? `?theme=${encodeURIComponent(theme)}` : '')} filename="analytics.csv" />}</PageHead><ErrorNotice error={data.error} /><div className="toolbar"><select aria-label={t('analytics')} value={theme} onChange={e => selectTheme(e.target.value)}><option value="">{t('all')}</option>{themes.map(key => <option key={key} value={key}>{t(key)}</option>)}</select><span className="muted">{t('cutoff')}: {data.data?.cutoff || '—'}</span></div>
    {data.isPending ? <div className="empty">{t('loading')}</div> : <section className="metric-grid">{(data.data?.metrics || []).map((m: RecordData) => <article className="panel metric" key={m.key}><div className="eyebrow">{m.module} · {t(m.scope)}</div><h2>{label(m.label)}</h2><div className="metric-value">{String(m.value)} <small>{m.unit}</small></div><Status value={m.completeness} /><p className="metric-note">{label(m.note)}</p><dl><dt>{t('source')}</dt><dd>{typeof m.source === 'object' ? label(m.source) : m.source}</dd><dt>{t('cutoff')}</dt><dd>{m.cutoff}</dd></dl>{typeof m.drilldown === 'string' && m.drilldown.startsWith('/') && !m.drilldown.startsWith('//') && <Link className="link-button" to={m.drilldown}>{t('details')}<ArrowRight size={14} /></Link>}</article>)}</section>}{data.data && !data.data.metrics.length && <div className="empty">{t('empty')}</div>}
  </>;
}
