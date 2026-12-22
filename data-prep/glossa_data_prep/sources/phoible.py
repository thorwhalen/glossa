"""PHOIBLE 2.0 source adapter.

Downloads the canonical `phoible.csv.zip`, unzips it to `phoible.csv` (~2000 languages, ~3000 inventories) and
emits:

    out/languages.json         — index of all distinct languages
    out/inventories/{iso}.json — per-language phoneme inventory

We prefer one inventory per ISO 639-3 code as primary (see `_primaries`)
for v1; the UI can surface inventory choice later.

Reference: https://phoible.org/  (CC BY-SA 3.0)
"""
from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from tqdm import tqdm

# Canonical CSV, zipped (the repo no longer ships it unzipped) — from the PHOIBLE dev repo on GitHub
PHOIBLE_CSV_URL = (
    "https://raw.githubusercontent.com/phoible/dev/master/data/phoible.csv.zip"
)
_CSV_NAME = "phoible.csv"

# PHOIBLE feature columns — everything after "source" is a binary/ternary feature
_NON_FEATURE_COLUMNS = {
    "InventoryID",
    "Glottocode",
    "ISO6393",
    "LanguageName",
    "SpecificDialect",
    "GlyphID",
    "Phoneme",
    "Allophones",
    "Marginal",
    "SegmentClass",
    "Source",
}


def _inventory_id(raw) -> str:
    """An inventory id as text: PHOIBLE's ids are strings now (``p0018e``)."""
    return str(raw).strip()


def _dialect(raw) -> str | None:
    """A ``SpecificDialect`` cell as text, ``None`` when empty."""
    return raw.strip() or None if isinstance(raw, str) else None


def _carried_over(previous: dict, rows: dict[str, dict]) -> str | None:
    """The id in ``rows`` of the inventory a previous run wrote as primary, if it can be told.

    By id; else (ids changed form between releases) by source and dialect, narrowed by
    language name, then by the exact set of segments, while more than one is left.
    """
    if (old_id := str(previous.get("inventoryId"))) in rows:
        return old_id
    left = [i for i, r in rows.items() if (r["source"], r["dialect"]) == (previous.get("source"), previous.get("dialect"))]
    for field, old in (
        ("name", previous.get("name")),
        ("segments", {p.get("segment") for p in previous.get("phonemes", [])}),
    ):
        if len(left) > 1:
            left = [i for i in left if rows[i][field] == old]
    return left[0] if len(left) == 1 else None


def _primaries(df: pd.DataFrame, inv_dir: Path) -> set[str]:
    """The primary inventory id of each ISO code.

    In order:

    1. the previous primary (``inv_dir/{iso}.json``, from the last run into the same
       folder) while it can be told apart (:func:`_carried_over`), so ``/lang/{iso}``
       keeps meaning the same variant; an ISO that loses it is printed.
    2. else the inventory with the most rows;
    3. among equals, one that names no specific dialect;
    4. then the smallest id, so that a run is reproducible.
    """
    chosen: set[str] = set()
    for iso, group in df.groupby("ISO6393"):
        rows = {
            _inventory_id(inv_id): {
                "n": len(g),
                "source": f"PHOIBLE:{g.iloc[0]['Source']}",
                "dialect": _dialect(g.iloc[0]["SpecificDialect"]),
                "name": str(g.iloc[0]["LanguageName"]),
                "segments": {str(p) for p in g["Phoneme"]},
            }
            for inv_id, g in group.groupby("InventoryID")
        }
        previous_file = inv_dir / f"{iso}.json"
        if previous_file.is_file():
            if kept := _carried_over(json.loads(previous_file.read_text(encoding="utf-8")), rows):
                chosen.add(kept)
                continue
            print(f"primary of {iso!r} changes: the previous one is gone or ambiguous")
        chosen.add(min(rows, key=lambda i: (-rows[i]["n"], rows[i]["dialect"] is not None, i)))
    return chosen


