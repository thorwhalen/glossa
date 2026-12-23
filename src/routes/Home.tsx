import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useLanguagesIndex } from '../hooks/useData';
import { useAudio } from '../hooks/useAudio';
import { IpaConsonantChart } from '../features/chart/IpaConsonantChart';
import { IpaVowelChart } from '../features/chart/IpaVowelChart';
import { resolveSuggestions } from '../lib/suggested';

export function Home() {
  const { data, isLoading, error } = useLanguagesIndex();
  const { play } = useAudio();
  const suggested = useMemo(
    () => (data ? resolveSuggestions(data.languages) : []),
    [data]
  );

  return (
    <main className="mx-auto max-w-5xl px-6 py-12">
      <header className="mb-12">
        <h1 className="text-4xl font-semibold tracking-tight">
          Phoneme ↔ Grapheme Explorer
        </h1>
        <p className="mt-2 text-neutral-600 dark:text-neutral-400">
          Browse the sound systems of the world's languages.
        </p>
      </header>

      <section className="mb-16">
        <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-neutral-500">
          The universal IPA chart
        </h2>
        <p className="mb-6 text-sm text-neutral-600 dark:text-neutral-400">
          Click any symbol to hear it. Pick a language below to see which
          segments it uses.
        </p>
        <div className="mb-10 rounded-lg border border-neutral-200 bg-white p-4 shadow-sm dark:border-neutral-800 dark:bg-neutral-900">
          <IpaConsonantChart onSelect={play} />
        </div>
        <div className="rounded-lg border border-neutral-200 bg-white p-4 shadow-sm dark:border-neutral-800 dark:bg-neutral-900">
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-neutral-500">
            Vowels
          </h3>
          <div className="flex justify-center">
            <IpaVowelChart onSelect={play} />
          </div>
        </div>
      </section>

      <section>
        <h2 className="mb-4 text-sm font-medium uppercase tracking-wide text-neutral-500">
          Try a language
        </h2>
        {isLoading && <p className="text-neutral-500">Loading…</p>}
        {error && (
          <p className="text-red-600">Error: {String(error)}</p>
        )}
        {data && (
          <>
            <ul className="mb-6 grid grid-cols-2 gap-2 sm:grid-cols-3">
              {suggested.map((lang) => {
                // For variant-specific suggestions, show the dialect in place
                // of the generic name so users can tell them apart at a glance.
                const label = lang.isPrimary
                  ? lang.name
                  : lang.dialect
                    ? `${lang.name} — ${lang.dialect}`
                    : lang.displayName;
                return (
                  <li key={lang.key}>
                    <Link
                      to={`/lang/${lang.key}`}
                      className="block rounded-md border border-neutral-200 bg-white px-4 py-3 shadow-sm transition hover:border-accent hover:shadow-md dark:border-neutral-800 dark:bg-neutral-900"
                    >
                      <span className="block truncate font-medium">
                        {label}
                      </span>
                      <span className="mt-1 block text-xs text-neutral-500">
                        {lang.iso} · {lang.phonemeCount} phonemes
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
            <Link
              to="/languages"
              className="inline-flex items-center gap-2 text-sm font-medium text-accent hover:underline"
            >
              Browse all {data.count.toLocaleString()} inventories →
            </Link>
          </>
        )}
      </section>
    </main>
  );
}
