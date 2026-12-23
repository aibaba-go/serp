import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['subcon.read', 'subcon.write', 'subcon.execute', 'subcon.approve', 'purchase.read', 'purchase.receive', 'stock.read', 'stock.write', 'field.quote', 'field.cost', 'master.read'];
const doc = { id: 8, number: 'SC-8', version: 3, status: 'partial', partner_id: 2, partner_name: 'Supplier', product_id: 9,
  product: { code: 'OUT', name: 'Output', uom_code: 'kg' }, qty: '10.123456', completed_qty: '4', service_qty: '10', location_id: 1,
  custody_location_id: 4, due_date: '2027-01-15', purchase_order_id: 5, purchase_order_line_id: 6, reference: 'Project A',
  fee_basis: { number: 'PO-5', unit_price: '3.123456', currency_code: 'THB' },
  materials: [{ id: 7, product_id: 3, product: { code: 'RAW', name: 'Raw', uom_code: 'kg' }, ownership: 'company', qty: '20.246912', sent_qty: '20', returned_qty: '0', consumed_qty: '8', lost_qty: '0', at_supplier_qty: '12' }],
  movements: [{ id: 11, material_id: 7, kind: 'send', qty: '20', lot_code: 'RAW-A', value: '0', stock_move_id: 12 }], receipts: [] };
const po = { id: 5, number: 'PO-5', version: 9, partner_id: 2, status: 'partial', lines: [{ id: 6, product_kind: 'service', product_code: 'FEE', product_name: 'Processing', open_qty: '10' }, { id: 12, product_kind: 'raw', product_name: 'Not service' }] };
function answer(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
function session(perms = permissions, installed = true) { return { user: { id: 3, name: 'Maker', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'subcon', route: '/subcon', group: 'manufacturing', name: { en: 'Subcontracting' }, description: {}, icon: 'factory' }] : [], permissions: perms, modules: [], scopes: {}, settings: {} }; }
function wrap(route = '/subcon/tasks/8') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(path: string) {
  if (path.includes('/stock/locations')) return { items: [
    { id: 1, code: 'MAIN', name: 'Main', kind: 'internal', active: true, usable: true },
    { id: 2, code: 'QC', name: 'Quarantine', kind: 'quality', active: true, usable: false },
    { id: 3, code: 'INACTIVE', name: 'Inactive', kind: 'quality', active: false, usable: false },
    { id: 4, code: 'TRANSIT', name: 'Transit', kind: 'transit', active: true, usable: false },
  ] };
  if (path.includes('/master/products')) return { items: [{ id: 9, code: 'OUT', name: 'Output', kind: 'finished' }, { id: 3, code: 'RAW', name: 'Raw', kind: 'raw' }] };
  if (path.includes('/purchase/orders/5')) return po;
  if (path.includes('/purchase/orders')) return { items: [po], total: 1 };
  return path.endsWith('/subcon/tasks/8') ? doc : { items: [doc], total: 1 };
}
function mock() { return vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session() : respond(String(url)))); }
it('opens subcontract custody and immutable receipts without converting decimals', async () => {
  mock(); wrap();
  expect(await screen.findByRole('heading', { name: 'SC-8' })).toBeVisible();
  expect(screen.getByText('20.246912')).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Supply and consumption' })).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Subcontract receipts' })).toBeVisible();
});
it.each([['zh', '实际耗用量'], ['en', 'Actual consumption'], ['th', 'ปริมาณใช้จริง']])('labels actual material consumption distinctly from forecast reduction in %s', async (language, name) => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? {
    ...session(), user: { ...session().user, language },
  } : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'SC-8' });
  const header = screen.getByRole('columnheader', { name });
  expect(header).toBeVisible();
  expect(within(header.closest('table')!).getByRole('cell', { name: '8' })).toBeVisible();
});

