import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['route.read', 'route.write', 'route.publish', 'route.execute', 'mfg.read', 'mfg.execute', 'field.cost', 'master.read'];
const op = { key: 'cut', name: 'Cut', resource_id: 3, resource_code: 'WC-3', resource_name: 'Cutting', setup_minutes: '10', unit_minutes: '2.123456', hourly_rate: '12.000000' };
const revision = { id: 4, code: 'RT-4', revision: 1, source_revision_id: null, product_id: 9, product: { id: 9, name: 'Output', code: 'TOP', uom_code: 'pcs' }, operations: [op], status: 'published', version: 3, note: null, reason: null };
const execution = { order_id: 8, number: 'MO-8', revision_id: 4, qty: '10', start_date: '2027-01-10', due_date: '2027-01-15', version: 2, code: 'RT-4', revision: 1,
  operations: [{ ...op, good_qty: '4.123456', scrap_qty: '0.000000', minutes: '8.000001', planned_minutes: '31.234560' }],
  reports: [{ id: 5, operation_key: 'cut', good_qty: '4.123456', scrap_qty: '0', minutes: '8.000001', value: '1.600000', reverses_id: null, reason: null, rework: false, created_at: '2027-01-10' }] };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(perms = permissions, installed = true) { return { user: { id: 3, name: 'Maker', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'route', route: '/route', group: 'manufacturing', name: { en: 'Routing & reporting' }, description: {}, icon: 'workflow' }] : [], modules: [], permissions: perms, scopes: {}, settings: {} }; }
function wrap(route = '/route') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(path: string) {
  if (path.includes('/master/products')) return { items: [{ id: 9, code: 'TOP', name: 'Output', kind: 'finished' }], total: 1 };
  if (path.includes('/resources')) return { items: [{ id: 3, code: 'WC-3', name: 'Cutting', daily_minutes: '480', hourly_rate: '12', active: true, version: 1 }], total: 1 };
  if (path.includes('/mfg/orders/8')) return { id: 8, number: 'MO-8', status: 'released', version: 2 };
  if (path.includes('/executions/8')) return execution;
  if (path.includes('/revisions/4')) return revision;
  return { items: [revision], total: 1 };
}
it('shows frozen routing and exact operation quantities', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : respond(String(url))));
  wrap('/route/executions/8');
  expect(await screen.findByRole('heading', { name: 'MO-8 · RT-4 R1' })).toBeVisible();
  expect(screen.getByText('31.234560')).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Immutable production reports' })).toBeVisible();
});
it('creates a routing revision without converting standard times to floating point', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...revision, status: 'draft' }); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Code'), 'RT-NEW');
  await user.selectOptions(screen.getByLabelText('Output product'), '9');
  await user.type(screen.getByLabelText('Operation name'), 'Cut');
  await user.selectOptions(screen.getByLabelText('Resource'), '3');
  await user.clear(screen.getByLabelText('Minutes per unit'));
  await user.type(screen.getByLabelText('Minutes per unit'), '2.123456');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ code: 'RT-NEW', product_id: 9, operations: [{ name: 'Cut', resource_id: 3, unit_minutes: '2.123456' }] }));
});
it('keeps published revisions immutable and derives through an explicit reason', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...revision, id: 6, status: 'draft', revision: 2 }); }
    return answer(respond(String(url)));
  });
  wrap('/route/revisions/4'); const user = userEvent.setup();
  await screen.findByRole('heading', { name: 'RT-4 · R1' });
  expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Derive revision' }));
  await user.type(screen.getByLabelText('Reason'), 'Reduce setup');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Derive revision' }));
  await waitFor(() => expect(sent).toEqual({ version: 3, reason: 'Reduce setup' }));
});
it('reports explicit rework and preserves idempotency only for unchanged retries', async () => {
  const sent: any[] = [], keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent.push(JSON.parse(String(init.body))); keys.push(new Headers(init.headers).get('Idempotency-Key')!); return answer({ error: { code: 'route_sequence', message: 'Previous operation incomplete' } }, 409); }
    return answer(respond(String(url)));
  });
  wrap('/route/executions/8'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Report production' }));
  await user.selectOptions(screen.getByLabelText('Operation'), 'cut');
  await user.clear(screen.getByLabelText('Good output'));
  await user.type(screen.getByLabelText('Good output'), '1.123456');
  await user.click(screen.getByLabelText('Rework'));
  await user.type(screen.getByLabelText('Reason'), 'Replacement output');
  const submit = within(screen.getByRole('dialog')).getByRole('button', { name: 'Report production' });
  await user.click(submit); await screen.findByText('Previous operation incomplete'); await user.click(submit);
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[0]).toMatchObject({ version: 2, operation_key: 'cut', good_qty: '1.123456', rework: true, reason: 'Replacement output' });
  expect(keys[1]).toBe(keys[0]);
  await user.clear(screen.getByLabelText('Good output')); await user.type(screen.getByLabelText('Good output'), '2.123456'); await user.click(submit);
  await waitFor(() => expect(keys).toHaveLength(3)); expect(keys[2]).not.toBe(keys[0]);
});
it('shows reversal quantities and labor values as signed facts with operation names', async () => {
  const doc = { ...execution, reports: [...execution.reports, { ...execution.reports[0], id: 6, reverses_id: 5 }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : String(url).includes('/executions/8') ? doc : respond(String(url))));
  wrap('/route/executions/8');
  await screen.findByRole('heading', { name: 'Immutable production reports' });
  const row = screen.getByText('6', { exact: true }).closest('tr')!;
  expect(within(row).getByText('Cut', { exact: true })).toBeVisible();
  expect(within(row).getByText('-4.123456')).toBeVisible();
  expect(within(row).getByText('-8.000001')).toBeVisible();
  expect(within(row).getByText('-1.600000')).toBeVisible();
  expect(within(row).getByText('No', { exact: true })).toBeVisible();
});
it('hides reporting and rates from a read-only engineer', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['route.read', 'mfg.read']) : respond(String(url))));
  wrap('/route/executions/8');
  await screen.findByRole('heading', { name: 'MO-8 · RT-4 R1' });
  expect(screen.queryByRole('button', { name: 'Report production' })).not.toBeInTheDocument();
  expect(screen.queryByText('12.000000')).not.toBeInTheDocument();
});
it.each(['/route', '/route/revisions/4', '/route/executions/8', '/route/resources'])('does not fetch uninstalled routing data: %s', async path => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([], false) : {}));
  wrap(path); await screen.findByText('This app is unavailable or outside your access');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/route'))).toBe(false);
});
