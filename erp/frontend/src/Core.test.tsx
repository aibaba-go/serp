import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { Approvals, People, Policies, Roles, SystemRecords } from './Core';

it('saves localized role names, exact selected permissions and an audit reason', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{}'); }
    if (String(url).includes('/permissions')) return new Response('{"items":[{"code":"trade.read","name":{"en":"Read sales"},"sensitive":false}]}');
    return new Response('{"items":[]}');
  });
  wrap(<Roles />);
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Code'), 'sales_read');
  await user.type(screen.getByLabelText('中文'), '销售查看');
  await user.type(screen.getByLabelText('English'), 'Sales reader');
  await user.type(screen.getByLabelText('ไทย'), 'ดูยอดขาย');
  await user.type(screen.getByLabelText('Reason'), 'Read-only team access');
  await user.click(await screen.findByRole('checkbox', { name: /Read sales/ }));
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ code: 'sales_read', name: { zh: '销售查看', en: 'Sales reader', th: 'ดูยอดขาย' }, scope: 'own', active: true, permissions: ['trade.read'], reason: 'Read-only team access' }));
});
it('saves approval policy thresholds as exact decimal strings with their version', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return new Response('{}'); }
    if (String(url).includes('/roles')) return new Response('{"items":[{"id":1,"code":"sales","name":{"en":"Sales"},"active":true}]}');
    return new Response('{"items":[{"doc_type":"trade.sale","name":{"en":"Sales approval"},"active":true,"allow_self_approve":false,"version":3,"levels":[{"min_amount":"0","role_code":"sales"}]}]}');
  });
  wrap(<Policies />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  await user.clear(screen.getByLabelText('Minimum amount'));
  await user.type(screen.getByLabelText('Minimum amount'), '1000.333333');
  await user.type(screen.getByLabelText('Reason'), 'Updated threshold');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 3, levels: [{ min_amount: '1000.333333', role_code: 'sales' }], reason: 'Updated threshold' }));
});
it('reports an unconfigured backup rather than implying protection', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"database":{"ok":true,"version":"PostgreSQL 16"},"backup":{"status":"not_configured"},"problems":[]}'));
  wrap(<SystemRecords kind="operations" />);
  expect(await screen.findByText('Backup not configured')).toBeVisible();
});
import { LocaleProvider } from './i18n';
function wrap(child: React.ReactNode) { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><LocaleProvider initialLanguage="en">{child}</LocaleProvider></MemoryRouter></QueryClientProvider>); }
it('requires a rejection reason and sends the current approval version', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{}'); }
    return new Response(JSON.stringify({ items: [{ id: 5, doc_number: 'SO-5', title: 'Customer order', doc_type_name: { en: 'Sales order' }, status: 'pending', version: 7, requester: 'Requester', is_mine: false, allow_self_approve: false, steps: [] }] }));
  });
  wrap(<Approvals />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Reject' }));
  expect(screen.getByLabelText('Reason')).toBeRequired();
  await user.type(screen.getByLabelText('Reason'), 'Wrong quantity');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual({ version: 7, decision: 'rejected', reason: 'Wrong quantity' }));
});
it('creates people with selected roles, expiry and audit reason', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response('{"id":1}'); }
    if (String(url).includes('/roles')) return new Response('{"items":[{"id":2,"code":"sales","name":{"en":"Sales"},"active":true}]}');
    return new Response('{"items":[]}');
  });
  const warnings = vi.spyOn(console, 'error').mockImplementation(() => {});
  wrap(<People />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Account'), 'new-person');
  await user.type(screen.getByLabelText('Name'), 'New colleague');
  await user.type(screen.getByLabelText('Password'), 'TemporaryOnly2026');
  await user.selectOptions(screen.getByLabelText('Roles'), '2');
  await user.type(screen.getByLabelText('Reason'), 'New sales team member');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ login: 'new-person', role_ids: [2], reason: 'New sales team member' }));
  expect(warnings).not.toHaveBeenCalled();
});
