import { describe, expect, it, vi } from 'vitest';
import { api, ApiError } from './api';

describe('ERP HTTP boundary', () => {
  it('uses same-origin cookies and CSRF header, preserving decimal strings', async () => {
    const fetcher = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"amount":"0.333333"}'));
    expect(await api('/trade/sales', { method: 'POST', body: { amount: '0.333333' }, key: 'stable-key' })).toEqual({ amount: '0.333333' });
    const [path, init] = fetcher.mock.calls[0];
    expect(path).toBe('/api/v1/trade/sales');
    expect(init?.credentials).toBe('same-origin');
    expect(new Headers(init?.headers).get('X-ERP-Client')).toBe('web');
    expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('stable-key');
    expect(init?.body).toBe('{"amount":"0.333333"}');
  });
  it('reports version conflicts without retrying the mutation', async () => {
    const fetcher = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"error":{"code":"version_conflict","message":"Reload this document"}}', { status: 409 }));
    await expect(api('/trade/sales/1/submit', { method: 'POST', body: { version: 1 } })).rejects.toMatchObject({ status: 409, code: 'version_conflict' });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it('keeps FastAPI field errors readable', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"detail":[{"loc":["body","lines",0,"qty"],"msg":"Input should be greater than 0"}]}', { status: 422 }));
    await expect(api('/purchase/orders', { method: 'POST' })).rejects.toThrow('lines.0.qty: Input should be greater than 0');
    expect(ApiError).toBeDefined();
  });
});
