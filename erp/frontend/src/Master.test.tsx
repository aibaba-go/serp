import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { Master, References } from './Master';
import { LocaleProvider } from './i18n';

it('creates a real product payload, keeping exact prices and omitting unauthorized costs', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response(JSON.stringify({ id: 9, ...sent, version: 1 })); }
    if (path.includes('/uoms')) return new Response(JSON.stringify({ categories: [], uoms: [{ id: 1, code: 'PCS', name: { en: 'Pieces' }, active: true }] }));
    if (path.includes('/taxes')) return new Response('[]');
    return new Response('{"items":[],"total":0}');
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><Master entity="products" permissions={['master.write', 'field.sales_price']} /></LocaleProvider></QueryClientProvider>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Code'), 'MAT-TEST');
  await user.type(screen.getByLabelText('Name'), 'Test material');
  await user.selectOptions(screen.getByLabelText('Unit'), '1');
  await user.type(screen.getByLabelText('Sales price'), '0.333333');
  expect(screen.queryByLabelText('Standard cost')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ code: 'MAT-TEST', name: 'Test material', uom_id: 1, sales_price: '0.333333' }));
  expect(sent).not.toHaveProperty('standard_cost');
});

it('does not offer mutations to a read-only user', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"items":[],"total":0}'));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><Master entity="partners" permissions={['master.read']} /></LocaleProvider></QueryClientProvider>);
  expect(await screen.findByText('No records')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Create' })).not.toBeInTheDocument();
});

