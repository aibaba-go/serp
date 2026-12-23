import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Contracts } from './Contracts';
import { LocaleProvider } from './i18n';
it('creates a contract with its terms and selected counterparty', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1}'); }
    if (String(url).includes('/partners')) return new Response('{"items":[{"id":2,"name":"Buyer"}]}');
    if (String(url).includes('/currencies')) return new Response('[{"code":"THB","active":true}]');
    return new Response('{"items":[],"total":0}');
  });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><LocaleProvider initialLanguage="en"><Contracts permissions={['trade.write', 'field.sales_price']} /></LocaleProvider></MemoryRouter></QueryClientProvider>);
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.selectOptions(screen.getByLabelText('Partner'), '2');
  await user.selectOptions(screen.getByLabelText('Currency'), 'THB');
  await user.type(screen.getByLabelText('Title'), 'Annual supply agreement');
  await user.type(screen.getByLabelText('Contract terms'), 'Monthly delivery; acceptance before invoicing.');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ kind: 'sales', partner_id: 2, currency_code: 'THB', title: 'Annual supply agreement', payment_terms_days: 30, terms: 'Monthly delivery; acceptance before invoicing.' }));
});
