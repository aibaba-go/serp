import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['mfg.read', 'mfg.write', 'mfg.execute', 'bom.read', 'stock.read', 'field.cost'];
const doc = { id: 8, number: 'MO-8', qty: '10.123456', completed_qty: '4.123456', status: 'partial', version: 3, location_id: 1,
  start_date: '2027-01-10', due_date: '2027-01-15', bom_revision_id: 2, snapshot: { code: 'B-1', revision: 1, revision_id: 2,
    product: { id: 9, code: 'TOP', name: 'Finished', uom_code: 'kg' }, base_qty: '1', lines: [{ key: 'raw', qty: '2', product: { id: 3, code: 'RAW', name: 'Raw', uom_code: 'kg' }, child: null }] },
  materials: [{ id: 7, code: 'RAW', name: 'Raw', planned_qty: '20.246912', issued_qty: '10', reserved_qty: '5', allocated_qty: '8.246912' }],
  movements: [{ id: 5, material_id: 7, kind: 'issue', qty: '10', value: '20', stock_move_id: 10 }], receipts: [], allocations: [], unallocated_material_value: '3.506176' };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(perms = permissions, installed = true) { return { user: { id: 3, name: 'Maker', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'mfg', route: '/mfg', group: 'manufacturing', name: { en: 'Manufacturing execution' }, description: {}, icon: 'factory' }] : [], modules: [], permissions: perms, scopes: {}, settings: {} }; }
function wrap(route = '/mfg') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(path: string) {
  if (path.includes('/stock/locations')) return { items: [{ id: 1, code: 'MAIN', name: 'Main', kind: 'internal', active: true, usable: true }] };
  if (path.includes('/bom')) return { items: [{ id: 2, code: 'B-1', revision: 1, product_name: 'Finished' }], total: 1 };
  return path.endsWith('/mfg/orders/8') ? doc : { items: [doc], total: 1 };
}
it('opens manufacturing execution and displays frozen quantities without floating point conversion', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : respond(String(url))));
  wrap('/mfg/orders/8');
  expect(await screen.findByRole('heading', { name: 'MO-8' })).toBeVisible();
  expect(screen.getByText('20.246912')).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Frozen technical snapshot' })).toBeVisible();
});
it('labels released manufacturing orders as production rather than a released planning link', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : { items: [{ ...doc, status: 'released' }], total: 1 }));
  wrap();
  expect(await screen.findByText('Released for production', { selector: 'td span' })).toBeVisible();
});
it('creates a production order from a published revision preserving decimal strings', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.selectOptions(screen.getByLabelText('Locked BOM revision'), '2');
  await user.selectOptions(screen.getByLabelText('Location'), '1');
  await user.type(screen.getByLabelText('Quantity'), '10.123456');
  await user.clear(screen.getByLabelText('Start date'));
  await user.type(screen.getByLabelText('Start date'), '2027-01-10');
  await user.clear(screen.getByLabelText('Due date'));
  await user.type(screen.getByLabelText('Due date'), '2027-01-15');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ qty: '10.123456', bom_revision_id: 2, location_id: 1, batches: 1 }));
});
it('posts explicit supplemental consumption with a reason and stable idempotency on retry', async () => {
  const sent: any[] = [], keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent.push(JSON.parse(String(init.body))); keys.push(new Headers(init.headers).get('Idempotency-Key')!); return answer({ error: { code: 'mfg_issue_exceeds_plan', message: 'Consumption exceeds the plan' } }, 409); }
    return answer(respond(path));
  });
  wrap('/mfg/orders/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Issue materials' }));
  await user.selectOptions(screen.getByLabelText('Material line'), '7');
  await user.type(screen.getByLabelText('Quantity'), '1.123456');
  await user.click(screen.getByLabelText('Supplemental issue'));
  await user.type(screen.getByLabelText('Reason'), 'Verified consumption');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Issue materials' }));
  await screen.findByText('Consumption exceeds the plan');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Issue materials' }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(keys[0]).toBe(keys[1]);
  expect(sent[0]).toMatchObject({ version: 3, material_id: 7, qty: '1.123456', supplemental: true, reason: 'Verified consumption' });
});
it('returns against an original issue rather than deleting consumed facts', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap('/mfg/orders/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Return materials' }));
  await user.selectOptions(screen.getByLabelText('Original issue'), '5');
  await user.type(screen.getByLabelText('Quantity'), '1.000001');
  await user.type(screen.getByLabelText('Reason'), 'Unused');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Return materials' }));
  await waitFor(() => expect(sent).toMatchObject({ issue_id: 5, qty: '1.000001', reason: 'Unused', version: 3 }));
});
it('posts exact completion into active quarantine without offering transit or inactive stock', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (path.includes('/stock/locations')) return answer({ items: [
      { id: 1, code: 'MAIN', name: 'Main', kind: 'internal', active: true, usable: true },
      { id: 2, code: 'QUALITY', name: 'Quarantine', kind: 'quality', active: true, usable: false },
      { id: 3, code: 'TRANSIT', name: 'Transit', kind: 'transit', active: true, usable: false },
      { id: 4, code: 'INACTIVE', name: 'Inactive quarantine', kind: 'quality', active: false, usable: false },
      { id: 5, code: 'SUPPLIER', name: 'Supplier', kind: 'supplier', active: true, usable: false },
    ] });
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap('/mfg/orders/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Post completion' }));
  const target = await screen.findByRole('combobox', { name: 'To location' });
  await user.selectOptions(target, '2');
  expect(within(target).queryByRole('option', { name: /TRANSIT|INACTIVE|SUPPLIER/ })).not.toBeInTheDocument();
  await user.type(screen.getByLabelText('Quantity'), '1.000001');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Post completion' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, qty: '1.000001', to_location_id: 2 }));
});
it('defaults completion to the manufacturing stock location', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap('/mfg/orders/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Post completion' }));
  await user.type(screen.getByLabelText('Quantity'), '1.000001');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Post completion' }));
  await waitFor(() => expect(sent).toMatchObject({ qty: '1.000001', to_location_id: 1 }));
});
it('does not fetch location metadata without stock access during completion', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['mfg.read', 'mfg.execute']) : respond(String(url))));
  wrap('/mfg/orders/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Post completion' }));
  expect(screen.getByLabelText('To location')).toHaveValue(1);
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/stock/locations'))).toBe(false);
});
it('keeps read-only manufacturing free of execution controls', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['mfg.read']) : respond(String(url))));
  wrap('/mfg/orders/8');
  await screen.findByRole('heading', { name: 'MO-8' });
  for (const name of ['Issue materials', 'Return materials', 'Post completion', 'Cancel production']) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
});
it.each(['/mfg', '/mfg/orders/8', '/mfg/unknown'])('never loads unauthorized manufacturing data: %s', async route => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([], false) : {}));
  wrap(route);
  await screen.findByText('This app is unavailable or outside your access');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/mfg'))).toBe(false);
});
