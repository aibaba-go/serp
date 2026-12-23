import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { Imports } from './Imports';
import { LocaleProvider } from './i18n';
function wrap(permissions = ['master.write']) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><Imports permissions={permissions} /></LocaleProvider></QueryClientProvider>);
}
it('previews the exact CSV and commits only the unchanged valid batch', async () => {
  const csv = 'code,name,uom,sales_price\nP-1,Part,pcs,10.123456\n';
  const requests: { url: string; body: any }[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    requests.push({ url: String(url), body: JSON.parse(String(init?.body)) });
    return String(url).endsWith('/preview') ? new Response('{"total":1,"invalid":0,"rows":[{"line":2,"values":{"code":"P-1","name":"Part"},"errors":[]}]}') : new Response('{"imported":1}');
  });
  wrap();
  const user = userEvent.setup();
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
  await user.type(screen.getByLabelText('CSV content'), csv);
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Commit import' })).toBeEnabled());
  await user.click(screen.getByRole('button', { name: 'Commit import' }));
  await waitFor(() => expect(requests).toEqual([{ url: '/api/v1/master/import/products/preview', body: { csv } }, { url: '/api/v1/master/import/products/commit', body: { csv } }]));
  expect(await screen.findByRole('status')).toHaveTextContent('Imported: 1');
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
});
it('shows server row errors and blocks invalid imports', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"total":1,"invalid":1,"rows":[{"line":2,"values":{"code":"P-1","name":"Item"},"errors":["max_qty: Maximum stock must not be below minimum stock"]}]}'));
  wrap();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('CSV content'), 'code,name,uom\nP-1,Item,pcs\n');
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  expect(await screen.findByText(/max_qty: Maximum stock/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
});
it('invalidates a preview when the CSV changes or the target switches', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{"total":1,"invalid":0,"rows":[{"line":2,"values":{"code":"P-1","name":"Part"},"errors":[]}]}'));
  wrap();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('CSV content'), 'code,name,uom\nP-1,Part,pcs\n');
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Commit import' })).toBeEnabled());
  await user.type(screen.getByLabelText('CSV content'), '\n');
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Commit import' })).toBeEnabled());
  await user.click(screen.getByRole('button', { name: 'Partners' }));
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
});
it('keeps an identical retry idempotent but rotates the key for an edited batch', async () => {
  const keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/preview')) return new Response('{"total":1,"invalid":0,"rows":[{"line":2,"values":{"code":"P-1","name":"Part"},"errors":[]}]}');
    keys.push(new Headers(init?.headers).get('Idempotency-Key')!);
    return new Response('{"error":{"code":"unavailable","message":"Try again"}}', { status: 503 });
  });
  wrap();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('CSV content'), 'code,name,uom\nP-1,Part,pcs\n');
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Commit import' })).toBeEnabled());
  await user.click(screen.getByRole('button', { name: 'Commit import' }));
  await screen.findByRole('alert');
  await user.click(screen.getByRole('button', { name: 'Commit import' }));
  await waitFor(() => expect(keys).toHaveLength(2));
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  await user.type(screen.getByLabelText('CSV content'), '\n');
  await user.click(screen.getByRole('button', { name: 'Preview import' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Commit import' })).toBeEnabled());
  await user.click(screen.getByRole('button', { name: 'Commit import' }));
  await waitFor(() => expect(keys).toHaveLength(3));
  expect(keys[2]).not.toBe(keys[0]);
});
it.each(['edit', 'switch', 'new file'])('does not replace newer %s content with a late file read', async action => {
  let release!: (value: string) => void;
  const reading = new Promise<string>(resolve => { release = resolve; });
  const first = new File(['old'], 'first.csv', { type: 'text/csv' });
  const text = vi.fn(() => reading);
  Object.defineProperty(first, 'text', { value: text });
  wrap();
  const user = userEvent.setup();
  await user.upload(screen.getByLabelText('Choose CSV file'), first);
  expect(text).toHaveBeenCalledOnce();
  if (action === 'edit') await user.type(screen.getByLabelText('CSV content'), 'newer edit');
  if (action === 'switch') await user.click(screen.getByRole('button', { name: 'Partners' }));
  if (action === 'new file') {
    const second = new File(['new'], 'second.csv', { type: 'text/csv' });
    Object.defineProperty(second, 'text', { value: async () => 'newer file' });
    await user.upload(screen.getByLabelText('Choose CSV file'), second);
    await waitFor(() => expect(screen.getByLabelText('CSV content')).toHaveValue('newer file'));
  }
  await act(async () => { release('outdated CSV'); await reading; });
  expect(screen.getByLabelText('CSV content')).toHaveValue(action === 'edit' ? 'newer edit' : action === 'new file' ? 'newer file' : '');
  expect(screen.getByRole('button', { name: 'Commit import' })).toBeDisabled();
});
it('rejects oversized CSV files before reading them', async () => {
  const file = new File(['csv'], 'oversized.csv', { type: 'text/csv' });
  Object.defineProperty(file, 'size', { value: 5_000_001 });
  const text = vi.fn(async () => 'unexpected');
  Object.defineProperty(file, 'text', { value: text });
  wrap();
  await userEvent.setup().upload(screen.getByLabelText('Choose CSV file'), file);
  expect(await screen.findByRole('alert')).toHaveTextContent('CSV file must not exceed 5 MB');
  expect(text).not.toHaveBeenCalled();
  expect(screen.getByRole('button', { name: 'Preview import' })).toBeDisabled();
});
it('does not expose import actions without master write access', () => {
  const fetcher = vi.spyOn(globalThis, 'fetch');
  wrap(['master.read']);
  expect(screen.queryByRole('button', { name: 'Preview import' })).not.toBeInTheDocument();
  expect(fetcher).not.toHaveBeenCalled();
});
