import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { expect, it, vi } from 'vitest';
import { Attachments } from './Attachments';
import { LocaleProvider } from './i18n';
function wrap(write: boolean) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocaleProvider initialLanguage="en"><Attachments ownerType="settle.document" ownerId={5} write={write} /></LocaleProvider></QueryClientProvider>);
}
it('uploads supporting evidence with its document identity as multipart data', async () => {
  let sent: FormData | undefined;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
    if (init?.method === 'POST') { sent = init.body as FormData; return new Response('{"id":1}'); }
    return new Response('{"items":[],"can_download":false}');
  });
  wrap(true);
  const user = userEvent.setup();
  await user.upload(screen.getByLabelText('Upload'), new File(['Supporting evidence'], 'evidence.txt', { type: 'text/plain' }));
  await user.click(screen.getByRole('button', { name: 'Upload' }));
  await waitFor(() => expect(sent?.get('owner_type')).toBe('settle.document'));
  expect(sent?.get('owner_id')).toBe('5');
  expect((sent?.get('file') as File).name).toBe('evidence.txt');
});
it('hides downloads denied by the server and uploads on read-only documents', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{"items":[{"id":1,"filename":"evidence.txt","size":12}],"can_download":false}'));
  wrap(false);
  await screen.findByText('evidence.txt');
  expect(screen.queryByRole('button', { name: 'Download' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Upload')).not.toBeInTheDocument();
});
