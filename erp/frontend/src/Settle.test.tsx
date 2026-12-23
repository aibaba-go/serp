import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Settle } from './Settle';
import { LocaleProvider } from './i18n';
function wrap(permissions = ['settle.read', 'settle.write', 'field.payment'], route = '/settle') {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><LocaleProvider initialLanguage="en"><Settle permissions={permissions} /></LocaleProvider></MemoryRouter></QueryClientProvider>);
}
it('registers a payment with an exact amount, numeric partner and audit reason', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1,"number":"PAY-1"}'); }
    if (String(url).includes('/master/partners')) return new Response('{"items":[{"id":10,"name":"Customer","is_customer":true,"active":true}]}');
    if (String(url).includes('/master/currencies')) return new Response('[{"code":"THB","name":{"en":"Thai baht"},"active":true}]');
    return new Response('{"items":[],"total":0}');
  });
  wrap();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Payments' }));
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.selectOptions(screen.getByLabelText('Partner'), '10');
  await user.selectOptions(screen.getByLabelText('Currency'), 'THB');
  await user.type(screen.getByLabelText('Amount'), '100.01');
  await user.type(screen.getByLabelText('Reference'), 'BANK-REF');
  await user.type(screen.getByLabelText('Payment date'), '2026-01-01');
  await user.type(screen.getByLabelText('Reason'), 'Bank receipt confirmed');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ side: 'AR', kind: 'payment', partner_id: 10, currency_code: 'THB', amount: '100.01', reference: 'BANK-REF', paid_date: '2026-01-01', reason: 'Bank receipt confirmed' }));
  expect(sent).not.toHaveProperty('refund_of_id');
});
it('claims only selected available source lines when creating a settlement', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":5,"number":"STL-5","lines":[]}'); }
    if (String(url).includes('/sources')) return new Response('{"items":[{"id":1,"number":"SRC-1","side":"AR","partner_id":10,"partner_name":"Customer","currency_code":"THB","lines":[{"id":13,"description":"Material","qty":"2","available":true},{"id":14,"description":"Claimed item","qty":"1","available":false}]}],"total":1}');
    return new Response('{"items":[],"total":0}');
  });
  wrap();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Settlements' }));
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.click(await screen.findByLabelText(/SRC-1.*Material/));
  expect(screen.getByLabelText(/SRC-1.*Claimed item/)).toBeDisabled();
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent.source_line_ids).toEqual([13]));
});
it('allocates compatible payments without sending a second credit resource', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1}'); }
    if (String(url).includes('/payments')) return new Response('{"items":[{"id":8,"number":"PAY-8","side":"AR","partner_id":10,"currency_code":"THB","kind":"payment","unallocated":"100"},{"id":9,"number":"WRONG-CURRENCY","side":"AR","partner_id":10,"currency_code":"USD","kind":"payment","unallocated":"100"}]}');
    if (String(url).includes('/debts')) return new Response('{"items":[{"id":5,"number":"AR-5","kind":"debit","side":"AR","partner_id":10,"currency_code":"THB","balance":"100"}]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Debts and credits' }));
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  await user.click(screen.getByRole('button', { name: 'Allocate' }));
  await user.selectOptions(screen.getByLabelText('Payment record'), '8');
  expect(screen.queryByRole('option', { name: /WRONG-CURRENCY/ })).not.toBeInTheDocument();
  await user.type(screen.getByLabelText('Amount'), '23.10');
  await user.type(screen.getByLabelText('Allocation date'), '2026-01-01');
  await user.type(screen.getByLabelText('Reason'), 'Match confirmed receipt');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ debt_id: 5, payment_id: 8, amount: '23.10', allocated_date: '2026-01-01' }));
  expect(sent).not.toHaveProperty('credit_id');
});
it('does not offer cash mutations or query aging without payment-field access', async () => {
  const fetcher = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{"items":[],"total":0}'));
  wrap(['settle.read', 'settle.write']);
  expect(screen.queryByRole('button', { name: 'Aging' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Payments' }));
  expect(screen.queryByRole('button', { name: 'Create' })).not.toBeInTheDocument();
  await screen.findByText('No records');
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('/aging'))).toBe(false);
});
it('matches invoices using source line IDs and the current document version', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return new Response('{"id":5,"number":"STL-5","status":"draft","version":3,"lines":[]}'); }
    if (String(url).endsWith('/documents/5')) return new Response('{"id":5,"number":"STL-5","status":"draft","version":2,"lines":[{"id":3,"source_line_id":13,"qty":"2.000000","unit_price":"10","tax_rate":"7"}]}');
    return new Response('{"items":[],"total":0}');
  });
  wrap(undefined, '/settle/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Invoice matching' }));
  await user.type(screen.getByLabelText('Invoice number'), 'INV-5');
  await user.type(screen.getByLabelText('Invoice date'), '2026-01-01');
  await user.clear(screen.getByLabelText('Unit price'));
  await user.type(screen.getByLabelText('Unit price'), '10.123456');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 2, number: 'INV-5', date: '2026-01-01', lines: [{ source_line_id: 13, qty: '2.000000', unit_price: '10.123456', tax_rate: '7' }] }));
  expect(sent.lines[0]).not.toHaveProperty('id');
});
it('keeps the invoice editor pending until the refreshed version can be submitted', async () => {
  let saved = false;
  let refreshing = false;
  let submitted: any;
  let release!: () => void;
  const refreshed = new Promise<void>(resolve => { release = resolve; });
  const doc = { id: 5, number: 'STL-5', status: 'draft', version: 2, lines: [{ source_line_id: 13, qty: '1', unit_price: '100.01', tax_rate: '0' }] };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { saved = true; return new Response(JSON.stringify({ ...doc, version: 3 })); }
    if (init?.method === 'POST') { submitted = JSON.parse(String(init.body)); return new Response(JSON.stringify({ ...doc, version: 4, status: 'confirmed' })); }
    if (String(url).endsWith('/documents/5')) {
      if (saved) { refreshing = true; await refreshed; }
      return new Response(JSON.stringify({ ...doc, version: saved ? 3 : 2 }));
    }
    return new Response('{"items":[],"total":0}');
  });
  wrap(undefined, '/settle/5');
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Invoice matching' }));
  await user.type(screen.getByLabelText('Invoice number'), 'INV-5');
  await user.type(screen.getByLabelText('Invoice date'), '2026-01-01');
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
