import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['project.read', 'project.write', 'project.approve', 'field.cost'];
const project = { id: 4, code: 'PRJ-4', title: 'Building project', status: 'active', version: 3, boq_revision_id: 2, contract_id: 3,
  contract: { number: 'CTR-3', partner_name: 'Customer', currency_code: 'THB', terms: 'Agreed retention' },
  tasks: [{ key: 'work', name: 'Concrete', qty: '8.123456', unit_price: '100.123456', uom: { code: 'pcs' } }],
  progress: { work: { contracted_qty: '8.123456', recognized_qty: '2', remaining_qty: '6.123456' } } };
const measurement = { id: 5, number: 'MSR-5', project_id: 4, status: 'pending', version: 2, period: '2026-12', location: 'Site', reason: 'Measured on site',
  lines: [{ key: 'work', name: 'Concrete', declared_qty: '3.123456', recognized_qty: null, disputed_qty: null, unit_price: '100.123456' }],
  gross_work_amount: null, retention_amount: null, advance_recovery_amount: null, deduction_amount: '5', payable_amount: null };
function answer(value: unknown) { return new Response(JSON.stringify(value), { status: 200 }); }
function session(installed = true, granted = permissions) { return { user: { id: 3, name: 'Engineer', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'project', route: '/project', group: 'operations', name: { en: 'Engineering projects' }, description: {}, icon: 'briefcase' }] : [], modules: [], permissions: granted, scopes: {}, settings: {} }; }
function respond(url: string) { return url.endsWith('/auth/me') ? session() : url.includes('/project/measurements/5') ? measurement : url.includes('/measurements') ? { items: [measurement], total: 1 } : url.includes('/project/projects/4') ? project : { items: [project], total: 1 }; }
function wrap(route = '/project/projects/4') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }

