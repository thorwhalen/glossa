import type { LanguageSummary } from '../schemas';

/**
 * A language to suggest on the landing page: an ISO code for its primary inventory,
 * or the inventory of one variant, told apart by what PHOIBLE calls it. Never by its
 * key: the ids in keys like `eng-2252` change with the PHOIBLE file the data is made from.
 */
export type Suggestion =
  | string
  | { iso: string; name: string; dialect?: string };

// Keep the ISO set in sync with data-prep/.../wikipron.py SUGGESTED_ISOS.
export const SUGGESTED: readonly Suggestion[] = [
  { iso: 'eng', name: 'English', dialect: 'English (RP)' },
  { iso: 'eng', name: 'English (American)' },
  'fra',
  'spa',
  'deu',
  'ita',
  'jpn',
  // 'kor' omitted — WikiPron's Hangul alignment produces ~1 usable pair;
  // Mapping & Graphemes tabs would show the empty-state placeholder. Still
  // reachable via search if someone wants the phoneme inventory.
  'cmn',
  'arb',
  'rus',
  'hin',
  'por',
  'nld',
  'tur',
  'pol',
  'swe',
  'hrv',
  'srp',
];

/**
 * The inventories to suggest, each once. A variant the data does not have gives way to
 * the primary inventory of its language, so the language itself never goes missing.
 */
export function resolveSuggestions(
  languages: readonly LanguageSummary[],
  suggestions: readonly Suggestion[] = SUGGESTED
): LanguageSummary[] {
  const found = new Set<LanguageSummary>();
  for (const s of suggestions) {
    const wanted = typeof s === 'string' ? null : s;
    const iso = wanted?.iso ?? s;
    const variant =
      wanted &&
      languages.find(
        (l) =>
          l.iso === wanted.iso &&
          l.name === wanted.name &&
          (wanted.dialect === undefined || l.dialect === wanted.dialect)
      );
    if (wanted && !variant) {
      console.warn(`No "${wanted.name}" (${wanted.dialect ?? 'any dialect'}) to suggest`);
    }
    const lang = variant ?? languages.find((l) => l.iso === iso && l.isPrimary);
    if (lang) found.add(lang);
    else console.warn(`No inventory for the suggested language "${iso}"`);
  }
  return [...found];
}
