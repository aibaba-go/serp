import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { Login } from './Auth';
import { LocaleProvider } from './i18n';

it('shows sign-in errors and never places the password into browser storage', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"error":{"code":"unauthenticated","message":"Invalid login or password"}}', { status: 401 }));
  const signedIn = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><LocaleProvider initialLanguage="en"><Login onSignedIn={signedIn} /></LocaleProvider></QueryClientProvider>);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText('Account'), 'tester');
  await user.type(screen.getByLabelText('Password'), 'PrivateTestOnly');
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Invalid login or password');
  expect(signedIn).not.toHaveBeenCalled();
  expect(window.localStorage.length).toBe(0);
});
