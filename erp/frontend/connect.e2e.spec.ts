import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const base = 'http://127.0.0.1:5173/api/v1', headers = { 'X-ERP-Client': 'web' };
function message(source: { source_system: string; source_org_id: string }, document: string, revision = 'A', sequence = 1, event = 'create') {
  return { source_system: source.source_system, source_org_id: source.source_org_id, source_document_id: document,
    source_revision: revision, document_sequence: sequence, event_type: event, schema_version: '1.0', document_type: 'bom',
    changed_at: '2026-12-11T12:00:00+00:00', event_id: crypto.randomUUID(), trace_id: crypto.randomUUID(),
    header: { qty: '1.000001' }, lines: [{ id: 'line-1', qty: '0.100001' }], attachment_refs: [{ id: 'file-1', name: 'source.pdf' }] };
}

test('real inbox source authorization, exact receipt and one validated BOM draft', async ({ page, context }) => {
  test.setTimeout(180_000);
  const account = JSON.parse(readFileSync('../backend/tests/.data/browser-account.json', 'utf8'));
  expect((await context.request.post(base + '/auth/login', { headers, data: account })).ok()).toBe(true);
  expect((await context.request.patch(base + '/auth/preferences', { headers, data: { language: 'en', theme: 'light' } })).ok()).toBe(true);
  const code = 'CON-' + Date.now(), errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  async function get(path: string) { const response = await context.request.get(base + path); expect(response.ok()).toBe(true); return response.json(); }
  async function post(path: string, data: Record<string, unknown>) { const response = await context.request.post(base + path, { headers, data }); expect(response.ok(), await response.text()).toBe(true); return response.json(); }
  const unit = (await get('/master/uoms')).uoms.find((row: { code: string }) => row.code === 'pcs');
  const finished = await post('/master/products', { code: code + '-F', name: 'Imported assembly', kind: 'finished', uom_id: unit.id });
  const part = await post('/master/products', { code: code + '-P', name: 'Imported material', kind: 'part', uom_id: unit.id });
  await page.goto('http://127.0.0.1:5173/admin/connect');
  await page.getByRole('button', { name: 'Authorize source', exact: true }).click();
  let drawer = page.getByRole('dialog');
  await drawer.getByLabel('Code', { exact: true }).fill(code);
  await drawer.getByLabel('Name', { exact: true }).fill('Reviewed local gateway');
  await drawer.getByLabel('Source system', { exact: true }).fill(code);
  await drawer.getByLabel('Source organization', { exact: true }).fill('org-1');
  await drawer.getByLabel('Reason', { exact: true }).fill('Authorized isolated business acceptance');
  await drawer.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  const source = (await get('/connect/sources?q=' + code)).items[0], body = message(source, code);
  await page.getByRole('button', { name: 'Deliver document', exact: true }).click();
  drawer = page.getByRole('dialog');
  await drawer.getByRole('combobox', { name: 'Authorized source', exact: true }).selectOption(String(source.id));
  await drawer.getByRole('textbox', { name: 'Document JSON', exact: true }).fill('{bad');
  await drawer.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(drawer.getByRole('alert')).toBeVisible();
  expect((await get('/connect/inbox?q=' + code)).total).toBe(0);
  await drawer.getByRole('textbox', { name: 'Document JSON', exact: true }).fill(JSON.stringify(body));
  await drawer.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page).toHaveURL(/\/connect\/inbox\/[0-9]+$/);
  const id = page.url().split('/').at(-1), path = '/connect/inbox/' + id;
  await expect(page.getByLabel('Source payload', { exact: true })).toContainText('0.100001');
  await expect(page.getByRole('cell', { name: 'Original unavailable', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'source.pdf', exact: true })).toHaveCount(0);
  const replay = await post(`/connect/sources/${source.id}/receive`, { ...body, event_id: crypto.randomUUID(), trace_id: crypto.randomUUID() });
  expect(String(replay.id)).toBe(id); expect((await get('/connect/inbox?q=' + code)).total).toBe(1);
  await page.getByRole('button', { name: 'Map document', exact: true }).click();
  drawer = page.getByRole('dialog');
  await drawer.getByLabel('Code', { exact: true }).fill(code);
  await drawer.getByLabel('Item', { exact: true }).nth(0).fill(String(finished.id));
  await drawer.getByLabel('Base output quantity', { exact: true }).fill('1.000001');
  await drawer.getByLabel('Unit', { exact: true }).fill(String(unit.id));
  await drawer.getByLabel('Reason', { exact: true }).fill('Reviewed every source line');
  await drawer.getByLabel('Item', { exact: true }).nth(1).fill(String(part.id));
  await drawer.getByLabel('Quantity', { exact: true }).fill('0.100001');
  await drawer.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Validate mapping', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Validate mapping', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Create business draft', exact: true })).toBeVisible();
  expect((await get('/bom?q=' + code)).total).toBe(0);
  const validated = await get(path);
  await page.getByRole('button', { name: 'Create business draft', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Open business draft', exact: true })).toBeVisible();
  const imported = await get(path), same = await post(path + '/import', { version: validated.version });
  expect(same.target_id).toBe(imported.target_id); expect((await get('/bom?q=' + code)).total).toBe(1);
  const bom = await get(`/bom/revisions/${imported.target_id}`);
  expect(bom.status).toBe('draft'); expect(bom.lines[0].qty).toBe('0.100001'); expect(bom.lines[0].key).not.toBe('line-1');
  await expect(page.getByRole('button', { name: 'Map document', exact: true })).toHaveCount(0);
  await page.screenshot({ path: 'browser-connect-en.png', fullPage: true });
  await page.getByRole('button', { name: '中文', exact: true }).click();
  await expect(page.getByRole('heading', { name: '来源正文', exact: true })).toBeVisible();
  await page.screenshot({ path: 'browser-connect-zh.png', fullPage: true });
  await page.getByRole('button', { name: 'ไทย', exact: true }).click();
  await page.getByRole('button', { name: 'ธีมมืด', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: 'browser-connect-th-dark-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('real conflicting, superseded and withdrawn evidence cannot transform or overwrite', async ({ page, context }) => {
  const account = JSON.parse(readFileSync('../backend/tests/.data/browser-account.json', 'utf8'));
  expect((await context.request.post(base + '/auth/login', { headers, data: account })).ok()).toBe(true);
  expect((await context.request.patch(base + '/auth/preferences', { headers, data: { language: 'en', theme: 'light' } })).ok()).toBe(true);
  const code = 'CB-' + Date.now();
  async function post(path: string, data: Record<string, unknown>) { const response = await context.request.post(base + path, { headers, data }); expect(response.ok(), await response.text()).toBe(true); return response.json(); }
  const source = await post('/connect/sources', { code, name: 'Blocking acceptance', source_system: code, source_org_id: 'org-1', reason: 'Authorized source' });
  const body = message(source, code), row = await post(`/connect/sources/${source.id}/receive`, body);
  const changed = { ...body, lines: [{ id: 'line-1', qty: '0.100002' }] };
  for (let i = 0; i < 2; i++) expect((await context.request.post(base + `/connect/sources/${source.id}/receive`, { headers, data: changed })).status()).toBe(409);
  await page.goto(`http://127.0.0.1:5173/admin/connect/inbox/${row.id}`);
  await expect(page.getByLabel('Source payload', { exact: true })).toContainText('0.100001');
  await expect(page.getByRole('button', { name: 'Map document', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'View conflict evidence', exact: true }).click();
  await expect(page.getByLabel('Conflicting source payload', { exact: true })).toContainText('0.100002');
  await page.getByRole('dialog').getByRole('button', { name: 'Close', exact: true }).click();
  const meta = await (await context.request.get(base + `/connect/inbox/${row.id}`)).json(); expect(meta.conflict_count).toBe(1);
  expect((await context.request.post(base + `/connect/inbox/${row.id}/validate`, { headers, data: { version: meta.version } })).status()).toBe(409);
  const withdrawn = await post(`/connect/sources/${source.id}/receive`, message(source, code, 'B', 2, 'withdraw'));
  await page.goto(`http://127.0.0.1:5173/admin/connect/inbox/${withdrawn.id}`);
  await expect(page.getByRole('button', { name: 'Map document', exact: true })).toHaveCount(0);
  expect((await context.request.post(base + `/connect/inbox/${withdrawn.id}/validate`, { headers, data: { version: withdrawn.version } })).status()).toBe(409);
  await page.goto(`http://127.0.0.1:5173/admin/connect/inbox/${row.id}`);
  await expect(page.locator('.alert').filter({ hasText: /supersed/ })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Map document', exact: true })).toHaveCount(0);
});

test('real reviewed BOQ mapping preserves hierarchy and remains an unpublished draft', async ({ page, context }) => {
  test.setTimeout(120_000);
  const account = JSON.parse(readFileSync('../backend/tests/.data/browser-account.json', 'utf8'));
  expect((await context.request.post(base + '/auth/login', { headers, data: account })).ok()).toBe(true);
  expect((await context.request.patch(base + '/auth/preferences', { headers, data: { language: 'en', theme: 'light' } })).ok()).toBe(true);
  const code = 'BC-' + Date.now();
  async function get(path: string) { const response = await context.request.get(base + path); expect(response.ok()).toBe(true); return response.json(); }
  async function post(path: string, data: Record<string, unknown>) { const response = await context.request.post(base + path, { headers, data }); expect(response.ok(), await response.text()).toBe(true); return response.json(); }
  const unit = (await get('/master/uoms')).uoms.find((row: { code: string }) => row.code === 'pcs');
  const source = await post('/connect/sources', { code, name: 'Reviewed engineering gateway', source_system: code, source_org_id: 'org-1', reason: 'Authorized engineering acceptance' });
  const body = { ...message(source, code), document_type: 'boq', lines: [{ id: 'group-1', kind: 'group', name: 'Civil works' }, { id: 'item-1', kind: 'item', name: 'Concrete', qty: '0.100001' }] };
  const row = await post(`/connect/sources/${source.id}/receive`, body);
  await page.goto(`http://127.0.0.1:5173/admin/connect/inbox/${row.id}`);
  await page.getByRole('button', { name: 'Map document', exact: true }).click();
  const drawer = page.getByRole('dialog');
  await expect(drawer.getByRole('combobox', { name: 'Draft target', exact: true })).toHaveValue('boq');
  await drawer.getByLabel('Code', { exact: true }).fill(code);
  await drawer.getByLabel('Title', { exact: true }).fill('Civil works source mapping');
  await drawer.getByLabel('Project reference', { exact: true }).fill(code);
  await drawer.getByLabel('Reason', { exact: true }).fill('Reviewed exact scope and source hierarchy');
  const item = drawer.locator('section').filter({ has: page.getByRole('heading', { name: 'item-1', exact: true }) });
  await item.getByRole('combobox', { name: 'Parent group identity', exact: true }).selectOption('group-1');
  await item.getByRole('combobox', { name: 'Unit', exact: true }).selectOption(String(unit.id));
  await item.getByLabel('Budget unit price', { exact: true }).fill('1.000001');
  await drawer.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('button', { name: 'Validate mapping', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Create business draft', exact: true })).toBeVisible();
  expect((await get('/boq?q=' + code)).total).toBe(0);
  await page.getByRole('button', { name: 'Create business draft', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Open business draft', exact: true })).toBeVisible();
  const imported = await get(`/connect/inbox/${row.id}`), boq = await get(imported.target_route);
  expect(boq.status).toBe('draft'); expect(boq.effective_revision_id).toBeNull();
  expect(boq.lines[1].parent_key).toBe(boq.lines[0].key); expect(boq.lines[0].key).not.toBe('group-1');
  expect(boq.lines[1].qty).toBe('0.100001'); expect(boq.lines[1].budget_unit_price).toBe('1.000001');
  await page.getByRole('link', { name: 'Open business draft', exact: true }).click();
  await expect(page.getByRole('heading', { name: code, exact: true })).toBeVisible();
});

test('real metadata-only inbox user never receives raw payload or writes', async ({ page, context }) => {
  const account = JSON.parse(readFileSync('../backend/tests/.data/browser-account.json', 'utf8'));
  expect((await context.request.post(base + '/auth/login', { headers, data: account })).ok()).toBe(true);
  const suffix = crypto.randomUUID().replaceAll('-', '').slice(0, 12), code = 'CR-' + suffix;
  async function post(path: string, data: Record<string, unknown>) { const response = await context.request.post(base + path, { headers, data }); expect(response.ok()).toBe(true); return response.json(); }
  const source = await post('/connect/sources', { code, name: 'Metadata acceptance', source_system: code, source_org_id: 'org-1', reason: 'Authorized source' });
  const row = await post(`/connect/sources/${source.id}/receive`, message(source, code));
  const role = await post('/core/roles', { code: 'cr_' + suffix, name: { en: 'Inbox metadata reader' }, permissions: ['connect.read'], scope: 'all', active: true, reason: 'Read-only acceptance' });
  const login = 'cr_' + suffix, password = crypto.randomUUID() + 'Aa1!';
  await post('/core/users', { login, name: 'Inbox metadata reader', password, role_ids: [role.id], reason: 'Read-only acceptance' });
  expect((await context.request.post(base + '/auth/logout', { headers })).ok()).toBe(true);
  expect((await context.request.post(base + '/auth/login', { headers, data: { login, password } })).ok()).toBe(true);
  await post('/auth/password', { current_password: password, new_password: crypto.randomUUID() + 'Aa1!' });
  expect((await context.request.patch(base + '/auth/preferences', { headers, data: { language: 'en', theme: 'light' } })).ok()).toBe(true);
  const payloadRequests: string[] = [];
  page.on('request', request => { if (request.url().includes('/connect/inbox/') && request.url().endsWith('/payload')) payloadRequests.push(request.url()); });
  await page.goto('http://127.0.0.1:5173/admin/connect');
  await expect(page.getByRole('heading', { name: 'Document inbox', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Authorize source', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Deliver document', exact: true })).toHaveCount(0);
  await page.goto(`http://127.0.0.1:5173/admin/connect/inbox/${row.id}`);
  await expect(page.getByRole('heading', { name: code + ' · A', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page.getByLabel('Source payload', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Map document', exact: true })).toHaveCount(0);
  expect(payloadRequests).toEqual([]);
  expect((await context.request.get(base + `/connect/inbox/${row.id}/payload`)).status()).toBe(403);
  expect((await context.request.post(base + `/connect/sources/${source.id}/receive`, { headers, data: message(source, code) })).status()).toBe(403);
});
