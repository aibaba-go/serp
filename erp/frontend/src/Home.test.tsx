import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Home, Analytics } from './Home';
import { LocaleProvider } from './i18n';

const metric = { key: 'stock.low_stock', label: { en: 'Below minimum stock' }, value: '3', unit: 'products', module: 'STOCK', theme: 'inventory', source: 'Stock balances', cutoff: '2026-12-11T10:00:00Z', completeness: 'partial', drilldown: '/stock', note: { en: 'Undated sources excluded' }, scope: 'all' };
function wrap(child: React.ReactNode, route = '/analytics') { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><LocaleProvider initialLanguage="en">{child}</LocaleProvider></MemoryRouter></QueryClientProvider>); }
const activity = {
  cutoff: '2026-12-22T10:00:00Z', scope: 'all', summary: { products: 1, revisions: 2, published: 1, pending: 0, published_in_period: 1 },
  period: { start_date: '2026-11-22', end_date: '2026-12-22', timezone: 'Asia/Bangkok' },
  revisions: { total: 2, items: [{ id: 1, bom_id: 1, code: 'BOM-1', product_name: 'Assembly', revision: 1, status: 'published' }, { id: 2, bom_id: 1, code: 'BOM-1', product_name: 'Assembly', revision: 2, status: 'draft' }] },
  selected: { id: 1, bom_id: 1, code: 'BOM-1', product_name: 'Assembly', revision: 1, status: 'published' },
  simulation: { cost_total: '40', currency: 'CNY', completeness: 'complete', cost_basis: 'published_standard_cost_snapshot', inventory_state: 'available', structure: [], materials: [{ product_id: 3, code: 'RAW-1', name: 'Material', qty: '20', uom_code: 'kg', unit_cost: '2', cost: '40', available: '5', reference_gap: '15' }] },
  comparison: null, production: { state: 'available', open_count: 1, total: 1, items: [{ id: 8, number: 'MO-8', bom_revision_id: 1, revision: 1, qty: '10', completed_qty: '0', status: 'draft', bom_access: true }] },
  activities: { total: 1, items: [{ id: 9, at: '2026-12-22T10:00:00Z', module: 'BOM', action: 'revision.publish', entity_id: '1', route: '/bom/revisions/1' }] },
  mrp: { state: 'not_calculated', risk_materials: null, run_id: null, cutoff: null, total: 0, items: [] },
};
function activityFetch(value = activity) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async url => new Response(JSON.stringify(String(url).includes('/bom/activity') ? value : { items: [{ id: 'bom' }], metrics: [] })));
}
it('opens the BOM topic with frozen costs, separate MRP status and locked production links', async () => {
  activityFetch();
  wrap(<Analytics permissions={['analytics.read', 'bom.read', 'field.cost', 'data.export']} />, '/analytics?theme=bom');
  expect(await screen.findByRole('heading', { name: 'BOM activity dashboard' })).toBeVisible();
  expect(await screen.findByText('RAW-1')).toBeVisible();
  expect(screen.getByText('No matching MRP batch')).toBeVisible();
  expect(screen.getByRole('link', { name: 'MO-8' })).toHaveAttribute('href', '/mfg/orders/8');
  expect(screen.getByRole('button', { name: 'Export' })).toBeVisible();
  expect(screen.getByText('CNY')).toBeVisible();
  expect(screen.queryByText('unavailable')).not.toBeInTheDocument();
});
it('applies exact decimal simulation and period filters without a write request', async () => {
  const fetcher = activityFetch();
  wrap(<Analytics permissions={['analytics.read', 'bom.read']} />, '/analytics?theme=bom');
  await screen.findByText('RAW-1');
  const user = userEvent.setup();
  await user.clear(screen.getByLabelText('Output quantity'));
  await user.type(screen.getByLabelText('Output quantity'), '123.456789');
  await user.click(screen.getByRole('button', { name: 'Apply filters' }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes('qty=123.456789'))).toBe(true));
  expect(fetcher.mock.calls.every(([, init]) => !init?.method || init.method === 'GET')).toBe(true);
});
it('offers only active usable internal stock locations and applies the selected reference', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => new Response(JSON.stringify(
    String(url).includes('/stock/locations') ? { items: [
      { id: 1, code: 'MAIN', name: 'Main', kind: 'internal', active: true, usable: true },
      { id: 2, code: 'INACTIVE', name: 'Inactive', kind: 'internal', active: false, usable: true },
      { id: 3, code: 'QUARANTINE', name: 'Quarantine', kind: 'internal', active: true, usable: false },
      { id: 4, code: 'SUPPLIER', name: 'Supplier', kind: 'supplier', active: true, usable: true },
    ] } : String(url).includes('/bom/activity') ? activity : { items: [{ id: 'bom' }], metrics: [] }
  )));
  wrap(<Analytics permissions={['analytics.read', 'bom.read', 'stock.read']} />, '/analytics?theme=bom');
  expect(await screen.findByRole('option', { name: 'MAIN · Main' })).toBeVisible();
  expect(screen.queryByRole('option', { name: /INACTIVE|QUARANTINE|SUPPLIER/ })).not.toBeInTheDocument();
  const user = userEvent.setup();
  await user.selectOptions(screen.getByLabelText('Location'), '1');
  await user.click(screen.getByRole('button', { name: 'Apply filters' }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes('/bom/activity?') && String(url).includes('location_id=1'))).toBe(true));
  expect(screen.getByRole('columnheader', { name: 'Reference gap' })).toBeVisible();
});
it('hides unauthorized costs and export without inventing zero shortages', async () => {
  activityFetch({ ...activity, simulation: { ...activity.simulation, cost_total: null as any, completeness: 'restricted' }, mrp: { ...activity.mrp, state: 'stale', run_id: 12 as any } });
  wrap(<Analytics permissions={['analytics.read', 'bom.read']} />, '/analytics?theme=bom');
  expect(await screen.findByText('MRP inputs changed; recalculate')).toBeVisible();
  expect(screen.queryByText('CNY')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Export' })).not.toBeInTheDocument();
  expect(screen.queryByRole('columnheader', { name: 'Unit cost' })).not.toBeInTheDocument();
});
it('shows an empty BOM dashboard without issuing simulation for invented revisions', async () => {
  activityFetch({ ...activity, selected: null as any, simulation: null as any, revisions: { total: 0, items: [] } });
  wrap(<Analytics permissions={['analytics.read', 'bom.read']} />, '/analytics?theme=bom');
  expect(await screen.findByText('Select a published revision to simulate')).toBeVisible();
});
it('shows financial metric provenance and incomplete-data warnings', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ metrics: [metric], cutoff: metric.cutoff, consistency: 'repeatable_read' })));
  wrap(<Analytics permissions={['analytics.read']} />);
  expect(await screen.findByText('Below minimum stock')).toBeVisible();
  expect(screen.getByText('Stock balances')).toBeVisible();
  expect(screen.getByText('Undated sources excluded')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Export' })).not.toBeInTheDocument();
});
it('does not fetch analytics for accounts without analytics permission', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"items":[]}'));
  wrap(<Home me={{ user: { id: 1, login: 'operator', name: 'Operator', language: 'en', theme: 'light', roles: [], must_change_password: false }, apps: [], permissions: [], scopes: {}, settings: {}, modules: [] }} />);
  expect(screen.getByText('Your business apps')).toBeVisible();
  expect(fetcher.mock.calls.every(([url]) => !String(url).includes('/analytics/'))).toBe(true);
});
