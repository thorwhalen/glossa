// @vitest-environment jsdom
/**
 * The app driven through its routes, on two small invented languages served by a
 * fake `fetch`: what a click leads to, and what a chart lights up.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from './App';
import { useAudioStore } from './store/audio';

const segment = (s: string, segmentClass = 'consonant') => ({ segment: s, segmentClass });
const inventory = (iso: string, name: string, phonemes: object[]) => ({
  key: iso,
  iso,
  glottocode: null,
  inventoryId: iso,
  name,
  displayName: name,
  source: 'invented',
  phonemes,
});
const summary = (iso: string, name: string) => ({
  key: iso,
  iso,
  isPrimary: true,
  name,
  displayName: name,
  phonemeCount: 3,
});

const FILES: Record<string, unknown> = {
  'languages.json': {
    generatedAt: '',
    count: 2,
    languages: [summary('aaa', 'Aish'), summary('bbb', 'Beeish')],
  },
  'phoneme-index.json': { generatedAt: '', distinctSegments: 0, index: {} },
  // Only marked forms of t and e, no plain one; and no d at all.
  'inventories/aaa.json': inventory('aaa', 'Aish', [
    segment('t̪'),
    segment('m'),
    segment('eː', 'vowel'),
  ]),
  'inventories/bbb.json': inventory('bbb', 'Beeish', [segment('d'), segment('m')]),
  'lexicons/aaa.json': { iso: 'aaa', script: null, entries: [] },
  'grapheme-phoneme/aaa.json': {
    iso: 'aaa',
    mappings: [
      { grapheme: 'mm', phoneme: 'm', count: 5, examples: ['emme'] },
      // The tab shows nothing for a language with only a handful of pairs.
      ...[...'abcdfghijklnopqrstuvwxyz'].map((grapheme) => ({ grapheme, phoneme: 't̪', count: 4 })),
    ],
    examples: {},
  },
};

const play = vi.fn();
beforeEach(() => {
  // jsdom plays no sound.
  play.mockReset();
  useAudioStore.setState({ play });
  // jsdom has none, and the shell reads the colour scheme from it.
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal('fetch', async (url: string) => {
    const file = Object.keys(FILES).find((f) => url.endsWith(`/${f}`));
    return file
      ? new Response(JSON.stringify(FILES[file]))
      : new Response('', { status: 404 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(address: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[address]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

it('a click on a grapheme opens its panel over the Graphemes tab', async () => {
  const user = userEvent.setup();
  open('/lang/aaa');
  const tab = await screen.findByRole('tab', { name: 'Graphemes' });
  await vi.waitFor(() => expect((tab as HTMLButtonElement).disabled).toBe(false));
  await user.click(tab);
  await user.click(await screen.findByRole('button', { name: /mm/ }));
  const panel = await screen.findByRole('dialog', { name: 'Grapheme mm' });
  expect(within(panel).getByText(/emme/)).toBeTruthy();
  await user.click(within(panel).getByRole('button', { name: 'close' }));
  await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  // The page behind is the same one, still on its Graphemes tab.
  expect(screen.getByRole('button', { name: /mm/ })).toBeTruthy();
});

it('a click on a chart tile opens the sound the inventory has there', async () => {
  const user = userEvent.setup();
  open('/lang/aaa');
  await user.click(await screen.findByRole('button', { name: /^phoneme t \(/ }));
  expect((await screen.findByRole('dialog')).textContent).toContain('t̪');
});

it('the address of a grapheme opens on its panel', async () => {
  open('/lang/aaa/grapheme/mm');
  expect(await screen.findByRole('dialog', { name: 'Grapheme mm' })).toBeTruthy();
});

it('comparing lights a tile for a sound the inventory writes with a mark, and a click plays that sound', async () => {
  const user = userEvent.setup();
  open('/compare/aaa?with=bbb');
  // One consonant chart per language: the first is Aish's, the second Beeish's.
  const tile = async (name: RegExp, language: 0 | 1) =>
    (await screen.findAllByRole('button', { name }))[language];
  const lit = (el: HTMLElement) => !el.className.includes('text-neutral-300 ');
  const t = await tile(/^phoneme t \(/, 0);
  expect(lit(t)).toBe(true);
  expect(lit(await tile(/^phoneme t \(/, 1))).toBe(false);
  expect(lit(await tile(/^phoneme d \(/, 0))).toBe(false);
  expect(lit(await tile(/^phoneme d \(/, 1))).toBe(true);
  await user.click(t);
  expect(play).toHaveBeenCalledWith('t̪');
  const e = await tile(/^vowel e$/, 0);
  await user.click(e);
  expect(play).toHaveBeenLastCalledWith('eː');
});
