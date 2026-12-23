"""WikiPron source adapter.

Downloads per-language WikiPron TSVs from the CUNY-CL/wikipron repo, then
emits per-language lexicons and a simple 1-to-1 grapheme→phoneme alignment
summary.

Files on the remote are named `<iso-639-3>_<script>[_<dialect>]_<broad|narrow>[_filtered].tsv`
(e.g. `eng_latn_us_broad.tsv`, `deu_latn_narrow.tsv`). Each line is
`word\\tspace-separated-IPA`. `broad` ≡ phonemic (slashes), `narrow` ≡
phonetic (brackets).

For v1 we only pull the 15 "suggested" languages surfaced on the landing
page. We list the remote directory via the GitHub contents API, then filter
to files whose ISO matches our target set.

Reference: https://github.com/CUNY-CL/wikipron  (Apache 2.0)
"""
from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from tqdm import tqdm

# ISO 639-3 codes we pull WikiPron lexicons for — must stay in sync with
# src/lib/suggested.ts SUGGESTED.
SUGGESTED_ISOS = [
    "eng",
    "fra",
    "spa",
    "deu",
    "ita",
    "jpn",
    "kor",
    "cmn",
    "arb",
    "rus",
    "hin",
    "por",
    "nld",
    "tur",
    "pol",
    "swe",
    "hrv",
    "srp",  # Serbian — WikiPron has both _cyrl_ and _latn_; we merge them
    # so the bipartite graph shows both scripts mapping to one phoneme set.
]

# WikiPron labels its IPA variants narrow (phonetic) vs broad (phonemic).
_KINDS = ("narrow", "broad")

# WikiPron groups some languages under macrolanguage codes. Where PHOIBLE
# distinguishes languages that WikiPron merges, we spell out the remapping:
# target_iso → list of (source_file_iso, allowed_scripts | None) pairs.
# None = accept all scripts for that source iso.
# Examples:
#   Croatian (hrv): WikiPron has only `hbs_*` Serbo-Croatian TSVs. Restrict to
#     Latin since Croatian isn't normally written in Cyrillic.
#   Serbian (srp): same `hbs_*` source but keep both scripts — that's the
#     interesting data point (same phoneme set, two script systems).
_ISO_REMAPS: dict[str, list[tuple[str, frozenset[str] | None]]] = {
    "hrv": [("hbs", frozenset({"latn"}))],
    "srp": [("hbs", frozenset({"cyrl"}))],  # Cyrillic only — Latin goes to hrv
}

# Reverse: source_iso → list of (target_iso, script_filter).
_SOURCE_TO_TARGETS: dict[str, list[tuple[str, frozenset[str] | None]]] = {}
for tgt, sources in _ISO_REMAPS.items():
    for src_iso, scripts in sources:
        _SOURCE_TO_TARGETS.setdefault(src_iso, []).append((tgt, scripts))

_GITHUB_LIST_URL = (
    "https://api.github.com/repos/CUNY-CL/wikipron/contents/data/scrape/tsv"
)
_RAW_URL = (
    "https://raw.githubusercontent.com/CUNY-CL/wikipron/master/"
    "data/scrape/tsv/{filename}"
)

# Sampling cap per language (after shuffling if larger).
MAX_ENTRIES_PER_LANG = 2000
# Examples per phoneme in the alignment summary.
MAX_EXAMPLES_PER_PHONEME = 5
MAX_EXAMPLES_PER_EDGE = 8


def _list_remote_tsvs(session: requests.Session) -> list[str]:
    """Ask GitHub's contents API for every TSV filename in the scrape dir."""
    r = session.get(_GITHUB_LIST_URL, timeout=60)
    r.raise_for_status()
    return [item["name"] for item in r.json() if item["name"].endswith(".tsv")]


def _parse_filename(filename: str) -> tuple[str, str, str] | None:
    """Return (iso, script, kind) from an unfiltered `iso_script_..._kind.tsv`
    filename, else None. Script can be multi-char ('latn', 'cyrl', …).
    Some filenames have dialect suffixes between script and kind (e.g.
    `eng_latn_us_broad.tsv`); we ignore those for grouping.
    """
    if filename.endswith("_filtered.tsv"):
        return None
    stem = filename[: -len(".tsv")]
    bits = stem.split("_")
    if len(bits) < 3:
        return None
    iso = bits[0]
    script = bits[1]
    kind = bits[-1]
    if kind not in _KINDS:
        return None
    return iso, script, kind


def _targets_for_source(iso: str, script: str) -> list[str]:
    """Which of our SUGGESTED_ISOS should receive entries from this source file?

    Direct match: iso is in SUGGESTED_ISOS → return [iso].
    Remapped match: iso is a source for one or more target ISOs → return those
    whose script filter matches.
    """
    out: list[str] = []
    if iso in SUGGESTED_ISOS:
        out.append(iso)
    for tgt, script_filter in _SOURCE_TO_TARGETS.get(iso, []):
        if script_filter is None or script in script_filter:
            out.append(tgt)
    return out


