import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['quality.read', 'quality.write', 'quality.approve', 'quality.concession'];
const standard = { id: 2, code: 'WIDTH', name: 'Width limits', status: 'published', version: 2, checks: [{ key: 'width', name: 'Width', minimum: '1.000001', maximum: '2.000001' }] };
const inspection = { id: 3, number: 'QI-3', standard_id: 2, standard, source_move_id: 4, source: {}, product_id: 1, product: { name: 'Bolt' }, qty: '5', remaining_qty: '5', result: 'fail', status: 'approved', version: 3, reason: 'Measured width', checks: [{ ...standard.checks[0], value: '0.9', passed: false }] };
function answer(value: unknown) { return new Response(JSON.stringify(value), { status: 200 }); }
function session(installed = true, granted = permissions) { return { user: { id: 1, name: 'Inspector', language: 'en', theme: 'light', roles: ['sysadmin'] }, apps: installed ? [{ id: 'quality', route: '/quality', group: 'operations', name: { en: 'Quality management' }, description: {}, icon: 'shield' }] : [], permissions: granted, scopes: {}, settings: {}, modules: [] }; }
function respond(url: string) { return url.endsWith('/auth/me') ? session() : url.includes('/dispositions') ? { items: [] } : url.includes('/quality/inspections/3') ? inspection : url.includes('/quality/standards') ? { items: [standard], total: 1 } : { items: [inspection], total: 1 }; }
function wrap(route = '/quality/inspections/3') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }

it('preserves exact failed evidence and separates concessions from passing inspection', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'QI-3' });
  expect(screen.getByRole('cell', { name: '0.9' })).toBeVisible();
  expect(screen.getByRole('cell', { name: '1.000001' })).toBeVisible();
  const evidence = within(screen.getByRole('heading', { name: 'Frozen inspection evidence' }).closest('section')!);
  expect(evidence.getByRole('columnheader', { name: 'Measured value' })).toBeVisible();
  expect(evidence.getByRole('cell', { name: 'Fail' })).toBeVisible();
  expect(evidence.queryByText('Inactive')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Create disposition' })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Approve inspection' })).not.toBeInTheDocument();
});
it.each([['zh', '测量值', '不合格'], ['th', 'ค่าที่วัดได้', 'ไม่ผ่าน']])('uses unambiguous quality outcomes in %s', async (language, heading, outcome) => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    if (String(url).endsWith('/auth/me')) { const result = session(); result.user.language = language; return answer(result); }
    return answer(respond(String(url)));
  });
  wrap(); await screen.findByRole('heading', { name: 'QI-3' });
  expect(screen.getByRole('columnheader', { name: heading })).toBeVisible();
  expect(screen.getAllByRole('cell', { name: outcome })).toHaveLength(2);
});
it('labels a passing check as Pass rather than Active', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).includes('/quality/inspections/3') && !String(url).includes('/dispositions')
    ? { ...inspection, result: 'pass', checks: [{ ...inspection.checks[0], passed: true }] } : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'QI-3' });
  const evidence = within(screen.getByRole('heading', { name: 'Frozen inspection evidence' }).closest('section')!);
  expect(evidence.getByRole('cell', { name: 'Pass' })).toBeVisible();
  expect(evidence.queryByText('Active')).not.toBeInTheDocument();
});
it('submits exact sample strings against a published standard without inventing inventory', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => { if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(inspection); } return answer(respond(String(url))); });
  wrap('/quality'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Record inspection' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.selectOptions(drawer.getByLabelText('Inspection standard'), '2');
  await user.type(drawer.getByLabelText('Stock movement ID'), '4');
  await user.clear(drawer.getByLabelText('Quantity')); await user.type(drawer.getByLabelText('Quantity'), '3.123456');
  await user.type(drawer.getByLabelText('Width'), '1.123456');
  await user.type(drawer.getByLabelText('Reason'), 'Micrometer sample evidence');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ standard_id: 2, source_move_id: 4, qty: '3.123456', samples: [{ key: 'width', value: '1.123456' }], reason: 'Micrometer sample evidence' }));
});
it('creates a separate exact concession with an audit reason', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => { if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer({ id: 6, number: 'QD-6', inspection_id: 3, status: 'draft', version: 1 }); } return answer(respond(String(url))); });
  wrap(); const user = userEvent.setup(); await user.click(await screen.findByRole('button', { name: 'Create disposition' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.selectOptions(drawer.getByLabelText('Disposition kind'), 'concession');
  await user.clear(drawer.getByLabelText('Quantity')); await user.type(drawer.getByLabelText('Quantity'), '2.123456');
  await user.type(drawer.getByLabelText('Reason'), 'Customer authorized reduced width');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ kind: 'concession', qty: '2.123456', reason: 'Customer authorized reduced width' }));
});
it('hides concession writes without the sensitive permission', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(true, ['quality.read']) : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'QI-3' });
  expect(screen.queryByRole('button', { name: 'Create disposition' })).not.toBeInTheDocument();
});
it('never fetches an uninstalled quality plugin', async () => {
  const calls: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { calls.push(String(url)); return answer(session(false)); });
  wrap(); await screen.findByText('This app is unavailable or outside your access');
  expect(calls.filter(url => url.includes('/quality'))).toEqual([]);
});
