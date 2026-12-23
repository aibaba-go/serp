import { useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Sun, Moon, Search, LogOut, Grid2X2, Warehouse, Users, Package, ShoppingCart, ChartNoAxesCombined, FileText, ShieldCheck, Workflow, Database, Settings, CircleCheck, Blocks, Building2, History, Wallet, Server, Upload, ArrowRight, Layers, CalendarDays, Factory } from 'lucide-react';
import type { Me } from './types';
import { useLocale } from './i18n';
import { api } from './api';

export function AppIcon({ name, size = 20 }: { name: string; size?: number }) {
  const Icon = ({ warehouse: Warehouse, users: Users, box: Package, cart: ShoppingCart, chart: ChartNoAxesCombined, file: FileText, shield: ShieldCheck, route: Workflow, database: Database, sliders: Settings, check: CircleCheck, puzzle: Blocks, org: Building2, clock: History, wallet: Wallet, server: Server, upload: Upload, report: ChartNoAxesCombined, layers: Layers, calendar: CalendarDays, factory: Factory } as Record<string, typeof Warehouse>)[name] || Grid2X2;
  return <Icon size={size} strokeWidth={1.6} aria-hidden="true" />;
}

export function Brand() {
  return <span className="brand-lockup"><svg viewBox="0 0 32 32" width="30" height="35" aria-hidden="true"><path d="M5 27 15 5h3l11 22h-8l-5-11-5 11Z" fill="currentColor" /></svg><span><strong>AIBABA <small>ERP</small></strong><em>BUSINESS, CONNECTED.</em></span></span>;
}

export function Shell({ me, onLogout, children }: { me: Me; onLogout: () => void; children: ReactNode }) {
  const { t, label, language, theme, setLanguage, setTheme } = useLocale();
  const [search, setSearch] = useState('');
  const [error, setError] = useState('');
  const location = useLocation();
  const current = me.apps.find(a => location.pathname === a.route || location.pathname.startsWith(a.route + '/'));
  const groups = ['workspace', 'business', 'manufacturing', 'supply', 'finance', 'data', 'system'].filter(g => g === 'workspace' || me.apps.some(a => a.group === g));
  const matches = me.apps.filter(a => `${label(a.name)} ${a.module}`.toLowerCase().includes(search.toLowerCase()));
  async function preferences(value: { language?: string; theme?: string }) {
    try { await api('/auth/preferences', { method: 'PATCH', body: value }); } catch (e) { setError((e as Error).message); }
  }
  return <>
    <header className="masthead">
      <Link to="/" aria-label={t('home')}><Brand /></Link>
      <div className="command-search"><Search size={16} /><input aria-label={t('searchApps')} placeholder={t('searchApps')} value={search} onChange={e => setSearch(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') setSearch(''); }} />
        {search && <div className="search-results">{matches.length ? matches.map(a => <Link to={a.route} key={a.id} onClick={() => setSearch('')}><AppIcon name={a.icon} /><span>{label(a.name)}<small>{a.module}</small></span><ArrowRight size={14} /></Link>) : <p>{t('empty')}</p>}</div>}
      </div>
      <div className="appearance-controls">
        <div className="switch-group">{(['light', 'dark'] as const).map(choice => <button key={choice} aria-label={t(choice)} aria-pressed={theme === choice} onClick={() => { setTheme(choice); void preferences({ theme: choice }); }}>{choice === 'light' ? <Sun size={17} /> : <Moon size={17} />}</button>)}</div>
        <div className="switch-group">{(['zh', 'en', 'th'] as const).map(l => <button key={l} aria-pressed={language === l} onClick={() => { setLanguage(l); void preferences({ language: l }); }}>{l === 'zh' ? '中文' : l === 'en' ? 'EN' : 'ไทย'}</button>)}</div>
        <Link to="/account" className="profile"><span className="avatar">{me.user.name.slice(0, 2)}</span><span>{me.user.name}<small>{String(me.settings['company.name'] || 'AIBABA ERP')}</small></span></Link>
        <button className="icon-button" aria-label={t('logout')} title={t('logout')} onClick={onLogout}><LogOut size={18} /></button>
      </div>
    </header>
    <nav className="app-navigation" aria-label={t('navigation')}>
      {groups.map(g => { const app = me.apps.find(a => a.group === g); return <Link key={g} className={(current?.group || 'workspace') === g ? 'active' : ''} to={g === 'workspace' ? '/' : app!.route}><AppIcon name={g === 'workspace' ? 'grid' : app!.icon} size={18} />{t(g)}</Link>; })}
    </nav>
    {current && <nav className="context-navigation" aria-label={t(current.group)}>{me.apps.filter(a => a.group === current.group).map(a => <Link key={a.id} to={a.route} className={a.id === current.id ? 'active' : ''}><AppIcon name={a.icon} size={15} />{label(a.name)}</Link>)}</nav>}
    <div className="edition"><span />BASE · {me.modules.length} modules <span className="edition-end">{t('authorized')}</span></div>
    <main>{error && <div className="alert error" role="alert">{error}<button onClick={() => setError('')} aria-label={t('close')}>×</button></div>}{children}</main>
    <footer>AIBABA ERP <span>DATA · PEOPLE · POSSIBILITIES</span></footer>
  </>;
}