def _is_wanted(filename: str) -> bool:
    """True if this TSV maps to at least one target ISO."""
    parts = _parse_filename(filename)
    if parts is None:
        return False
    iso, script, _ = parts
    return bool(_targets_for_source(iso, script))


def fetch(cache_dir: Path) -> Path:
    """Download the suggested-language TSVs into `cache_dir/wikipron/`.

    Returns the wikipron/ directory path.
    """
    root = cache_dir / "wikipron"
    root.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    try:
        all_names = _list_remote_tsvs(session)
    except requests.RequestException as e:
        raise SystemExit(f"failed to list wikipron TSVs: {e}") from e

    wanted = sorted(n for n in all_names if _is_wanted(n))
    if not wanted:
        raise SystemExit("no wikipron files matched the suggested ISOs")

    for filename in tqdm(wanted, desc="wikipron"):
        target = root / filename
        if target.exists() and target.stat().st_size > 0:
            continue
        url = _RAW_URL.format(filename=filename)
        try:
            r = session.get(url, timeout=60)
        except requests.RequestException as e:
            print(f"  ! {filename}: {e}")
            continue
        if not r.ok:
            print(f"  ! {filename}: HTTP {r.status_code}")
            continue
        target.write_bytes(r.content)

    # Clean up any stale .missing sentinels from earlier probe-based runs.
    for stale in root.glob("*.missing"):
        stale.unlink()

    return root


def _parse_tsv(path: Path, kind: str) -> list[dict[str, Any]]:
    """Parse a single TSV into a list of LexiconEntry-shaped dicts.

    `kind` is the filename's last token ("broad" or "narrow"), which maps
    directly onto the LexiconEntry.kind enum.
    """
    entries: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            word = parts[0].strip()
            ipa = parts[1].strip()
            if not word or not ipa:
                continue
            segments = [s for s in ipa.split(" ") if s]
            if not segments:
                continue
            entries.append(
                {
                    "word": word,
                    "pronunciation": segments,
                    "kind": kind,  # "narrow" | "broad"
                }
            )
    return entries


