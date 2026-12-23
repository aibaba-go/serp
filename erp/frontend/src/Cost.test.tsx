import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['cost.read', 'cost.write', 'cost.approve', 'field.cost'];
const doc = { id: 4, code: 'CST-4', title: 'Assembly', version: 2, base_currency: 'CNY', lines: [{ key: 'steel', name: 'Steel', category: 'material', qty: '10.123456' }],
  original_budget: '20', approved_budget: '25', actual_amount: '4', unallocated_amount: '0', facts: [], snapshots: [], forecasts: [] };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(installed = true) { return { user: { id: 3, name: 'Cost controller', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] },
  apps: installed ? [{ id: 'cost', route: '/cost', group: 'operations', name: { en: 'Cost control' }, description: {}, icon: 'chart' }] : [], modules: [], permissions, scopes: {}, settings: {} }; }
function wrap(route = '/cost/objects/4') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(url: string) { return url.endsWith('/auth/me') ? session() : url.includes('/cost/objects/4') ? doc : { items: [doc], total: 1 }; }

it('shows original approved budgets and actual separately without inventing EAC', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(respond(String(url))));
  wrap();
  expect(await screen.findByRole('heading', { name: 'CST-4' })).toBeVisible();
  expect(screen.getByText('Original budget')).toBeVisible();
  expect(screen.getByText('Approved budget')).toBeVisible();
  expect(screen.getByText('Actual cost')).toBeVisible();
  expect(screen.getByText('10.123456')).toBeVisible();
  expect(screen.getByText('No saved forecast')).toBeVisible();
});
it('submits exact estimate prices and preserves null unknown recovery basis', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ id: 8 }); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Save estimate' }));
  await user.type(screen.getByLabelText('Unit price'), '2.123456');
  await user.type(screen.getByLabelText('Reason'), 'Frozen price basis');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 2, kind: 'estimate', lines: [{ key: 'steel', unit_price: '2.123456', currency_code: 'CNY', tax_recoverable: null }] }));
});
it('collects exclusive remaining forecast scope as exact strings', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ id: 9 }); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Save forecast' }));
  await user.selectOptions(screen.getByLabelText('Cost scope'), 'steel');
  await user.type(screen.getByLabelText('Source identity'), 'remaining-1');
  await user.selectOptions(screen.getByLabelText('Remaining category'), 'acquired');
  await user.type(screen.getByLabelText('Quantity'), '8.123456');
  await user.type(screen.getByLabelText('Amount'), '22.123456');
  await user.type(screen.getByLabelText('Reason'), 'Allocated but not consumed');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ remaining: [{ key: 'steel', source_key: 'remaining-1', kind: 'acquired', qty: '8.123456', amount: '22.123456' }] }));
});
it('creates a BOM order estimate with exact quantity and explicit batch count', async () => {
  let sent: any, path = '';
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { path = String(url); sent = JSON.parse(String(init.body)); return answer({ ...doc, id: 4 }); }
    return answer(String(url).endsWith('/auth/me') ? { ...session(), permissions: [...permissions, 'bom.read', 'route.read'] } : respond(String(url)));
  });
  wrap('/cost'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Estimate from BOM' }));
  const dialog = within(screen.getByRole('dialog'));
  await user.type(dialog.getByLabelText('Code'), 'BC-1');
  await user.type(dialog.getByLabelText('Title'), 'BOM estimate');
  await user.type(dialog.getByLabelText('BOM revision ID'), '3');
  await user.type(dialog.getByLabelText('Routing revision ID (optional)'), '7');
  await user.clear(dialog.getByLabelText('Quantity'));
  await user.type(dialog.getByLabelText('Quantity'), '10.123456');
  await user.clear(dialog.getByLabelText('Batch count'));
  await user.type(dialog.getByLabelText('Batch count'), '2');
  await user.type(dialog.getByLabelText('Reason'), 'Frozen order basis');
  await user.click(dialog.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ revision_id: 3, route_revision_id: 7, qty: '10.123456', batches: 2 }));
  expect(path).toContain('/cost/from-bom');
});
it('hides write actions from read-only cost controllers', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? { ...session(), permissions: ['cost.read', 'field.cost'] } : doc));
  wrap(); await screen.findByRole('heading', { name: 'CST-4' });
  expect(screen.queryByRole('button', { name: 'Save estimate' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Save forecast' })).not.toBeInTheDocument();
});
it.each([['zh', '委外', '查看'], ['en', 'Subcontract', 'Open'], ['th', 'จ้างผลิต', 'เปิด']])('localizes subcontract facts without enabling manual reversal in %s', async (language, kind, open) => {
  const fact = { id: 7, key: 'steel', source_key: 'subcon.movement:7', kind: 'subcontract', qty: '1', amount: '4' };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? {
    ...session(), user: { ...session().user, language },
  } : { ...doc, facts: [fact] }));
  wrap(); await screen.findByRole('heading', { name: 'CST-4' });
  expect(screen.getByRole('cell', { name: kind })).toBeVisible();
  await userEvent.setup().click(screen.getByRole('button', { name: open }));
  expect(within(screen.getByRole('dialog')).queryByRole('textbox')).not.toBeInTheDocument();
});

for (const path of ['/cost', '/cost/objects/4']) it(`does not fetch uninstalled COST route ${path}`, async () => {
  const requests: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { requests.push(String(url)); return answer(session(false)); });
  wrap(path); await screen.findByText('This app is unavailable or outside your access');
  expect(requests.filter(url => url.includes('/cost'))).toEqual([]);
});