def fetch(cache_dir: Path, *, url: str = PHOIBLE_CSV_URL) -> Path:
    """Download the zipped PHOIBLE CSV and unzip it to ``cache_dir/phoible.csv`` (cached)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / _CSV_NAME
    if target.exists() and target.stat().st_size > 1_000_000:
        return target
    archive = cache_dir / f"{_CSV_NAME}.zip"
    print(f"Downloading PHOIBLE → {archive}")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        with archive.open("wb") as f:
            for chunk in tqdm(
                r.iter_content(chunk_size=1 << 15),
                total=(total // (1 << 15)) if total else None,
                unit="chunk",
            ):
                f.write(chunk)
    partial = target.with_suffix(".csv.part")  # never leave a half-written csv that looks cached
    with zipfile.ZipFile(archive) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"expected one csv in {archive}, found {z.namelist()}")
        with z.open(names[0]) as src, partial.open("wb") as out:
            shutil.copyfileobj(src, out)
    partial.replace(target)
    archive.unlink()
    return target


def parse(raw_path: Path) -> pd.DataFrame:
    """Load the PHOIBLE CSV into a DataFrame."""
    df = pd.read_csv(raw_path, low_memory=False)
    # 'nan' is Min Nan's ISO 639-3 code, which read_csv takes for a missing value
    df["ISO6393"] = pd.read_csv(
        raw_path, usecols=["ISO6393"], keep_default_na=False, na_values=["", "NA"]
    )["ISO6393"]
    # Normalize a few columns
    df["Marginal"] = df["Marginal"].fillna(False).astype(bool)
    df["SegmentClass"] = df["SegmentClass"].fillna("other").str.lower()
    # Allophones are space-separated segments or NaN
    df["Allophones"] = df["Allophones"].fillna("")
    return df


def emit(df: pd.DataFrame, out: Path) -> None:
    """Write languages.json + inventories/{key}.json.

    Which inventory of a language is primary is chosen by :func:`_primaries`: the previous
    one while it exists, else the largest (ties: no specific dialect, then id).

    PHOIBLE often has multiple inventories per ISO 639-3 code (e.g. English
    has 7 covering RP, American, NZ, Tyneside, etc.). We surface ALL of them
    so the user can find "American English" by name. Keying:

    - `key = iso`                 for the *primary* inventory of
                                  that ISO. Keeps `/lang/eng` pointing at
                                  the canonical variant.
    - `key = "{iso}-{invId}"`     for all other inventories of that ISO.

    Each inventory file is at `inventories/{key}.json`.
    """
    out.mkdir(parents=True, exist_ok=True)
    inv_dir = out / "inventories"
    inv_dir.mkdir(exist_ok=True)

    feature_cols = [c for c in df.columns if c not in _NON_FEATURE_COLUMNS]

    primary_inv_ids = _primaries(df, inv_dir)  # reads the previous run before it is overwritten

    def _key_for(iso: str, inv_id) -> str:
        return iso if inv_id in primary_inv_ids else f"{iso}-{inv_id}"

    def _display_name(lang_name: str, dialect: str | None) -> str:
        if dialect and dialect.strip() and dialect.strip() != lang_name:
            return f"{lang_name} — {dialect.strip()}"
        return lang_name

    # --- languages.json: one entry per (iso, inventoryId) ---
    # Keep this file slim — it's the landing-page blocker and gets downloaded
    # by every first-time visitor. Drop nullable fields rather than writing
    # `null`s, and skip fields the UI doesn't read (inventoryId, family,
    # macroarea, latitude, longitude, sources — the per-inventory file has
    # them when needed). See README "Data pipeline" for the schema contract.
    languages: list[dict[str, Any]] = []
    for (iso, inv_id), grp in df.groupby(["ISO6393", "InventoryID"]):
        if not isinstance(iso, str) or not iso:
            continue
        row0 = grp.iloc[0]
        dialect = (
            str(row0["SpecificDialect"]).strip()
            if isinstance(row0["SpecificDialect"], str)
            and row0["SpecificDialect"].strip()
            else None
        )
        glottocode = (
            row0["Glottocode"]
            if isinstance(row0["Glottocode"], str) and row0["Glottocode"]
            else None
        )
        name = str(row0["LanguageName"])
        entry: dict[str, Any] = {
            "key": _key_for(iso, _inventory_id(inv_id)),
            "iso": iso,
            "isPrimary": bool(_inventory_id(inv_id) in primary_inv_ids),
            "name": name,
            "displayName": _display_name(name, dialect),
            "phonemeCount": int(len(grp)),
        }
        if dialect:
            entry["dialect"] = dialect
        if glottocode:
            entry["glottocode"] = glottocode
        languages.append(entry)
    # Sort: primary first within each language name group, then alphabetical.
    languages.sort(key=lambda r: (r["name"].lower(), not r["isPrimary"], r["key"]))

    # Compact JSON (no indent) — this file is not human-read and the saved
    # whitespace is another ~30% off the wire size.
    (out / "languages.json").write_text(
        json.dumps(
            {
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "count": len(languages),
                "languages": languages,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    print(f"wrote languages.json  ({len(languages)} inventories)")

    # --- phoneme-index.json (segment → [iso]) ---
    # Keyed by ISO (not inventory) — cross-linguistic rarity counts.
    phoneme_to_isos: dict[str, set[str]] = {}
    for (iso, _inv_id), grp in df.groupby(["ISO6393", "InventoryID"]):
        if not isinstance(iso, str) or not iso:
            continue
        for seg in set(grp["Phoneme"]):
            phoneme_to_isos.setdefault(str(seg), set()).add(iso)
    phoneme_to_isos_list = {k: sorted(v) for k, v in phoneme_to_isos.items()}
    (out / "phoneme-index.json").write_text(
        json.dumps(
            {
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "distinctSegments": len(phoneme_to_isos_list),
                "index": phoneme_to_isos_list,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(
        f"wrote phoneme-index.json ({len(phoneme_to_isos_list)} distinct segments)"
    )

    # --- inventories/{key}.json ---
    written, wanted = 0, set()
    for (iso, inv_id), grp in tqdm(
        df.groupby(["ISO6393", "InventoryID"]),
        desc="inventories",
        total=df[["ISO6393", "InventoryID"]].drop_duplicates().shape[0],
    ):
        if not isinstance(iso, str) or not iso:
            continue
        row0 = grp.iloc[0]
        dialect = (
            str(row0["SpecificDialect"]).strip()
            if isinstance(row0["SpecificDialect"], str)
            and row0["SpecificDialect"].strip()
            else None
        )
        phonemes: list[dict[str, Any]] = []
        for _, r in grp.iterrows():
            feats = {
                col: r[col]
                for col in feature_cols
                if isinstance(r[col], str) and r[col] not in ("0",)
            }
            phonemes.append(
                {
                    "segment": str(r["Phoneme"]),
                    "marginal": bool(r["Marginal"]),
                    "allophones": (
                        [a for a in str(r["Allophones"]).split() if a]
                        if r["Allophones"]
                        else []
                    ),
                    "features": feats,
                    "segmentClass": str(r["SegmentClass"]),
                }
            )
        payload = {
            "key": _key_for(iso, _inventory_id(inv_id)),
            "iso": iso,
            "glottocode": (
                row0["Glottocode"]
                if isinstance(row0["Glottocode"], str) and row0["Glottocode"]
                else None
            ),
            "inventoryId": _inventory_id(inv_id),
            "isPrimary": bool(_inventory_id(inv_id) in primary_inv_ids),
            "name": str(row0["LanguageName"]),
            "dialect": dialect,
            "displayName": _display_name(str(row0["LanguageName"]), dialect),
            "source": f"PHOIBLE:{row0['Source']}",
            "phonemes": phonemes,
        }
        wanted.add(f"{_key_for(iso, _inventory_id(inv_id))}.json")
        (inv_dir / f"{_key_for(iso, _inventory_id(inv_id))}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        written += 1
    for stale in inv_dir.glob("*.json"):  # keys of an older PHOIBLE release
        if stale.name not in wanted:
            stale.unlink()
    print(f"wrote inventories/    ({written} files)")
