import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Stock } from './Stock';
import { LocaleProvider } from './i18n';
function wrap(permissions: string[], route = '/stock') {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><LocaleProvider initialLanguage="en"><Stock permissions={permissions} /></LocaleProvider></MemoryRouter></QueryClientProvider>);
}
it('creates an internal transfer with exact quantity and no unauthorized unit cost', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1,"number":"TR-1","status":"draft","lines":[]}'); }
    if (String(url).includes('/locations')) return new Response('{"items":[{"id":2,"code":"A","name":"Bin A","kind":"internal","active":true},{"id":3,"code":"B","name":"Bin B","kind":"internal","active":true}]}');
    if (String(url).includes('/products')) return new Response('{"items":[{"id":4,"code":"MAT","name":"Material"}]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap(['stock.read', 'stock.write']);
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Transfers' }));
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.selectOptions(screen.getByLabelText('From location'), '2');
  await user.selectOptions(screen.getByLabelText('To location'), '3');
  await user.selectOptions(screen.getByLabelText('Item'), '4');
  await user.type(screen.getByLabelText('Quantity'), '1.333333');
  expect(screen.queryByLabelText('Unit cost')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ kind: 'internal', from_location_id: 2, to_location_id: 3, lines: [{ product_id: 4, qty: '1.333333' }] }));
  expect(sent.lines[0]).not.toHaveProperty('unit_cost');
});
it('does not query company valuations without cost permission', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"items":[],"total":0}'));
  wrap(['stock.read']);
  expect(screen.queryByRole('button', { name: 'Valuation' })).not.toBeInTheDocument();
  await screen.findByText('No records');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/valuations'))).toBe(false);
});
it('does not offer opening-stock posting without cost permission', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"id":7,"number":"ST-7","kind":"opening","status":"draft","version":2,"lines":[]}'));
  wrap(['stock.read', 'stock.write', 'stock.approve'], '/stock/transfers/7');
  await screen.findByText('ST-7', { selector: 'h1' });
  expect(screen.queryByRole('button', { name: 'Post' })).not.toBeInTheDocument();
});
it('saves counted zero as an exact value using the current count version', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return new Response('{"id":5,"number":"CNT-5","status":"draft","version":3,"lines":[]}'); }
    if (String(url).endsWith('/counts/5')) return new Response('{"id":5,"number":"CNT-5","status":"draft","version":2,"lines":[{"id":9,"product_id":4,"code":"MAT","name":"Material","counted_qty":null,"system_qty":"3"}]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap(['stock.read', 'stock.write'], '/stock/counts/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  await user.type(screen.getByLabelText('Counted quantity'), '0');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 2, lines: [{ id: 9, counted_qty: '0' }] }));
});
it('keeps the count editor pending until the refreshed version can be submitted', async () => {
  let saved = false;
  let refreshing = false;
  let submitted: any;
  let release!: () => void;
  const refreshed = new Promise<void>(resolve => { release = resolve; });
  const doc = { id: 5, number: 'CNT-5', status: 'draft', version: 2, lines: [{ id: 9, product_id: 4, code: 'MAT', name: 'Material', counted_qty: null, system_qty: '3' }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { saved = true; return new Response(JSON.stringify({ ...doc, version: 3 })); }
    if (init?.method === 'POST') { submitted = JSON.parse(String(init.body)); return new Response(JSON.stringify({ ...doc, version: 4, status: 'pending' })); }
    if (String(url).endsWith('/counts/5')) {
      if (saved) { refreshing = true; await refreshed; }
      return new Response(JSON.stringify({ ...doc, version: saved ? 3 : 2 }));
    }
    return new Response('{"items":[],"total":0}');
  });
  wrap(['stock.read', 'stock.write'], '/stock/counts/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Edit' }));
  await user.type(screen.getByLabelText('Counted quantity'), '0');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(refreshing).toBe(true));
  try {
    expect(screen.queryByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  } finally { release(); }
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await user.click(screen.getByRole('button', { name: 'Submit for approval' }));
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(submitted).toEqual({ version: 3 }));
});
