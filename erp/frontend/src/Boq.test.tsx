import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['boq.read', 'boq.write', 'boq.approve', 'field.cost'];
const doc = { id: 4, boq_id: 2, code: 'BOQ-4', title: 'Building scope', project_ref: 'SITE-1', direction: 'expense', currency_code: 'THB', tax_basis: 'exclusive', status: 'draft', revision: 2, version: 3, original_revision_id: 1, effective_revision_id: 1, source_revision_id: 1, note: null,
  lines: [{ key: 'work', kind: 'item', parent_key: null, name: 'Concrete', spec: null, uom_id: 1, uom: { code: 'pcs' }, qty: '10.123456', budget_unit_price: '2.123456', contract_unit_price: null, estimate_unit_price: '1' }],
  summary: { budget_amount: '21.496713', contract_amount: null, estimate_amount: '10.123456', quantities_by_uom: { 1: '10.123456' }, groups: {} } };
function answer(value: unknown) { return new Response(JSON.stringify(value), { status: 200 }); }
function session(installed = true, granted = permissions) { return { user: { id: 3, name: 'Engineer', language: 'en', theme: 'light', must_change_password: false, roles: ['sysadmin'] }, apps: installed ? [{ id: 'boq', route: '/boq', group: 'operations', name: { en: 'BOQ scope' }, description: {}, icon: 'list' }] : [], modules: [], permissions: granted, scopes: {}, settings: {} }; }
function wrap(route = '/boq/revisions/4') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }
function respond(url: string) { return url.endsWith('/auth/me') ? session() : url.includes('/master/uoms') ? { uoms: [{ id: 1, code: 'pcs', name: { en: 'Pieces' } }] } : url.includes('/boq/revisions/4') ? doc : { items: [doc], total: 1 }; }

it('keeps original and effective revisions and three financial bases separate', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(respond(String(url))));
  wrap();
  expect(await screen.findByRole('heading', { name: 'BOQ-4' })).toBeVisible();
  expect(screen.getByText('Original revision')).toBeVisible();
  expect(screen.getByText('Effective revision')).toBeVisible();
  expect(screen.getAllByText('Budget amount')[0]).toBeVisible();
  expect(screen.getAllByText('Contract amount')[0]).toBeVisible();
  expect(screen.getAllByText('Estimate amount')[0]).toBeVisible();
  expect(screen.getAllByText('10.123456').length).toBeGreaterThan(0);
  expect(screen.queryByText('Profit')).not.toBeInTheDocument();
});
it('edits stable BOQ lines without rounding decimal prices or posting unit metadata', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.clear(drawer.getByLabelText('Quantity'));
  await user.type(drawer.getByLabelText('Quantity'), '12.123456');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, lines: [{ key: 'work', qty: '12.123456', budget_unit_price: '2.123456', contract_unit_price: null }] }));
  expect(sent.lines[0]).not.toHaveProperty('uom');
});
it('keeps focus while entering a new stable line identity', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return answer(doc); }
    return answer(respond(String(url)));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  const drawer = within(screen.getByRole('dialog'));
  const identity = drawer.getByLabelText('Line identity');
  await user.clear(identity);
  await user.type(identity, 'new-work');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent?.lines[0].key).toBe('new-work'));
});
it('translates revision differences in the Chinese workbench', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    const path = String(url);
    if (path.endsWith('/auth/me')) { const identity = session(); identity.user.language = 'zh'; return answer(identity); }
    if (path.includes('/compare?')) return answer({ lines: [{ key: 'work', change: 'changed', before: { qty: '10' }, after: { qty: '12' } }] });
    return answer(respond(path));
  });
  wrap(); const user = userEvent.setup();
  await screen.findByRole('heading', { name: 'BOQ-4' });
  expect(screen.queryAllByText('不含税').length).toBeGreaterThan(0);
  await user.click(await screen.findByRole('button', { name: '与原始基准比较' }));
  expect(await screen.findByRole('cell', { name: '已变更' })).toBeVisible();
});
it('hides write actions for read-only BOQ accounts', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(true, ['boq.read']) : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'BOQ-4' });
  expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument();
});
it('does not fetch an uninstalled BOQ workbench', async () => {
  const requests: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { requests.push(String(url)); return answer(session(false)); });
  wrap(); await screen.findByText('This app is unavailable or outside your access');
  expect(requests.filter(url => url.includes('/boq'))).toEqual([]);
});
