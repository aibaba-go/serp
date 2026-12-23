import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['plan.read', 'plan.write', 'plan.run', 'plan.convert', 'stock.read', 'master.read', 'purchase.read', 'purchase.write', 'field.quote'];
const source = { id: 1, source_key: 'FORECAST-1', source_version: 3, kind: 'forecast', product_id: 2, location_id: 1, due_date: '2027-01-15', qty: '100.123456', delivered_qty: '0', customer_key: 'C1', forecast_group: 'G1', business_key: null, active: true, history: [], version: 3 };
const suggestion = { id: 10, run_id: 5, product_id: 2, supply_kind: 'purchase', due_date: '2027-01-15', release_date: '2027-01-14', qty: '100.123456', net_qty: '100.123456', excess_qty: '0', status: 'proposed', version: 1, sources: [{ source_key: 'FORECAST-1', qty: '100.123456' }] };
const doc = { id: 5, location_id: 1, start_date: '2027-01-01', end_date: '2027-01-31', status: 'success', version: 1, snapshot: { products: [{ id: 2, code: 'MAT', name: 'Material', uom_code: 'kg' }], supplies: [] }, result: { consumption: [], warnings: [], buckets: [{ product_id: 2, date: '2027-01-15', opening_qty: '0', demand_qty: '100.123456', supply_qty: '0', pending_qty: '0', suggested_qty: '100.123456', closing_qty: '0' }] }, suggestions: [suggestion] };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(perms = permissions, installed = true) { return { user: { id: 3, name: 'Planner', language: 'en', theme: 'light', must_change_password: false, roles: [] }, apps: installed ? [{ id: 'plan', route: '/plan', group: 'manufacturing', name: { en: 'MRP · Material Requirements Planning' }, description: {}, icon: 'calendar' }] : [], modules: [], permissions: perms, scopes: {}, settings: {} }; }
function wrap(route = '/plan') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(path: string) {
  if (path.includes('/master/products')) return { items: [{ id: 2, code: 'MAT', name: 'Material', kind: 'raw' }], total: 1 };
  if (path.includes('/stock/locations')) return { items: [{ id: 1, code: 'MAIN', name: 'Main', kind: 'internal', active: true, usable: true }] };
  if (path.includes('/master/partners')) return { items: [{ id: 7, name: 'Supplier', is_supplier: true }], total: 1 };
  if (path.includes('/plan/demands')) return { items: [source], total: 1 };
  if (path.endsWith('/plan/runs/5')) return doc;
  if (path.includes('/plan/runs')) return { items: [doc], total: 1 };
  return { items: [], total: 0 };
}
it('creates a demand without leaking policy-only BOM fields', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(source); }
    return answer(respond(path));
  });
  wrap();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Demand pool' }));
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Source key'), 'NEW-1');
  await user.selectOptions(screen.getByLabelText('Item'), '2');
  await user.selectOptions(screen.getByLabelText('Location'), '1');
  await user.type(screen.getByLabelText('Required date'), '2027-01-15');
  await user.type(screen.getByLabelText('Quantity'), '100.123456');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ source_key: 'NEW-1', product_id: 2, location_id: 1, qty: '100.123456', kind: 'firm' }));
  expect(sent).not.toHaveProperty('bom_revision_id');
});
it('edits an explicit source version without losing exact quantities', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...source, ...sent }); }
    return answer(respond(path));
  });
  wrap();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Demand pool' }));
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  await user.clear(screen.getByLabelText('Quantity'));
  await user.type(screen.getByLabelText('Quantity'), '200.654321');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ source_key: 'FORECAST-1', source_version: 4, qty: '200.654321', product_id: 2, location_id: 1 }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});
