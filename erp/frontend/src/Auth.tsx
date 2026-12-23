import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ArrowRight, ShieldCheck } from 'lucide-react';
import { api } from './api';
import type { Me } from './types';
import { useLocale } from './i18n';
import { Brand } from './Shell';
import { ErrorNotice } from './ui';

export function Login({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const { t, language, setLanguage } = useLocale();
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const job = useMutation({ mutationFn: () => api<Me>('/auth/login', { method: 'POST', body: { login, password } }), onSuccess: me => { setPassword(''); onSignedIn(me); } });
  return <div className="login-layout"><section className="login-story"><Brand /><div><div className="eyebrow">YOUR BUSINESS, CONNECTED.</div><h1>{t('hero1')}<br /><span>{t('hero2')}</span></h1><p>{t('heroNote')}</p></div><span className="login-caption">DATA · PEOPLE · POSSIBILITIES</span></section><section className="login-panel"><div className="switch-group">{(['zh', 'en', 'th'] as const).map(l => <button key={l} aria-pressed={language === l} onClick={() => setLanguage(l)}>{l === 'zh' ? '中文' : l === 'en' ? 'EN' : 'ไทย'}</button>)}</div><form onSubmit={e => { e.preventDefault(); job.mutate(); }}><div className="login-icon"><ShieldCheck size={25} /></div><h2>{t('login')}</h2><p className="muted">{t('loginHint')}</p><label className="field"><span>{t('account')}</span><input autoFocus autoComplete="username" required maxLength={60} value={login} onChange={e => setLogin(e.target.value)} /></label><label className="field"><span>{t('password')}</span><input type="password" autoComplete="current-password" required maxLength={200} value={password} onChange={e => setPassword(e.target.value)} /></label><ErrorNotice error={job.error} /><button className="primary login-submit" disabled={job.isPending}>{job.isPending ? t('loading') : t('login')}<ArrowRight size={17} /></button></form><small>AIBABA ERP · Secure business workspace</small></section></div>;
}

export function PasswordChange({ required = false, onChanged }: { required?: boolean; onChanged: () => void }) {
  const { t } = useLocale();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const job = useMutation({ mutationFn: () => api('/auth/password', { method: 'POST', body: { current_password: current, new_password: next } }), onSuccess: () => { setCurrent(''); setNext(''); onChanged(); } });
  return <section className="panel account-panel"><h2>{t('changePassword')}</h2>{required && <p className="alert">{t('passwordRequired')}</p>}<form onSubmit={e => { e.preventDefault(); job.mutate(); }}><label className="field"><span>{t('current_password')}</span><input autoComplete="current-password" type="password" required value={current} onChange={e => setCurrent(e.target.value)} /></label><label className="field"><span>{t('new_password')}</span><input autoComplete="new-password" type="password" required minLength={10} maxLength={200} value={next} onChange={e => setNext(e.target.value)} /></label><ErrorNotice error={job.error} /><button className="primary" disabled={job.isPending}>{t('save')}</button>{job.isSuccess && <p role="status">{t('saved')}</p>}</form></section>;
}
