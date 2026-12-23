import { afterEach, expect, it, vi } from 'vitest';
import type { LanguageSummary } from '../schemas';
import { resolveSuggestions, SUGGESTED } from './suggested';

const row = (key: string, name: string, dialect?: string): LanguageSummary => ({
  key,
  iso: key.slice(0, 3),
  isPrimary: !key.includes('-'),
  name,
  displayName: dialect ? `${name} — ${dialect}` : name,
  phonemeCount: 40,
  ...(dialect && { dialect }),
});

/** The English rows as either PHOIBLE file gives them: the same names, other ids. */
const english = (british: string, american: string) => [
  row('eng-160', 'English'),
  row('eng-2515', 'English', 'English (Liverpool)'),
  row(british, 'English', 'English (RP)'),
  row(american, 'English (American)', 'Western and Mid-Western US; Southern California'),
  row('eng', 'English (New Zealand)', 'Pākehā'),
];
const others = SUGGESTED.filter((s) => typeof s === 'string').map((iso) => row(iso, iso));
const keys = (languages: LanguageSummary[]) => resolveSuggestions(languages).map((l) => l.key);

afterEach(() => vi.restoreAllMocks());

it.each([
  ['eng-2252', 'eng-2175'],
  ['eng-p7ec68', 'eng-peba87'],
])('finds both English variants when their keys are %s and %s', (british, american) => {
  const warn = vi.spyOn(console, 'warn');
  expect(keys([...english(british, american), ...others])).toEqual([
    british,
    american,
    ...others.map((l) => l.key),
  ]);
  expect(warn).not.toHaveBeenCalled();
});

it('suggests the primary English, once and aloud, when the variants are not there', () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
  expect(keys([row('eng', 'English (New Zealand)'), ...others])[0]).toBe('eng');
  expect(keys([row('eng', 'English (New Zealand)'), ...others])[1]).toBe('fra');
  expect(warn.mock.calls.flat().join()).toContain('"English" (English (RP))');
});

it('says which suggested language the data lacks', () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
  expect(keys(others)).not.toContain('eng');
  expect(warn.mock.calls.flat().join()).toContain('"eng"');
});