it('creates from an actual service purchase line with exact material quantities', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(path));
  });
  wrap('/subcon'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.selectOptions(await screen.findByLabelText('Purchase order ID'), '5');
  await user.selectOptions(await screen.findByLabelText('Processing service line'), '6');
  expect(screen.queryByRole('option', { name: /Not service/ })).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText('Output product'), '9');
  await user.selectOptions(screen.getByLabelText('Location'), '1');
  await user.type(screen.getByLabelText('Quantity'), '10.123456');
  await user.type(screen.getByLabelText('Processing quantity'), '10');
  await user.type(screen.getByLabelText('Reference'), 'Project A');
  await user.selectOptions(screen.getByLabelText('Material product'), '3');
  await user.type(screen.getByLabelText('Planned material quantity'), '20.246912');
  await user.selectOptions(screen.getByLabelText('Material ownership'), 'supplier');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ partner_id: 2, purchase_order_id: 5, purchase_order_line_id: 6, qty: '10.123456', service_qty: '10', materials: [{ product_id: 3, qty: '20.246912', ownership: 'supplier' }] }));
});
it('posts supply with a stable idempotency key after a rejected retry', async () => {
  const keys: string[] = [], sent: any[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { keys.push(new Headers(init.headers).get('Idempotency-Key')!); sent.push(JSON.parse(String(init.body))); return answer({ error: { code: 'subcon_supply', message: 'Supply exceeds planned quantity' } }, 409); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Send materials' }));
  await user.selectOptions(screen.getByLabelText('Material line'), '7');
  await user.type(screen.getByLabelText('Quantity'), '1.123456');
  const save = within(screen.getByRole('dialog')).getByRole('button', { name: 'Send materials' });
  await user.click(save); await screen.findByText('Supply exceeds planned quantity'); await user.click(save);
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(keys[0]).toBe(keys[1]); expect(sent[0]).toMatchObject({ version: 3, material_id: 7, qty: '1.123456' });
});
it('returns unused materials against the original supply fact', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Return unused materials' }));
  await user.selectOptions(screen.getByLabelText('Original supply'), '11');
  await user.type(screen.getByLabelText('Quantity'), '1.000001'); await user.type(screen.getByLabelText('Reason'), 'Unused');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Return unused materials' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, send_id: 11, qty: '1.000001', reason: 'Unused' }));
});
it('receives into quarantine using the current purchase version and explicit exact consumption', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Receive subcontract output' }));
  const target = await screen.findByLabelText('To location');
  await user.selectOptions(target, '2');
  expect(within(target).queryByRole('option', { name: /INACTIVE|TRANSIT/ })).not.toBeInTheDocument();
  await user.type(screen.getByLabelText('Quantity'), '1.000001');
  await user.type(screen.getByLabelText('Consumption · RAW'), '2.000002');
  await user.type(screen.getByLabelText('Reason'), 'Accepted batch');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Receive subcontract output' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, purchase_version: 9, qty: '1.000001', to_location_id: 2, reason: 'Accepted batch', consumption: [{ material_id: 7, qty: '2.000002', lot_code: null }] }));
});
it('uses frozen purchase source version input when purchase read access is absent', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(permissions.filter(p => !['stock.read', 'purchase.read'].includes(p))) : respond(String(url))));
  wrap(); const user = userEvent.setup(); await user.click(await screen.findByRole('button', { name: 'Receive subcontract output' }));
  expect(screen.getByLabelText('To location')).toHaveValue(1);
  expect(screen.getByLabelText('Purchase version')).toBeRequired();
  expect(fetcher.mock.calls.some(([url]) => /stock\/locations|purchase\/orders/.test(String(url)))).toBe(false);
});
it('hides loss without sensitive authorization and receipt without purchase receipt access', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(permissions.filter(p => !['subcon.approve', 'purchase.receive'].includes(p))) : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'SC-8' });
  expect(screen.queryByRole('button', { name: 'Record material loss' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Receive subcontract output' })).not.toBeInTheDocument();
});
it('keeps read-only subcontracting free of execution controls', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(['subcon.read']) : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'SC-8' });
  for (const name of ['Send materials', 'Return unused materials', 'Record material loss', 'Receive subcontract output', 'Close subcontract']) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
});
it('imports real subcontract cost mappings without offering a manual source reversal', async () => {
  let sent: any;
  const cost = { id: 4, code: 'C-SUB', title: 'Processing costs', version: 2, base_currency: 'THB', lines: [{ key: 'raw', name: 'Materials', category: 'material', qty: '20', product_id: 3 }, { key: 'fee', name: 'Service', category: 'subcontract', qty: '10' }], facts: [{ id: 10, key: 'fee', source_key: 'subcon.receipt:1', kind: 'subcontract', qty: '4', amount: '12.49' }], snapshots: [], forecasts: [], actual_amount: '12.49', original_budget: null, approved_budget: null, unallocated_amount: '0' };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer({ ...session([...permissions, 'cost.read', 'cost.write']), apps: [{ id: 'cost', route: '/cost', group: 'finance', name: { en: 'Cost control' }, description: {}, icon: 'chart' }, ...session().apps] });
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(cost); }
    return answer(path.includes('/cost') ? cost : respond(path));
  });
  wrap('/cost/objects/4'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Import subcontract costs' }));
  await user.type(screen.getByLabelText('Subcontract task ID'), '8');
  await screen.findByText('SC-8 · Output');
  await user.selectOptions(screen.getByLabelText('Processing cost scope'), 'fee');
  await user.selectOptions(screen.getByLabelText('Material cost scope · RAW'), 'raw');
  await user.type(screen.getByLabelText('Reason'), 'Verified external processing cost');
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 2, task_id: 8, processing_key: 'fee', mappings: [{ material_id: 7, key: 'raw' }] }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await user.click(screen.getByRole('button', { name: 'Open' }));
  expect(within(screen.getByRole('dialog')).queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
});
it.each(['/subcon', '/subcon/tasks/8', '/subcon/unknown'])('does not fetch unauthorized subcontract data: %s', async route => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session([], false) : {}));
  wrap(route); await screen.findByText('This app is unavailable or outside your access');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/subcon'))).toBe(false);
});
