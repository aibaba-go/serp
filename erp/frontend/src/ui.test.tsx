import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { RecordForm } from './ui';
import { LocaleProvider } from './i18n';
function form(props: React.ComponentProps<typeof RecordForm>) {
  render(<QueryClientProvider client={new QueryClient()}><LocaleProvider initialLanguage="en"><RecordForm {...props} /></LocaleProvider></QueryClientProvider>);
}
it('clears existing nullable fields explicitly without discarding other values', async () => {
  let body: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_, init) => { body = JSON.parse(String(init?.body)); return new Response('{}'); });
  form({ title: 'Edit', path: '/core/users/1', method: 'PATCH', initial: { email: 'old@example.test', department_id: 2 }, specs: [{ key: 'email', nullable: true }, { key: 'department_id', type: 'select', integer: true, nullable: true, options: [{ value: 2, label: 'Sales' }] }], extra: { version: 3 }, onClose: vi.fn() });
  const user = userEvent.setup();
  await user.clear(screen.getByLabelText('Email'));
  await user.selectOptions(screen.getByLabelText('Department'), '');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(body).toEqual({ version: 3, email: null, department_id: null }));
});
it('retains the idempotency key only for retries with identical content', async () => {
  const keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_, init) => { keys.push(new Headers(init?.headers).get('Idempotency-Key')!); return new Response('{"error":{"code":"validation","message":"Review value"}}', { status: 422 }); });
  form({ title: 'Create', path: '/master/products', specs: [{ key: 'name', required: true }], onClose: vi.fn() });
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('Name'), 'First');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await screen.findByRole('alert');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(keys).toHaveLength(2));
  await user.type(screen.getByLabelText('Name'), ' revised');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(keys).toHaveLength(3));
  expect(keys[0]).toBe(keys[1]);
  expect(keys[2]).not.toBe(keys[1]);
});
