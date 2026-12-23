import { chromium, expect } from '../erp/frontend/node_modules/@playwright/test/index.mjs';

let input = '';
for await (const chunk of process.stdin) input += chunk;
const account = JSON.parse(input);
input = '';
const origin = 'https://mrp.antshop.work';
let stage = 'browser launch';
let browser;
try {
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const page = await context.newPage();
  const pageErrors = [];
  const failedApi = [];
  page.on('pageerror', error => pageErrors.push(error.name));
  page.on('response', response => {
    if (response.url().startsWith(origin + '/api/') && response.status() >= 400 && !(response.status() === 401 && response.url().endsWith('/auth/me'))) {
      failedApi.push({ path: new URL(response.url()).pathname, status: response.status() });
    }
  });
  stage = 'Chinese default login';
  await page.goto(origin + '/admin/');
  await expect(page.getByRole('heading', { name: '登录', exact: true })).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('lang', 'zh');
  await page.getByLabel('账号', { exact: true }).fill(account.login);
  await page.getByLabel('密码', { exact: true }).fill(account.password);
  const [loginResponse] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/auth/login') && response.ok()),
    page.getByRole('button', { name: '登录', exact: true }).click(),
  ]);
  const signedIn = await loginResponse.json();
  expect(signedIn.user.must_change_password).toBe(true);
  const cookies = await context.cookies();
  expect(cookies.some(cookie => cookie.name === 'erp_session' && cookie.httpOnly && cookie.secure && cookie.sameSite === 'Strict')).toBe(true);
  stage = 'required first password change';
  await expect(page.getByText('首次登录需要修改密码', { exact: true })).toBeVisible();
  await page.getByLabel('当前密码', { exact: true }).fill(account.password);
  await page.getByLabel('新密码', { exact: true }).fill(account.newPassword);
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/auth/password') && response.ok()),
    page.getByRole('button', { name: '保存', exact: true }).click(),
  ]);
  await expect(page.getByRole('heading', { name: /你的业务应用/ })).toBeVisible();
  const me = await (await context.request.get(origin + '/api/v1/auth/me')).json();
  expect(me.user.must_change_password).toBe(false);
  expect(me.user.language).toBe('zh');
  expect(me.modules.map(module => module.id).sort()).toEqual(['ANALYTICS', 'CORE', 'MASTER', 'PURCHASE', 'SETTLE', 'STOCK', 'TRADE']);
  await page.screenshot({ path: 'temp/erp-deployed-home-zh.png', fullPage: true });
  stage = 'locale and theme persistence';
  for (const [name, language] of [['EN', 'en'], ['ไทย', 'th'], ['中文', 'zh']]) {
    await Promise.all([
      page.waitForResponse(response => response.url().endsWith('/auth/preferences') && response.ok()),
      page.getByRole('button', { name, exact: true }).click(),
    ]);
    await expect(page.locator('html')).toHaveAttribute('lang', language);
  }
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/auth/preferences') && response.ok()),
    page.getByRole('button', { name: '深色模式', exact: true }).click(),
  ]);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/auth/preferences') && response.ok()),
    page.getByRole('button', { name: '浅色模式', exact: true }).click(),
  ]);
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  const routes = [['products', '/master/products'], ['sales', '/trade/sales'], ['purchase', '/purchase/orders'],
    ['stock', '/stock/balances'], ['settle', '/settle/sources'], ['analytics', '/analytics/overview'], ['people', '/core/users']];
  for (const [route, endpoint] of routes) {
    stage = 'business page ' + route;
    const [response] = await Promise.all([
      page.waitForResponse(response => response.url().startsWith(origin + '/api/v1' + endpoint) && response.ok()),
      page.goto(origin + '/admin/' + route),
    ]);
    expect(response.status()).toBe(200);
    await expect(page.getByText('此应用未安装或你没有访问权限', { exact: true })).toHaveCount(0);
  }
  stage = 'mobile layout and unauthorized route';
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + '/admin/');
  await expect(page.getByRole('heading', { name: /你的业务应用/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBe(true);
  await page.screenshot({ path: 'temp/erp-deployed-mobile-zh.png', fullPage: true });
  await page.goto(origin + '/admin/not-installed');
  await expect(page.getByText('此应用未安装或你没有访问权限', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage).some(key => /password|token|credential/i.test(key)))).toBe(false);
  stage = 'logout and session revocation';
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.getByRole('button', { name: '退出登录', exact: true }).click();
  await expect(page.getByRole('heading', { name: '登录', exact: true })).toBeVisible();
  expect((await context.request.get(origin + '/api/v1/auth/me')).status()).toBe(401);
  expect(pageErrors).toEqual([]);
  expect(failedApi).toEqual([]);
  console.log(JSON.stringify({ ok: true, secureCookie: true, chineseDefault: true, requiredPasswordChange: true,
    modules: me.modules.length, businessPages: routes.length, threeLanguages: true, bothThemes: true,
    mobileLayout: true, unauthorizedRoute: true, logoutRevokesSession: true, pageErrors, failedApi }));
} catch (error) {
  console.error(JSON.stringify({ ok: false, stage, error: error.name }));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
}