it('runs only on explicit request and displays daily netting', async () => {
  let sent: any;
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Calculate MRP' }));
  expect(fetcher.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  await user.selectOptions(screen.getByLabelText('Location'), '1');
  await user.clear(screen.getByLabelText('Start date'));
  await user.type(screen.getByLabelText('Start date'), '2027-01-01');
  await user.clear(screen.getByLabelText('End date'));
  await user.type(screen.getByLabelText('End date'), '2027-01-31');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Calculate MRP' }));
  await waitFor(() => expect(sent).toMatchObject({ location_id: 1, start_date: '2027-01-01', end_date: '2027-01-31', include_sales: false, include_purchase: false }));
  expect(await screen.findByRole('heading', { name: 'Daily netting' })).toBeVisible();
});
it('includes project demand only after an explicit authorized selection', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session([...permissions, 'project.read']));
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Calculate MRP' }));
  const drawer = within(screen.getByRole('dialog'));
  expect(drawer.getByLabelText('Include approved project materials')).not.toBeChecked();
  expect(drawer.getByText('Forecasts consume only with matching product, customer key, forecast group and month. Approved project materials enter only when selected; measured work is not material consumption.')).toBeVisible();
  await user.click(drawer.getByLabelText('Include approved project materials'));
  await user.selectOptions(drawer.getByLabelText('Location'), '1');
  await user.click(drawer.getByRole('button', { name: 'Calculate MRP' }));
  await waitFor(() => expect(sent).toMatchObject({ include_project: true }));
});
it('hides the project adapter without source permission', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : respond(String(url))));
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Calculate MRP' }));
  expect(within(screen.getByRole('dialog')).queryByLabelText('Include approved project materials')).not.toBeInTheDocument();
});
it('transfers one purchase suggestion and keeps its exact planned quantity', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...suggestion, status: 'converted', purchase_order_id: 77, version: 2 }); }
    return answer(respond(path));
  });
  wrap('/plan/runs/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create purchase draft' }));
  await user.selectOptions(screen.getByLabelText('Supplier'), '7');
  await user.clear(screen.getByLabelText('Unit price'));
  await user.type(screen.getByLabelText('Unit price'), '1.234567');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create purchase draft' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 1, partner_id: 7, unit_price: '1.234567', currency_code: 'THB' }));
  expect(sent).not.toHaveProperty('qty');
});
it('converts manufacturing without purchase pricing and traces the production order', async () => {
  let sent: any;
  const manufacturing = { ...suggestion, supply_kind: 'manufacture', bom_revision_id: 2 };
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer({ ...session([...permissions, 'mfg.read', 'mfg.write', 'bom.read']), modules: [{ id: 'MFG' }] });
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...manufacturing, status: 'converted', manufacturing_order_id: 88, version: 2 }); }
    return answer(path.endsWith('/plan/runs/5') ? { ...doc, suggestions: [manufacturing] } : respond(path));
  });
  wrap('/plan/runs/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create production draft' }));
  expect(screen.queryByLabelText('Unit price')).not.toBeInTheDocument();
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create production draft' }));
  await waitFor(() => expect(sent).toEqual({ version: 1 }));
  expect(fetcher.mock.calls.some(([url, init]) => String(url).endsWith('/plan/suggestions/10/manufacture') && init?.method === 'POST')).toBe(true);
});
it('uses order-neutral headings and release captions for a linked manufacturing order', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([...permissions, 'mfg.read']) : { ...doc, suggestions: [{ ...suggestion, supply_kind: 'manufacture', status: 'converted', manufacturing_order_id: 88 }] }));
  wrap('/plan/runs/5');
  expect(await screen.findByRole('columnheader', { name: 'Linked order' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'MO #88' })).toHaveAttribute('href', '/mfg/orders/88');
  expect(screen.getByRole('button', { name: 'Release cancelled order link' })).toBeVisible();
});
it('shows stale input advice without automatically rerunning or converting', async () => {
  let posts = 0;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { posts++; return answer({ error: { code: 'plan_stale', message: 'Planning inputs changed' } }, 409); }
    return answer(respond(path));
  });
  wrap('/plan/runs/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create purchase draft' }));
  await user.selectOptions(screen.getByLabelText('Supplier'), '7');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create purchase draft' }));
  expect(await screen.findByText('Planning inputs changed. Recalculate before transferring suggestions.')).toBeVisible();
  expect(posts).toBe(1);
});
it.each(['/plan', '/plan/runs/5', '/plan/unknown'])('does not request planning data outside authorized application access: %s', async route => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([], false) : {}));
  wrap(route);
  expect(await screen.findByText('This app is unavailable or outside your access')).toBeVisible();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/plan'))).toBe(false);
});
it('keeps read-only results free of execution buttons', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['plan.read']) : respond(String(url))));
  wrap('/plan/runs/5');
  await screen.findByRole('heading', { name: 'Daily netting' });
  expect(screen.queryByRole('button', { name: 'Create purchase draft' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Calculate MRP' })).not.toBeInTheDocument();
});
