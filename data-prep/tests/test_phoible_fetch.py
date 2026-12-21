"""PHOIBLE's fetch: the upstream file is a zip, the cache holds the unzipped csv (glossa#12)."""
import io
import zipfile

import glossa_data_prep.sources.phoible as phoible

CSV = b"InventoryID,Phoneme\n" + b"1,a\n" * 400_000  # over the 1 MB cache threshold


class _Response:
    def __init__(self, body):
        self._body, self.headers = body, {"content-length": str(len(body))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        stream = io.BytesIO(self._body)
        while chunk := stream.read(chunk_size):
            yield chunk


def _zipped(name="phoible.csv"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, CSV)
    return buffer.getvalue()


def test_fetch_unzips_the_download_into_the_cache(tmp_path, monkeypatch):
    urls = []
    monkeypatch.setattr(
        phoible.requests, "get", lambda url, **kw: urls.append(url) or _Response(_zipped())
    )
    path = phoible.fetch(tmp_path)
    assert path == tmp_path / "phoible.csv" and path.read_bytes() == CSV
    assert urls == [phoible.PHOIBLE_CSV_URL] and phoible.PHOIBLE_CSV_URL.endswith(".zip")
    assert not (tmp_path / "phoible.csv.zip").exists()
    phoible.fetch(tmp_path)  # cached: no second download
    assert len(urls) == 1


def test_inventory_ids_are_text():
    assert phoible._inventory_id("p0018e") == "p0018e" and phoible._inventory_id(1234) == "1234"
