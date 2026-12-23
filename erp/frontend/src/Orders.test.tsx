import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Orders } from './Orders';
import { LocaleProvider } from './i18n';
function wrap(side: 'sales' | 'purchase', permissions: string[], route: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><LocaleProvider initialLanguage="en"><Orders side={side} permissions={permissions} /></LocaleProvider></MemoryRouter></QueryClientProvider>);
}
it.each(['sales', 'purchase'] as const)('creates %s with exact line prices and typed reference IDs', async side => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1,"number":"TEST-1","status":"draft","version":1,"lines":[]}'); }
    if (String(url).includes('/partners')) return new Response('{"items":[{"id":2,"name":"Partner","currency_code":"THB"}]}');
    if (String(url).includes('/products')) return new Response('{"items":[{"id":3,"name":"Material","code":"MAT-1"}]}');
    if (String(url).includes('/currencies')) return new Response('[{"code":"THB","name":{"en":"Thai baht"},"active":true}]');
    if (String(url).includes('/taxes')) return new Response('[]');
    return new Response('{"items":[],"total":0}');
  });
  wrap(side, [side === 'sales' ? 'trade.write' : 'purchase.write', side === 'sales' ? 'field.sales_price' : 'field.quote'], `/${side}`);
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.selectOptions(screen.getByLabelText('Partner'), '2');
  await user.selectOptions(screen.getByLabelText('Currency'), 'THB');
  await user.selectOptions(screen.getByLabelText('Item'), '3');
  await user.type(screen.getByLabelText('Quantity'), '2.125');
  await user.type(screen.getByLabelText('Unit price'), '0.333333');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ partner_id: 2, currency_code: 'THB', lines: [{ product_id: 3, qty: '2.125', unit_price: '0.333333' }] }));
  expect(sent.lines[0]).not.toHaveProperty('product_name');
});
it('hides price-editing actions from readers without sensitive price access', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"items":[],"total":0}'));
  wrap('sales', ['trade.write'], '/sales');
  expect(screen.queryByRole('button', { name: 'Create' })).not.toBeInTheDocument();
});
it('posts a receipt from selected order lines with the current order version', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{}'); }
    if (String(url).includes('/locations')) return new Response('{"items":[{"id":5,"name":"Main bin","code":"BIN","active":true,"kind":"internal"}]}');
    if (String(url).endsWith('/orders/8')) return new Response('{"id":8,"number":"PO-8","version":4,"status":"confirmed","currency_code":"THB","lines":[{"id":9,"product_id":3,"product_name":"Material","product_code":"MAT-1","qty":"10","received_qty":"0","open_qty":"10"}]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap('purchase', ['purchase.read', 'purchase.receive'], '/purchase/8');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Receive' }));
  await user.selectOptions(screen.getByLabelText('Location'), '5');
  await user.type(screen.getByLabelText('Quantity'), '2.5');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ version: 4, location_id: 5, lines: [{ order_line_id: 9, qty: '2.5' }] }));
});
it('requires an audit reason before cancelling a draft order', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{}'); }
    if (String(url).endsWith('/sales/7')) return new Response('{"id":7,"number":"SO-7","version":6,"kind":"order","status":"draft","lines":[]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap('sales', ['trade.read', 'trade.write'], '/sales/7');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Cancel' }));
  expect(screen.getByLabelText('Reason')).toBeRequired();
  await user.type(screen.getByLabelText('Reason'), 'Duplicate request');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ version: 6, reason: 'Duplicate request' }));
});