function partners(permissions = ['master.read', 'master.write']) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><Master entity="partners" permissions={permissions} /></LocaleProvider></QueryClientProvider>);
}
it('creates a partner with named contacts and no unauthorized payment fields', async () => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST') { sent = JSON.parse(String(init.body)); return new Response(JSON.stringify({ id: 1, ...sent, version: 1 })); }
    return new Response(String(url).includes('/currencies') ? '[]' : '{"items":[],"total":0}');
  });
  partners();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Name'), 'Customer with contact');
  await user.click(screen.getByRole('button', { name: 'Add contact' }));
  const contact = within(screen.getByRole('group', { name: 'Contact 1' }));
  await user.type(contact.getByLabelText('Name'), 'Buying colleague');
  await user.type(contact.getByLabelText('Title'), 'Purchasing');
  await user.type(contact.getByLabelText('Phone'), '12345');
  await user.type(contact.getByLabelText('Email'), 'fixture@example.test');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ name: 'Customer with contact', is_customer: true, contacts: [{ name: 'Buying colleague', title: 'Purchasing', phone: '12345', email: 'fixture@example.test' }] }));
  expect(sent).not.toHaveProperty('bank_account');
  expect(sent).not.toHaveProperty('credit_limit');
});
const partnerDetail = { id: 12, code: 'PARTNER', name: 'Existing partner', is_customer: true, active: true, version: 8, address: 'Office', delivery_address: 'Warehouse', country: 'TH', notes: 'Keep this note', payment_terms_days: 30, bank_account: null, masked: ['bank_account'], contacts: [{ id: 3, name: 'Contact colleague', title: 'Buyer', phone: '12345', email: 'fixture@example.test' }] };
it.each(['edit', 'remove'])('saves partner contact %s without clearing unrelated master data', async action => {
  let sent: any;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); return new Response(JSON.stringify({ ...partnerDetail, ...sent, version: 9 })); }
    if (String(url).endsWith('/partners/12')) return new Response(JSON.stringify(partnerDetail));
    if (String(url).includes('/currencies')) return new Response('[]');
    return new Response(JSON.stringify({ items: [partnerDetail], total: 1 }));
  });
  partners();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  const contact = within(await screen.findByRole('group', { name: 'Contact 1' }));
  if (action === 'edit') {
    await user.clear(contact.getByLabelText('Name'));
    await user.type(contact.getByLabelText('Name'), 'Renamed colleague');
    await user.clear(screen.getByLabelText('Address'));
  } else await user.click(contact.getByRole('button', { name: 'Remove' }));
  expect(screen.queryByLabelText('Code')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ version: 8, delivery_address: 'Warehouse', country: 'TH', notes: 'Keep this note' }));
  expect(sent.address).toBe(action === 'edit' ? null : 'Office');
  expect(sent.contacts).toEqual(action === 'edit' ? [{ name: 'Renamed colleague', title: 'Buyer', phone: '12345', email: 'fixture@example.test' }] : []);
  expect(sent).not.toHaveProperty('bank_account');
});
it('opens read-only partner details and contacts without exposing mutations', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => new Response(JSON.stringify(String(url).endsWith('/partners/12') ? partnerDetail : { items: [partnerDetail], total: 1 })));
  partners(['master.read']);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  const detail = within(await screen.findByRole('dialog'));
  expect(detail.getByText('Contact colleague')).toBeVisible();
  expect(detail.getByText('Warehouse')).toBeVisible();
  expect(detail.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
  expect(detail.queryByRole('button', { name: 'Add contact' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Create' })).not.toBeInTheDocument();
});

function references(permissions = ['master.write']) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><References permissions={permissions} /></LocaleProvider></QueryClientProvider>);
}
const referenceName = { zh: '测试', en: 'Existing', th: 'ทดสอบ' };
function referenceResponse(path: string) {
  if (path.endsWith('/uoms')) return { categories: [{ id: 1, code: 'count' }], uoms: [{ id: 7, code: 'PCS', name: referenceName, category_id: 1, factor: '1.000000000', decimals: 6, active: true, version: 3 }] };
  if (path.endsWith('/currencies')) return [{ code: 'THB', name: referenceName, decimals: 2, active: true }];
  return [{ id: 9, code: 'VAT7', name: referenceName, rate: '7.0000', scope: 'both', active: true, version: 4 }];
}
it.each(['Units', 'Currencies', 'Taxes'])('creates %s with localized names and exact numeric values', async tab => {
  let sent: any;
  let destination = '';
  let method = '';
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'POST' || init?.method === 'PUT') { sent = JSON.parse(String(init.body)); destination = String(url); method = init.method; return new Response('{"id":11,"version":1}'); }
    return new Response(JSON.stringify(referenceResponse(String(url))));
  });
  references();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: tab }));
  await user.click(await screen.findByRole('button', { name: 'Create' }));
  await user.type(screen.getByLabelText('Code'), tab === 'Currencies' ? 'usd' : 'NEW');
  await user.type(screen.getByLabelText('中文'), '新名称');
  await user.type(screen.getByLabelText('English'), 'New name');
  await user.type(screen.getByLabelText('ไทย'), 'ชื่อใหม่');
  if (tab === 'Units') {
    await user.selectOptions(await screen.findByLabelText('Unit category'), '1');
    await user.clear(screen.getByLabelText('Conversion factor'));
    await user.type(screen.getByLabelText('Conversion factor'), '0.333333333');
  }
  if (tab === 'Taxes') {
    await user.clear(screen.getByLabelText('Rate %'));
    await user.type(screen.getByLabelText('Rate %'), '7.1250');
    await user.selectOptions(screen.getByLabelText('Data scope'), 'purchase');
  }
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ name: { zh: '新名称', en: 'New name', th: 'ชื่อใหม่' }, active: true }));
  expect(method).toBe(tab === 'Currencies' ? 'PUT' : 'POST');
  expect(destination).toBe('/api/v1/master/' + (tab === 'Units' ? 'uoms' : tab === 'Currencies' ? 'currencies/USD' : 'taxes'));
  if (tab === 'Units') expect(sent).toMatchObject({ code: 'NEW', category_id: 1, factor: '0.333333333', decimals: 3 });
  if (tab === 'Taxes') expect(sent).toMatchObject({ code: 'NEW', rate: '7.1250', scope: 'purchase' });
  if (tab === 'Currencies') expect(sent).toMatchObject({ decimals: 2 });
});
it.each(['Units', 'Currencies', 'Taxes'])('edits %s without changing locked precision or tax rates', async tab => {
  let sent: any;
  let destination = '';
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (init?.method === 'PUT') { sent = JSON.parse(String(init.body)); destination = String(url); return new Response('{"id":7,"version":4}'); }
    return new Response(JSON.stringify(referenceResponse(String(url))));
  });
  references();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: tab }));
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  await user.clear(screen.getByLabelText('English'));
  await user.type(screen.getByLabelText('English'), 'Renamed');
  await user.click(screen.getByLabelText('Active'));
  if (tab === 'Currencies') expect(screen.queryByLabelText('Decimals')).not.toBeInTheDocument();
  if (tab === 'Taxes') {
    expect(screen.queryByLabelText('Rate %')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Code')).not.toBeInTheDocument();
  }
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toMatchObject({ name: { ...referenceName, en: 'Renamed' }, active: false }));
  expect(destination).toBe('/api/v1/master/' + (tab === 'Units' ? 'uoms/7' : tab === 'Currencies' ? 'currencies/THB' : 'taxes/9'));
  if (tab === 'Units') expect(sent).toMatchObject({ version: 3, factor: '1.000000000', decimals: 6 });
  if (tab === 'Taxes') expect(sent).toMatchObject({ version: 4, rate: '7.0000' });
  if (tab === 'Currencies') expect(sent.decimals).toBe(2);
});
it('shows stale reference errors without closing the unsaved editor', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => init?.method === 'PUT' ? new Response('{"error":{"code":"conflict","message":"Version changed"}}', { status: 409 }) : new Response(JSON.stringify(referenceResponse(String(url)))));
  references();
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Open' }));
  await user.click(screen.getByRole('button', { name: 'Save' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Refresh and review before retrying');
  expect(screen.getByRole('dialog')).toBeVisible();
});
it('shows reference data without exposing write actions to read-only users', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => new Response(JSON.stringify(referenceResponse(String(url)))));
  references(['master.read']);
  expect(await screen.findByText('Existing')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Create' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Open' })).not.toBeInTheDocument();
});
