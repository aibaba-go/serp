import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

it('renders the authenticated workspace after a successful real sign-in response', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return new Response('{"error":{"code":"unauthenticated","message":"Sign in required"}}', { status: 401 });
    if (String(url).endsWith('/auth/login')) return new Response(JSON.stringify({ user: { id: 2, name: 'Authenticated colleague', language: 'en', theme: 'light', roles: [], must_change_password: false }, apps: [], modules: [], permissions: [], scopes: {}, settings: {} }));
    return new Response('{"items":[]}');
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><App /></MemoryRouter></QueryClientProvider>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'EN' }));
  await user.type(screen.getByLabelText('Account'), 'test-only');
  await user.type(screen.getByLabelText('Password'), 'FixtureOnly2026');
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByText('Your business apps')).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Sign in' })).not.toBeInTheDocument();
});
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';

it.each([['settle', '/settle', '/settle/sources'], ['stock', '/stock', '/stock/balances'], ['sales', '/sales', '/trade/sales'], ['purchase', '/purchase', '/purchase/orders'], ['contracts', '/contracts', '/trade/contracts'], ['people', '/people', '/core/users'], ['org', '/org', '/core/departments'], ['roles', '/roles', '/core/roles'], ['workflows', '/workflows', '/core/approval-policies'], ['settings', '/settings', '/core/settings'], ['plugins', '/plugins', '/core/modules'], ['audit', '/audit', '/core/audit'], ['operations', '/operations', '/core/ops/health'], ['approvals', '/approvals', '/core/approvals']])('opens the authorized %s application', async (id, route, endpoint) => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    if (String(url).endsWith('/auth/me')) return new Response(JSON.stringify({ user: { id: 1, login: 'admin', name: 'Admin', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: [{ id, route, group: 'system', name: { en: id }, description: {}, icon: 'users' }], modules: [], permissions: ['system.admin'], scopes: {}, settings: {} }));
    return new Response(JSON.stringify({ items: [], values: {}, database: { ok: true }, backup: { status: 'not_configured' }, problems: [] }));
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>);
  await vi.waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes(endpoint))).toBe(true));
  expect(screen.queryByText('This app is unavailable or outside your access')).not.toBeInTheDocument();
});
import { App } from './App';

it('opens the server-authorized data import workflow without automatic writes', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    if (String(url).endsWith('/auth/me')) return new Response(JSON.stringify({ user: { id: 1, name: 'Importer', language: 'en', theme: 'light', roles: [] }, apps: [{ id: 'imports', route: '/imports', group: 'data', name: { en: 'Data import' }, description: {}, icon: 'upload' }], modules: [], permissions: ['master.write'], scopes: {}, settings: {} }));
    return new Response('{}');
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={['/imports']}><App /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByLabelText('CSV content')).toBeVisible();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/master/import'))).toBe(false);
});

it('shows the sign-in page in Chinese by default', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"error":{"code":"unauthenticated","message":"Sign in required"}}', { status: 401 }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><App /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByRole('heading', { name: '登录' })).toBeVisible();
  expect(screen.getByLabelText('账号')).toBeVisible();
  expect(screen.getByRole('button', { name: '中文' })).toHaveAttribute('aria-pressed', 'true');
  expect(document.documentElement.lang).toBe('zh');
});

it('blocks manually entered unauthorized routes without fetching business data', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    if (String(url).endsWith('/auth/me')) return new Response(JSON.stringify({ user: { id: 1, login: 'sysadmin', name: 'Admin', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: [], modules: [], permissions: ['system.admin'], scopes: {}, settings: {} }));
    return new Response('{"items":[]}');
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={['/sales/1']}><App /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText('This app is unavailable or outside your access')).toBeVisible();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/trade/'))).toBe(false);
});
