import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation } from 'react-router-dom';
import { api, ApiError } from './api';
import { LocaleProvider, useLocale } from './i18n';
import { Login, PasswordChange } from './Auth';
import { Home, Analytics } from './Home';
import { Master, References } from './Master';
import { Imports } from './Imports';
import { Orders } from './Orders';
import { Contracts } from './Contracts';
import { Stock } from './Stock';
import { Settle } from './Settle';
import { Shell } from './Shell';
import { Approvals, People, Organization, Roles, Policies, CompanySettings, SystemRecords } from './Core';
import { ErrorNotice } from './ui';
import { businessPages } from './businessPlugins';
import type { Language, Me, Theme } from './types';

export function App() {
  const client = useQueryClient();
  const session = useQuery({ queryKey: ['me'], queryFn: () => api<Me | null>('/auth/me'), retry: false, staleTime: Infinity });
  useEffect(() => { const expired = () => { client.removeQueries({ predicate: q => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], null); }; window.addEventListener('erp:unauthenticated', expired); return () => window.removeEventListener('erp:unauthenticated', expired); }, [client]);
  function signedIn(me: Me) { client.removeQueries({ predicate: q => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], me); }
  async function logout() { await api('/auth/logout', { method: 'POST' }); client.removeQueries({ predicate: q => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], null); }
  if (session.isPending) return <div className="empty">AIBABA ERP…</div>;
  if (session.error && !(session.error instanceof ApiError && session.error.status === 401)) return <LocaleProvider><ErrorNotice error={session.error} /><button onClick={() => { void session.refetch(); }}>Retry</button></LocaleProvider>;
  const me = session.data;
  return <LocaleProvider key={me?.user.id || 'login'} initialLanguage={(me?.user.language || 'zh') as Language} initialTheme={(me?.user.theme || 'light') as Theme}>
    {me ? <Shell me={me} onLogout={() => { void logout(); }}><Business me={me} onPasswordChanged={() => { void session.refetch(); }} /></Shell> : <Login onSignedIn={signedIn} />}
  </LocaleProvider>;
}
function Business({ me, onPasswordChanged }: { me: Me; onPasswordChanged: () => void }) {
  const location = useLocation();
  const { t } = useLocale();
  if (me.user.must_change_password) return <PasswordChange required onChanged={onPasswordChanged} />;
  if (location.pathname === '/account') return <PasswordChange onChanged={onPasswordChanged} />;
  if (location.pathname === '/') return <Home me={me} />;
  const app = me.apps.find(a => location.pathname === a.route || location.pathname.startsWith(a.route + '/'));
  if (!app) return <div className="empty">{t('noAccess')}</div>;
  const PluginPage = businessPages.get(app.id);
  if (PluginPage) return <PluginPage permissions={me.permissions} />;
  switch (app.id) {
    case 'approvals': return <Approvals />;
    case 'people': return <People />;
    case 'org': return <Organization />;
    case 'roles': return <Roles />;
    case 'workflows': return <Policies />;
    case 'settings': return <CompanySettings />;
    case 'audit': case 'plugins': case 'operations': return <SystemRecords kind={app.id} />;
    case 'crm': return <Master entity="partners" permissions={me.permissions} />;
    case 'products': return <Master entity="products" permissions={me.permissions} />;
    case 'master': return <References permissions={me.permissions} />;
    case 'imports': return <Imports permissions={me.permissions} />;
    case 'analytics': return <Analytics permissions={me.permissions} />;
    case 'sales': case 'purchase': return <Orders side={app.id} permissions={me.permissions} />;
    case 'contracts': return <Contracts permissions={me.permissions} />;
    case 'stock': return <Stock permissions={me.permissions} />;
    case 'settle': return <Settle permissions={me.permissions} />;
    default: return <div className="empty">{t('noAccess')}</div>;
  }
}
