import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { App } from './App';

const permissions = ['connect.read', 'connect.manage', 'connect.receive', 'connect.payload', 'connect.transform', 'bom.read', 'bom.write'];
const source = { id: 2, code: 'LOCAL', name: 'Authorized local delivery', source_system: 'local', source_org_id: 'org', paused: false, version: 1 };
const document = { id: 3, source_id: 2, source_system: 'local', source_org_id: 'org', source_document_id: 'DOC-1', source_revision: 'A', document_sequence: 1, latest_sequence: 1, status: 'received', version: 1, superseded: false, has_conflict: false, conflict_count: 0, validation_errors: [], payload_hash: 'abc', target: null, target_id: null };
const payload = { header: { qty: '1.000001' }, lines: [{ id: 'line-1', qty: '0.100001' }], attachment_refs: [{ id: 'file-1', name: 'source.pdf' }] };
function answer(value: unknown) { return new Response(JSON.stringify(value), { status: 200 }); }
function session(installed = true, granted = permissions, language = 'en') { return { user: { id: 1, name: 'Integrator', language, theme: 'light', roles: ['sysadmin'] }, apps: installed ? [{ id: 'connect', route: '/connect', group: 'data', name: { en: 'Document inbox' }, description: {}, icon: 'inbox' }] : [], permissions: granted, scopes: {}, settings: {}, modules: [] }; }
function respond(url: string) { return url.endsWith('/auth/me') ? session() : url.endsWith('/payload') ? { payload, attachments: [{ name: 'source.pdf', original_available: false }] } : url.includes('/inbox/3') ? document : url.includes('/sources') ? { items: [source], total: 1 } : { items: [document], total: 1 }; }
function wrap(route = '/connect/inbox/3') { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[route]}><App /></MemoryRouter></QueryClientProvider>); }

