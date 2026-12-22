"""PHOIBLE's emit with its current string inventory ids (glossa#12)."""
import json

import pandas as pd

from glossa_data_prep.sources.phoible import _primaries, emit, parse


def _frame(tmp_path):
    rows = []
    for inv, iso, n in [("p00001", "aaa", 3), ("p00002", "aaa", 2), ("p00003", "bbb", 1)]:
        for k in range(n):
            rows.append(
                {
                    "InventoryID": inv,
                    "Glottocode": "xxxx1234",
                    "ISO6393": iso,
                    "LanguageName": iso.upper(),
                    "SpecificDialect": "",
                    "GlyphID": f"g{k}",
                    "Phoneme": "abc"[k],
                    "Allophones": "",
                    "Marginal": False,
                    "SegmentClass": "vowel",
                    "Source": "x",
                    "high": "+",
                }
            )
    path = tmp_path / "p.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return parse(path)


def test_emit_keys_primary_and_files_from_string_ids(tmp_path):
    out = tmp_path / "out"
    (out / "inventories").mkdir(parents=True)
    (out / "inventories" / "aaa-2252.json").write_text("{}")  # an older release's key
    emit(_frame(tmp_path), out)
    names = sorted(p.name for p in (out / "inventories").glob("*.json"))
    assert names == ["aaa-p00002.json", "aaa.json", "bbb.json"]  # the stale one is gone
    primary = json.loads((out / "inventories" / "aaa.json").read_text())
    other = json.loads((out / "inventories" / "aaa-p00002.json").read_text())
    assert primary["isPrimary"] and primary["inventoryId"] == "p00001"
    assert not other["isPrimary"] and other["key"] == "aaa-p00002"


def _rows(*inventories):
    return pd.DataFrame(
        [
            {"ISO6393": "aaa", "InventoryID": inv, "Source": source, "SpecificDialect": dialect, "LanguageName": "Aaa", "Phoneme": f"{inv}{k}"}
            for inv, source, dialect, n in inventories
            for k in range(n)
        ]
    )


def test_primary_is_largest_then_undialected_then_smallest_id(tmp_path):
    assert _primaries(_rows(("p2", "x", "North", 3), ("p1", "y", "South", 3), ("p3", "z", None, 2)), tmp_path) == {"p1"}
    assert _primaries(_rows(("p1", "x", "North", 3), ("p2", "y", float("nan"), 3)), tmp_path) == {"p2"}


def test_the_previous_primary_is_kept_while_it_exists(tmp_path):
    frame = _rows(("p1", "x", None, 5), ("p2", "y", "RP", 3))
    previous = tmp_path / "aaa.json"
    previous.write_text(json.dumps({"inventoryId": "p2", "source": "PHOIBLE:y", "dialect": "RP"}))
    assert _primaries(frame, tmp_path) == {"p2"}
    previous.write_text(json.dumps({"inventoryId": "2175", "source": "PHOIBLE:y", "dialect": "RP"}))  # an old numeric id
    assert _primaries(frame, tmp_path) == {"p2"}
    previous.write_text(json.dumps({"inventoryId": "9", "source": "PHOIBLE:gone", "dialect": None}))
    assert _primaries(frame, tmp_path) == {"p1"}


def test_equal_source_and_dialect_are_told_apart_by_segments(tmp_path):
    frame = _rows(("p1", "x", None, 5), ("p2", "x", None, 3))
    previous = tmp_path / "aaa.json"
    old = {"inventoryId": "896", "source": "PHOIBLE:x", "dialect": None, "name": "Aaa"}
    previous.write_text(json.dumps(old | {"phonemes": [{"segment": f"p2{k}"} for k in range(3)]}))
    assert _primaries(frame, tmp_path) == {"p2"}


def test_min_nans_code_is_not_read_as_missing(tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text("ISO6393,Marginal,SegmentClass,Allophones\nnan,,consonant,\nNA,,vowel,\n,,vowel,\n")
    codes = parse(path)["ISO6393"]
    assert codes[0] == "nan" and codes[1:].isna().all()
