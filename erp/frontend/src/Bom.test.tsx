import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const doc = { id: 1, bom_id: 1, code: 'TECH-1', product_id: 2, product_name: 'Assembly', product: { uom_id: 3, uom_code: 'pcs' }, revision: 1, version: 2, base_qty: '100', uom_id: 3, status: 'draft', lines: [{ key: 'stable-line', product_id: 4, qty: '20', code: 'MAT', name: 'Material', uom_code: 'kg', loss_type: 'none', loss_rate: '0', fixed_qty: '0' }] };
const permissions = ['bom.read', 'bom.write', 'bom.publish', 'master.read'];
function wrap(route = '/bom') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>);
  return client;
}
function session(perms = permissions) {
  return { user: { id: 3, name: 'Engineer', language: 'en', theme: 'light', must_change_password: false, roles: [] }, apps: [{ id: 'bom', route: '/bom', group: 'manufacturing', name: { en: 'Bill of materials' }, description: {}, icon: 'layers' }], modules: [], permissions: perms, scopes: {}, settings: {} };
}
function answer(value: unknown) { return new Response(JSON.stringify(value)); }
it('opens an authorized BOM plugin and creates exact component quantities', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return answer(doc); }
    if (path.includes('/master/products')) return answer({ items: [{ id: 2, code: 'TOP', name: 'Assembly', kind: 'finished', uom_id: 3, uom_code: 'pcs' }, { id: 4, code: 'MAT', name: 'Material', kind: 'raw', uom_id: 5, uom_code: 'kg' }], total: 2 });
    if (path.includes('/master/uoms')) return answer({ uoms: [{ id: 3, code: 'pcs', name: { en: 'Piece' } }] });
    if (path.endsWith('/bom/revisions/1')) return answer(doc);
    return answer({ items: [], total: 0 });
  });
  wrap();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('BOM code'), 'TECH-1');
  await user.selectOptions(screen.getByLabelText('Output product'), '2');
  await user.clear(screen.getByLabelText('Base output quantity'));
  await user.type(screen.getByLabelText('Base output quantity'), '100');
  await user.selectOptions(screen.getByLabelText('Component'), '4');
  await user.type(screen.getByLabelText('Net component quantity'), '20.123456');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ code: 'TECH-1', product_id: 2, base_qty: '100', uom_id: 3, lines: [{ product_id: 4, qty: '20.123456' }] }));
  expect(typeof sent.lines[0].key).toBe('string');
  expect(await screen.findByRole('heading', { name: 'TECH-1 · R1' })).toBeVisible();
});
it('preserves stable component identity while refreshing the current draft version', async () => {
  let sent: any;
  let saved = false;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); saved = true; return answer({ ...doc, version: 3 }); }
    if (path.endsWith('/bom/revisions/1')) return answer({ ...doc, version: saved ? 3 : 2 });
    if (path.includes('/master/products')) return answer({ items: [{ id: 2, code: 'TOP', name: 'Assembly', kind: 'finished', uom_id: 3 }, { id: 4, code: 'MAT', name: 'Material', kind: 'raw' }] });
    if (path.includes('/master/uoms')) return answer({ uoms: [{ id: 3, code: 'pcs', name: { en: 'Piece' } }] });
    return answer({ items: [], total: 0 });
  });
  wrap('/bom/revisions/1');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  await user.clear(screen.getByLabelText('Net component quantity'));
  await user.type(screen.getByLabelText('Net component quantity'), '21');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 2, lines: [{ key: 'stable-line', qty: '21' }] }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(screen.getByRole('button', { name: 'Submit for approval' })).toBeEnabled();
});
it('shows immutable published structure and never requests masked costs', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session(['bom.read']));
    if (path.endsWith('/bom/revisions/1')) return answer({ ...doc, status: 'published' });
    if (path.includes('/expand')) return answer({ leaves: [{ product_id: 4, code: 'MAT', name: 'Material', qty: '20', uom_code: 'kg', unit_cost: null, cost: null, masked: ['unit_cost', 'cost'] }], structure: [], cost_total: null, completeness: 'restricted', batches: 1 });
    return answer({ items: [], total: 0 });
  });
  wrap('/bom/revisions/1');
  await screen.findByRole('heading', { name: 'TECH-1 · R1' });
  expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Retire revision' })).not.toBeInTheDocument();
  expect(await screen.findByRole('heading', { name: 'Raw material explosion' })).toBeVisible();
  expect(screen.queryByText('Standard-cost estimate')).not.toBeInTheDocument();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/master/products'))).toBe(false);
});
it('keeps published cost unknown rather than showing a zero estimate', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session([...permissions, 'field.cost']));
    if (path.endsWith('/bom/revisions/1')) return answer({ ...doc, status: 'published' });
    if (path.includes('/expand')) return answer({ leaves: [], structure: [], cost_total: null, completeness: 'missing', batches: 1 });
    return answer({ items: [], total: 0 });
  });
  wrap('/bom/revisions/1');
  expect(await screen.findByText('Cost data incomplete')).toBeVisible();
  const estimate = screen.getByRole('region', { name: 'Standard-cost estimate' });
  expect(within(estimate).getByText('Unknown')).toBeVisible();
});
it('does not overwrite an unseen concurrent edit after background refresh', async () => {
  let sent: any;
  let version = 2;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/auth/me')) return answer(session());
    if (init?.method === 'PUT') {
      sent = JSON.parse(String(init.body));
      return new Response('{"error":{"code":"version_conflict","message":"Concurrent edit"}}', { status: 409 });
    }
    if (path.endsWith('/bom/revisions/1')) return answer({ ...doc, version });
    if (path.includes('/master/uoms')) return answer({ uoms: [{ id: 3, code: 'pcs', name: 'Piece' }] });
    return answer({ items: [], total: 0 });
  });
  const client = wrap('/bom/revisions/1');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  await user.clear(screen.getByLabelText('Net component quantity'));
  await user.type(screen.getByLabelText('Net component quantity'), '21');
  version = 3;
  await act(async () => { await client.refetchQueries({ queryKey: ['/bom', 'revision', '1'] }); });
  await waitFor(() => expect(screen.getByText('Version: 3')).toBeVisible());
  await user.click(screen.getByRole('button', { name: 'Save' }));
  expect(await screen.findByText('Concurrent edit')).toBeVisible();
  expect(sent.version).toBe(2);
  expect(screen.getByRole('dialog')).toBeVisible();
});

it('does not fetch a BOM when the plugin is outside server-authorized applications', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => answer({ ...session(), apps: [] }));
  wrap('/bom/revisions/1');
  expect(await screen.findByText('This app is unavailable or outside your access')).toBeVisible();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/bom'))).toBe(false);
});