def parse(raw_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Walk raw_path/*.tsv → {target_iso: [LexiconEntry]} (sampled & capped).

    Each source TSV may feed multiple target ISOs via `_ISO_REMAPS` (e.g.
    `hbs_latn_broad.tsv` feeds both hrv and srp).
    """
    rng = random.Random(0xC0FFEE)
    per_iso: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for tsv in sorted(raw_path.glob("*.tsv")):
        parts = _parse_filename(tsv.name)
        if parts is None:
            continue
        src_iso, script, kind = parts
        targets = _targets_for_source(src_iso, script)
        if not targets:
            continue
        entries = _parse_tsv(tsv, kind)
        for target_iso in targets:
            per_iso[target_iso].extend(entries)

    # Cap per language.
    capped: dict[str, list[dict[str, Any]]] = {}
    for iso, entries in per_iso.items():
        if len(entries) > MAX_ENTRIES_PER_LANG:
            rng.shuffle(entries)
            entries = entries[:MAX_ENTRIES_PER_LANG]
        capped[iso] = entries
    return capped


def _build_alignment(
    iso: str,
    entries: list[dict[str, Any]],
    out_dir: Path,
) -> dict[str, Any]:
    """1-to-1 grapheme↔phoneme counts + examples.

    Reconciliation pass: WikiPron phoneme symbols are canonicalized to the
    PHOIBLE inventory's segments where possible (see reconcile.py), so
    Mapping graph edges point at segments that actually show up on the
    IPA chart. Prosodic markers (stress, liaison) are dropped before
    alignment.

    Grapheme segmentation: when a per-language grapheme inventory exists
    under `data-prep/grapheme-inventories/{iso}.json`, words are segmented
    into multi-character graphemes (e.g. English `sh`, French `eau`,
    German `sch`) via greedy longest-match with backtracking. Words that
    fail to segment cleanly contribute no edges — better silence than
    bogus 1-char edges like `s→ʃ` + `h→ʃ` for English "sh". Languages
    without an inventory fall back to v0 single-char len-match alignment.
    See issue #1.
    """
    from ..reconcile import (
        best_example_key,
        build_canonicalizer,
        load_grapheme_inventory,
        load_inventory_segments,
        segment_word,
        strip_prosody,
    )

    inv_segments = load_inventory_segments(out_dir, iso)
    canonicalize = build_canonicalizer(inv_segments) if inv_segments else None
    inv_exact = set(inv_segments) if inv_segments else set()
    grapheme_inv = load_grapheme_inventory(iso)
    # Example-ordering key: frequency-aware when wordfreq knows the
    # language, else fall back to (shortest-first, alphabetical).
    freq_key = best_example_key(iso)
    fallback_key = lambda w: (len(w), w)
    example_key = freq_key or fallback_key

    def canon(ph: str) -> tuple[str, bool]:
        """Return (canonical_phoneme, in_inventory)."""
        if canonicalize is None:
            return ph, False
        mapped = canonicalize(ph)
        if mapped is not None:
            return mapped, True
        return ph, ph in inv_exact

    pair_counts: Counter[tuple[str, str]] = Counter()
    examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    phoneme_words: dict[str, list[dict[str, Any]]] = defaultdict(list)
    edge_words: dict[tuple[str, str], list[str]] = defaultdict(list)
    orphan_phonemes: set[str] = set()
    segment_attempts = 0
    segment_successes = 0

    for e in entries:
        word = e["word"]
        raw_segs = strip_prosody(e["pronunciation"])
        segs = []
        for s in raw_segs:
            c, in_inv = canon(s)
            if not in_inv and c == s:
                orphan_phonemes.add(s)
            segs.append(c)

        # Produce alignment pairs. Two paths:
        #   (1) We have a grapheme inventory for this language → use the
        #       segmenter; skip when it fails (prefer silence over wrong).
        #   (2) No inventory → v0 len-match. Coarse but harmless on the
        #       languages where orthography is roughly 1:1.
        aligned: list[tuple[str, str]] | None = None
        if grapheme_inv is not None:
            segment_attempts += 1
            aligned = segment_word(word, segs, grapheme_inv)
            if aligned is not None:
                segment_successes += 1
        else:
            # v0 fallback for languages without a grapheme inventory.
            # casefold(): len may change (e.g. German ß → ss), so guard
            # against the length diverging after normalization.
            folded = word.casefold()
            if len(folded) == len(segs):
                aligned = list(zip(folded, segs))

        if aligned is not None:
            for gr, ph in aligned:
                pair_counts[(gr, ph)] += 1
                edge_words[(gr, ph)].append(word)
        for ph in set(segs):
            phoneme_words[ph].append({"word": word, "ipa": segs})

    if grapheme_inv is not None and segment_attempts:
        pct = 100 * segment_successes / segment_attempts
        print(
            f"  [{iso}] segmenter: {segment_successes}/{segment_attempts}"
            f" ({pct:.0f}%) words segmented"
        )

    for ph, items in phoneme_words.items():
        items.sort(key=lambda x: example_key(x["word"]))
        examples[ph] = items[:MAX_EXAMPLES_PER_PHONEME]

    # Dedupe + pick the most recognizable per edge. Plain strings (not
    # objects) because the IPA is redundant with the edge key itself.
    edge_examples: dict[str, list[str]] = {}
    for (g, p), words in edge_words.items():
        uniq = sorted(set(words), key=example_key)
        edge_examples[f"{g}|{p}"] = uniq[:MAX_EXAMPLES_PER_EDGE]

    mappings = [
        {
            "grapheme": g,
            "phoneme": p,
            "count": c,
            "examples": edge_examples.get(f"{g}|{p}", [])[:3],
        }
        for (g, p), c in pair_counts.most_common()
    ]
    return {
        "iso": iso,
        "mappings": mappings,
        "examples": examples,
        "edgeExamples": edge_examples,
        "orphanPhonemes": sorted(orphan_phonemes),
    }


def emit(parsed: dict[str, list[dict[str, Any]]], out: Path) -> None:
    """Write lexicons/, grapheme-phoneme/, and lexicons-index.json."""
    out.mkdir(parents=True, exist_ok=True)
    lex_dir = out / "lexicons"
    lex_dir.mkdir(exist_ok=True)
    gp_dir = out / "grapheme-phoneme"
    gp_dir.mkdir(exist_ok=True)

    now = datetime.now(timezone.utc).isoformat()
    index_items: list[dict[str, Any]] = []

    for iso in sorted(parsed):
        entries = parsed[iso]
        if not entries:
            continue

        # --- lexicon ---
        lex_payload = {
            "iso": iso,
            "script": None,
            "entries": entries,
        }
        (lex_dir / f"{iso}.json").write_text(
            json.dumps(lex_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # --- grapheme→phoneme summary (reconciled against PHOIBLE) ---
        gp_payload = _build_alignment(iso, entries, out)
        (gp_dir / f"{iso}.json").write_text(
            json.dumps(gp_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        narrow = sum(1 for e in entries if e["kind"] == "narrow")
        broad = sum(1 for e in entries if e["kind"] == "broad")
        index_items.append(
            {
                "iso": iso,
                "entryCount": len(entries),
                "narrow": narrow,
                "broad": broad,
                "distinctPhonemes": len(gp_payload["examples"]),
                "alignmentPairs": len(gp_payload["mappings"]),
            }
        )

    (out / "lexicons-index.json").write_text(
        json.dumps(
            {
                "generatedAt": now,
                "count": len(index_items),
                "lexicons": index_items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"wrote lexicons/       ({len(index_items)} files)\n"
        f"wrote grapheme-phoneme/ ({len(index_items)} files)\n"
        f"wrote lexicons-index.json"
    )