it('shows contracted recognized and remaining quantities without inventing settlement payments', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(respond(String(url))));
  wrap();
  expect(await screen.findByRole('heading', { name: 'PRJ-4' })).toBeVisible();
  expect(screen.getByText('Contracted quantity')).toBeVisible();
  expect(screen.getByText('Recognized quantity')).toBeVisible();
  expect(screen.getByText('Remaining quantity')).toBeVisible();
  expect(screen.getAllByText('8.123456').length).toBeGreaterThan(0);
  expect(screen.queryByRole('button', { name: 'Register payment' })).not.toBeInTheDocument();
});
it.each(['incremental', 'cumulative'])('creates exact %s declarations and explicit deductions with an audit reason', async mode => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(measurement); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Declare measured work' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.selectOptions(drawer.getByLabelText('Declaration mode'), mode);
  await user.type(drawer.getByLabelText('Period'), '2026-12');
  await user.type(drawer.getByLabelText('Site location'), 'Site');
  await user.type(drawer.getByLabelText('Reason'), 'Site evidence');
  await user.clear(drawer.getByLabelText('Deduction amount'));
  await user.type(drawer.getByLabelText('Deduction amount'), '5.1234');
  await user.selectOptions(drawer.getByLabelText('Contracted task'), 'work');
  await user.clear(drawer.getByLabelText('Declared quantity'));
  await user.type(drawer.getByLabelText('Declared quantity'), '3.123456');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ period: '2026-12', reason: 'Site evidence', deduction_amount: '5.1234', lines: [{ key: 'work', declared_qty: '3.123456', mode }] }));
  expect(sent.lines[0]).not.toHaveProperty('unit_price');
});
it('displays the server-normalized increment and frozen cumulative declaration basis', async () => {
  const cumulative = { ...measurement, lines: [{ ...measurement.lines[0], mode: 'cumulative', declared_input_qty: '10.000001', prior_recognized_qty: '6.000001', declared_qty: '4' }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).includes('/project/measurements/5') ? cumulative : respond(String(url))));
  wrap('/project/measurements/5');
  await screen.findByRole('heading', { name: 'MSR-5' });
  expect(screen.getByRole('columnheader', { name: 'Original declared input' })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: 'Previously recognized at declaration' })).toBeVisible();
  expect(screen.getByRole('cell', { name: '10.000001' })).toBeVisible();
  expect(screen.getByRole('cell', { name: '6.000001' })).toBeVisible();
  expect(screen.getByRole('cell', { name: '4' })).toBeVisible();
});
it('recognizes pending work with its displayed version and exact reviewed quantities', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ ...measurement, status: 'approved' }); }
    return answer(respond(String(url)));
  });
  wrap('/project/measurements/5'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Recognize measured work' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.type(drawer.getByLabelText('Reason'), 'Independent site review');
  await user.clear(drawer.getByLabelText('Recognized quantity'));
  await user.type(drawer.getByLabelText('Recognized quantity'), '2.123456');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ version: 2, reason: 'Independent site review', lines: [{ key: 'work', recognized_qty: '2.123456' }] }));
});
it('hides declaration and recognition writes for a read-only project account', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(true, ['project.read']) : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'PRJ-4' });
  expect(screen.queryByRole('button', { name: 'Declare measured work' })).not.toBeInTheDocument();
});
it.each([['zh', '项目材料需求', '合同任务'], ['en', 'Project material demand', 'Contracted task'], ['th', 'ความต้องการวัสดุโครงการ', 'งานตามสัญญา']])('shows frozen material demand separately from recognized work in %s', async (language, title, taskHeading) => {
  const mapped = { ...project, tasks: [{ ...project.tasks[0], materials: [{ key: 'raw', product: { code: 'RAW', name: 'Raw', uom_code: 'kg' }, location_id: 1, qty: '200.123456', due_date: '2027-01-15', business_key: 'original-1' }] }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? { ...session(), user: { ...session().user, language } } : String(url).includes('/project/projects/4') ? mapped : respond(String(url))));
  wrap();
  expect(await screen.findByRole('heading', { name: title })).toBeVisible();
  expect(screen.getByRole('columnheader', { name: taskHeading })).toBeVisible();
  expect(screen.getByRole('cell', { name: '200.123456' })).toBeVisible();
  expect(screen.getByRole('cell', { name: 'original-1' })).toBeVisible();
});
it('saves exact project material mappings without substituting recognized work quantities', async () => {
  let sent: any;
  const draft = { ...project, status: 'draft', scope: { lines: [{ key: 'work', kind: 'item', name: 'Concrete' }] } };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/auth/me')) return answer(session(true, [...permissions, 'master.read', 'stock.read']));
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return answer(draft); }
    if (String(url).includes('/master/products')) return answer({ items: [{ id: 9, code: 'RAW', name: 'Raw', kind: 'raw' }], total: 1 });
    if (String(url).includes('/stock/locations')) return answer({ items: [{ id: 1, code: 'MAIN', name: 'Main', active: true, usable: true, kind: 'internal' }] });
    return answer(String(url).includes('/project/projects/4') ? draft : respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.click(drawer.getByRole('button', { name: 'Add project material' }));
  await user.type(drawer.getByLabelText('Material identity'), 'raw');
  await user.selectOptions(drawer.getByLabelText('Material product'), '9');
  await user.selectOptions(drawer.getByLabelText('Material location'), '1');
  await user.type(drawer.getByLabelText('Planned material quantity'), '200.123456');
  await user.type(drawer.getByLabelText('Required date'), '2027-01-15');
  await user.type(drawer.getByLabelText('Business identity'), 'original-1');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, tasks: [{ key: 'work', qty: '8.123456', materials: [{ key: 'raw', product_id: 9, location_id: 1, qty: '200.123456', due_date: '2027-01-15', business_key: 'original-1' }] }] }));
  expect(sent.tasks[0].materials[0]).not.toHaveProperty('recognized_qty');
});
it('preserves mapped materials when editing without reference-data read permissions', async () => {
  let sent: any;
  const material = { key: 'saved', product_id: 9, product: { code: 'RAW', name: 'Raw', unit_cost: '999' }, location_id: 1, qty: '200.123456', due_date: '2027-01-15', business_key: null };
  const draft = { ...project, status: 'draft', scope: { lines: [{ key: 'work', kind: 'item', name: 'Concrete' }] }, tasks: [{ ...project.tasks[0], materials: [material] }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return answer(draft); }
    return answer(String(url).includes('/project/projects/4') ? draft : respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent.tasks[0].materials).toEqual([{ key: 'saved', product_id: 9, location_id: 1, qty: '200.123456', due_date: '2027-01-15', business_key: null }]));
});
it('never fetches an uninstalled engineering plugin', async () => {
  const calls: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { calls.push(String(url)); return answer(session(false)); });
  wrap(); await screen.findByText('This app is unavailable or outside your access');
  expect(calls.filter(url => url.includes('/project'))).toEqual([]);
});
