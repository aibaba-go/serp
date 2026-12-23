import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['rfq.read', 'rfq.write', 'rfq.approve', 'field.quote', 'master.read', 'purchase.write', 'trade.write'];
const item = { id: 9, code: 'ITEM-9', name: 'Material', uom_id: 1, uom_code: 'pcs', uom_decimals: 6 };
const scope = { id: 4, code: 'RFQ-4', revision: 1, title: 'Pump sourcing', status: 'published', version: 2, base_currency: 'CNY', lines: [{ key: 'a', product_id: 9, product: item, qty: '10.123456' }, { key: 'b', product_id: 9, product: item, qty: '5' }] };
const quote = { id: 6, partner_id: 3, partner: { name: 'Supplier A' }, round: 2, latest: true, expired: false, valid_until: '2027-12-31', payment_terms_days: 30, delivery_days: 10, warranty: '12 months', deviations: '', total_amount: null, fees_amount: '3', lines: [{ key: 'a', qty: '10.123456', amount: '0', complete: true, sources: [] }, { key: 'b', qty: '0', amount: null, complete: false, sources: [] }], raw: { lines: [], currency_code: 'CNY' }, fees: [], comparison: {} };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(perms = permissions, installed = true) { return { user: { id: 3, name: 'Buyer', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'rfq', route: '/rfq', group: 'supply', name: { en: 'Supplier quotations' }, description: {}, icon: 'compare' }] : [], modules: [], permissions: perms, scopes: {}, settings: {} }; }
function wrap(route = '/rfq') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(path: string) {
  if (path.includes('/master/products')) return { items: [item], total: 1 };
  if (path.includes('/master/partners')) return { items: [{ id: 3, name: 'Supplier A', code: 'SUP-3' }], total: 1 };
  if (path.includes('/master/currencies')) return [{ code: 'CNY', name: 'Yuan' }];
  if (path.includes('/master/uoms')) return { uoms: [{ id: 1, code: 'pcs', name: 'Piece' }] };
  if (path.includes('/master/taxes')) return [];
  if (path.includes('/comparison')) return { package: scope, quotes: [quote], awards: [] };
  if (path.includes('/packages/4')) return scope;
  return { items: [scope], total: 1 };
}
it('keeps missing supplier scope separate from a real zero quote', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : respond(String(url))));
  wrap('/rfq/packages/4');
  expect(await screen.findByRole('heading', { name: 'RFQ-4 · R1' })).toBeVisible();
  expect(await screen.findByText('Missing supplier coverage')).toBeVisible();
  expect(screen.getByText('0', { exact: true })).toBeVisible();
  expect(screen.getByText('10.123456')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
});
it('creates scope with stable line identities and exact quantities', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...scope, status: 'draft' }); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Code'), 'RFQ-NEW'); await user.type(screen.getByLabelText('Title'), 'Components');
  await user.selectOptions(screen.getByLabelText('Item'), '9');
  await user.clear(screen.getByLabelText('Quantity')); await user.type(screen.getByLabelText('Quantity'), '10.123456');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ code: 'RFQ-NEW', title: 'Components', lines: [{ product_id: 9, qty: '10.123456', key: expect.any(String) }] }));
});
it('collects supplier quote mappings and preserves retry identity only for identical input', async () => {
  const sent: any[] = [], keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent.push(JSON.parse(String(init.body))); keys.push(new Headers(init.headers).get('Idempotency-Key')!); return answer({ error: { code: 'version_conflict', message: 'Reload scope' } }, 409); }
    return answer(respond(String(url)));
  });
  wrap('/rfq/packages/4'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Receive supplier quote' }));
  await user.selectOptions(screen.getByLabelText('Supplier'), '3'); await user.selectOptions(screen.getByLabelText('Currency'), 'CNY');
  await user.type(screen.getByLabelText('Valid until'), '2027-12-31');
  await user.selectOptions(screen.getByLabelText('Unit'), '1');
  await user.type(screen.getByLabelText('Unit price'), '2.123456');
  await user.selectOptions(screen.getByLabelText('Tax recovery basis'), 'false');
  await user.selectOptions(screen.getByLabelText('Scope line'), 'a');
  await user.type(screen.getByLabelText('Mapped quantity'), '10.123456');
  const submit = within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' });
  await user.click(submit); await screen.findByText('Reload scope'); await user.click(submit);
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[0]).toMatchObject({ package_version: 2, partner_id: 3, lines: [{ unit_price: '2.123456', tax_recoverable: false, targets: [{ key: 'a', qty: '10.123456' }] }] });
  expect(keys[1]).toBe(keys[0]);
  await user.clear(screen.getByLabelText('Unit price')); await user.type(screen.getByLabelText('Unit price'), '3.123456'); await user.click(submit);
  await waitFor(() => expect(keys).toHaveLength(3)); expect(keys[2]).not.toBe(keys[0]);
});
it('creates a separate comparison estimate without changing supplier coverage', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ id: 8, status: 'draft', version: 1 }); }
    return answer(respond(String(url)));
  });
  wrap('/rfq/packages/4'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Add comparison estimate' }));
  await user.type(screen.getByLabelText('Comparison amount per unit'), '3.123456');
  await user.selectOptions(screen.getByLabelText('Scope line'), 'b');
  await user.type(screen.getByLabelText('Reason'), 'Unquoted scope estimate');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ package_version: 2, currency_code: 'CNY', lines: [{ key: 'b', unit_amount: '3.123456' }], reason: 'Unquoted scope estimate' }));
});
it('does not fetch financial quotes for technical read-only access', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['rfq.read']) : respond(String(url))));
  wrap('/rfq/packages/4'); await screen.findByRole('heading', { name: 'RFQ-4 · R1' });
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/comparison'))).toBe(false);
  expect(screen.queryByRole('button', { name: 'Receive supplier quote' })).not.toBeInTheDocument();
});
it.each(['/rfq', '/rfq/packages/4', '/rfq/awards/8'])('does not request an uninstalled RFQ plugin: %s', async route => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([], false) : {}));
  wrap(route); await screen.findByText('This app is unavailable or outside your access');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/rfq'))).toBe(false);
});
