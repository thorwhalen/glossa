"""PHOIBLE's emit with its current string inventory ids (glossa#12)."""
import json

import pandas as pd

from glossa_data_prep.sources.phoible import emit, parse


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
