import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { Shell } from './Shell';
import { LocaleProvider } from './i18n';

const me = {
  user: { id: 1, login: 'owner', name: 'สมชาย', language: 'th', theme: 'light', roles: ['owner'], must_change_password: false },
  apps: [{ id: 'stock', route: '/stock', group: 'supply', module: 'STOCK', icon: 'warehouse', name: { zh: '库存', en: 'Inventory', th: 'สต็อก' }, description: { zh: '库存余额', en: 'Physical balances', th: 'ยอดคงเหลือ' } }],
  modules: [{ id: 'STOCK', version: '1.0.0', name: { zh: '库存', en: 'Inventory', th: 'สต็อก' } }],
  permissions: ['stock.read'], scopes: { 'stock.read': 'all' }, settings: {},
};

it('renders only server-authorized apps and switches locale and theme without a sidebar', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(me)));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><LocaleProvider initialLanguage="th" initialTheme="light"><Shell me={me} onLogout={vi.fn()}><p>Business screen</p></Shell></LocaleProvider></MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole('navigation', { name: 'เมนูหลัก' })).toBeVisible();
  expect(screen.queryByText('BOM')).not.toBeInTheDocument();
  expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'EN' }));
  expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Dark theme' }));
  expect(document.documentElement.dataset.theme).toBe('dark');
  expect(document.documentElement.lang).toBe('en');
});