it('shows frozen exact source evidence and explicitly unavailable attachment originals', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'DOC-1 · A' });
  expect(await screen.findByText('Original unavailable')).toBeVisible();
  expect(screen.getByLabelText('Source payload')).toHaveTextContent('0.100001');
  expect(screen.getByLabelText('Source payload')).toHaveTextContent('1.000001');
  expect(screen.queryByRole('link', { name: 'source.pdf' })).not.toBeInTheDocument();
});
it('metadata-only access neither fetches nor exposes source payload or transform actions', async () => {
  const calls: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { calls.push(String(url)); return answer(String(url).endsWith('/auth/me') ? session(true, ['connect.read']) : respond(String(url))); });
  wrap(); await screen.findByRole('heading', { name: 'DOC-1 · A' });
  expect(calls.some(url => url.endsWith('/payload'))).toBe(false);
  expect(screen.queryByRole('button', { name: 'Map document' })).not.toBeInTheDocument();
});
it('hides transformations for superseded or conflicting evidence', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/inbox/3') ? { ...document, superseded: true, has_conflict: true } : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'DOC-1 · A' });
  expect(screen.queryByRole('button', { name: 'Map document' })).not.toBeInTheDocument();
});
it('delivers exact JSON without changing decimal strings and keeps a stable retry key', async () => {
  let sent: unknown;
  const keys: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    if (String(url).endsWith('/receive')) { sent = JSON.parse(String(init?.body)); keys.push(new Headers(init?.headers).get('Idempotency-Key')!); return answer(document); }
    return answer(respond(String(url)));
  });
  wrap('/connect'); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Deliver document' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.selectOptions(drawer.getByRole('combobox', { name: 'Authorized source' }), '2');
  const message = { ...payload, source_document_id: 'DOC-1' };
  await user.click(drawer.getByLabelText('Document JSON'));
  await user.paste(JSON.stringify(message));
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent).toEqual(message));
  expect(keys[0]).toBeTruthy();
});
it.each([['zh', '文档接收箱'], ['th', 'กล่องรับเอกสาร']])('localizes the inbox in %s', async (language, title) => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/auth/me') ? session(true, permissions, language) : respond(String(url))));
  wrap('/connect'); expect(await screen.findByRole('heading', { name: title })).toBeVisible();
});
it('maps complete BOQ scope with exact quantities and explicit target permissions', async () => {
  let sent: any;
  const granted = [...permissions, 'boq.read', 'boq.write', 'field.cost'];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url);
    if (path.endsWith('/mapping')) { sent = JSON.parse(String(init?.body)); return answer({ ...document, status: 'mapped' }); }
    if (path.endsWith('/auth/me')) return answer(session(true, granted));
    if (path.endsWith('/master/uoms')) return answer({ uoms: [{ id: 1, code: 'pcs', name: { en: 'Pieces' } }] });
    if (path.endsWith('/payload')) return answer({ payload: { ...payload, lines: [{ id: 'line-1', name: 'Concrete', qty: '0.100001' }] }, attachments: [] });
    return answer(respond(path));
  });
  wrap(); const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Map document' }));
  const drawer = within(screen.getByRole('dialog'));
  await user.selectOptions(drawer.getByRole('combobox', { name: 'Draft target' }), 'boq');
  for (const [name, value] of [['Code', 'BOQ-1'], ['Title', 'Civil works'], ['Project reference', 'SITE-1'], ['Reason', 'Reviewed every source line']]) await user.type(drawer.getByLabelText(name), value);
  await user.selectOptions(drawer.getByRole('combobox', { name: 'Unit' }), '1');
  await user.click(drawer.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(sent?.target).toBe('boq'));
  expect(sent.lines[0].source_line_id).toBe('line-1');
  expect(sent.lines[0].fields.qty.value).toBe('0.100001');
  expect(sent.lines[0].fields.name.value).toBe('Concrete');
});
it('shows ordered source versions and separates conflict metadata from attempted payload', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => {
    const path = String(url);
    if (path.endsWith('/versions?limit=50&offset=0')) return answer({ items: [{ ...document, source_revision: 'B', document_sequence: 2 }], total: 1 });
    if (path.endsWith('/conflicts?limit=50&offset=0')) return answer({ items: [{ id: 8, kind: 'connect_content_conflict', payload_hash: 'different-hash' }], total: 1 });
    if (path.endsWith('/conflicts/8/payload')) return answer({ payload: { lines: [{ qty: '0.100002' }] } });
    if (path.endsWith('/inbox/3')) return answer({ ...document, has_conflict: true });
    return answer(respond(path));
  });
  wrap(); const user = userEvent.setup();
  expect(await screen.findByRole('heading', { name: 'Source version history' })).toBeVisible();
  expect(await screen.findByRole('cell', { name: 'B' })).toBeVisible();
  await user.click(await screen.findByRole('button', { name: 'View conflict evidence' }));
  expect(await screen.findByLabelText('Conflicting source payload')).toHaveTextContent('0.100002');
});
it('shows persistent processing status counts without exposing source payloads', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/stats') ? { total: 5, superseded: 2, conflicting: 1, statuses: { received: 3, imported: 2 } } : respond(String(url))));
  wrap('/connect');
  expect(await screen.findByRole('heading', { name: 'Inbox processing' })).toBeVisible();
  expect(screen.getByText('5')).toBeVisible();
});
it.each(['mapped', 'validated'])('hides %s BOQ processing actions from a BOM-only mapper', async status => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => answer(String(url).endsWith('/inbox/3') ? { ...document, target: 'boq', status } : respond(String(url))));
  wrap(); await screen.findByRole('heading', { name: 'DOC-1 · A' });
  expect(screen.getByRole('button', { name: 'Map document' })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Validate mapping' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Create business draft' })).not.toBeInTheDocument();
});
it('never queries an uninstalled inbox module', async () => {
  const calls: string[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async url => { calls.push(String(url)); return answer(session(false)); });
  wrap(); await screen.findByText('This app is unavailable or outside your access');
  expect(calls.filter(url => url.includes('/connect'))).toEqual([]);
});
