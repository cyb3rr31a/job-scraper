import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import Extractor
from extract.config import SourceConfig
from extract.sources import JobicyExtractor
from load.db import connect, ensure_tables
from load.loader import IntegrityError, load_source

SOURCE = "test_src"
JSON_BODY = json.dumps({"jobs": [{"id": 1, "title": "Data Engineer"}, {"id": 2, "title": "ML Engineer"}]}).encode()


@pytest.fixture
def conn():
    """A connection whose work is always rolled back, so tests leave no data behind."""
    c = connect()
    ensure_tables(c)
    yield c
    c.rollback()
    c.close()


class Clock:
    def __init__(self):
        self.now = datetime(2025, 1, 15, 6, 0, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


def config(url, ext="json", **kw):
    return SourceConfig(name=SOURCE, enabled=True, url=url, ext=ext, min_interval_seconds=0, **kw)


def fetch(tmp_path, clock, url, body, ext="json", content_type="application/json"):
    """Run the real extractor against a fake HTTP response, producing raw files in tmp_path."""
    responses.add(responses.GET, url, body=body, content_type=content_type)
    return Extractor(config(url, ext), raw_dir=tmp_path, clock=clock).run()


def count(conn, table="raw.fetches"):
    return conn.execute(f"SELECT count(*) FROM {table} WHERE source = %s", (SOURCE,)).fetchone()[0]


@responses.activate
def test_json_is_loaded_as_queryable_jsonb(conn, tmp_path):
    fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)

    stats = load_source(conn, tmp_path / SOURCE)

    assert stats.inserted == 1
    row = conn.execute(
        "SELECT payload->'jobs'->0->>'title', payload_text, status_code, run_id, page "
        "FROM raw.fetches WHERE source = %s",
        (SOURCE,),
    ).fetchone()
    assert row == ("Data Engineer", None, 200, "20250115T060000Z", 1)


@responses.activate
def test_run_manifest_is_loaded_into_raw_runs(conn, tmp_path):
    fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)

    stats = load_source(conn, tmp_path / SOURCE)

    assert stats.runs == 1
    row = conn.execute("SELECT run_id, pages, complete FROM raw.runs WHERE source = %s", (SOURCE,)).fetchone()
    assert row == ("20250115T060000Z", 1, True)


@responses.activate
def test_every_page_of_a_run_is_loaded_with_its_page_number(conn, tmp_path):
    url = "https://t.test/paged"
    responses.add(responses.GET, url, json={"jobs": [{"id": 1}], "nextCursor": "x"})
    responses.add(responses.GET, url, json={"jobs": [{"id": 2}], "nextCursor": None})
    JobicyExtractor(config(url, max_pages=5), raw_dir=tmp_path, clock=Clock()).run()

    load_source(conn, tmp_path / SOURCE)

    rows = conn.execute(
        "SELECT run_id, page FROM raw.fetches WHERE source = %s ORDER BY page", (SOURCE,)
    ).fetchall()
    assert rows == [("20250115T060000Z", 1), ("20250115T060000Z", 2)]
    assert conn.execute("SELECT pages FROM raw.runs WHERE source = %s", (SOURCE,)).fetchone()[0] == 2


@responses.activate
def test_run_without_manifest_loads_pages_but_no_run(conn, tmp_path):
    result = fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)
    result.manifest_path.unlink()  # simulates a run that failed after saving its first page

    stats = load_source(conn, tmp_path / SOURCE)

    assert (stats.inserted, stats.runs) == (1, 0)
    assert count(conn, "raw.runs") == 0


def test_old_sidecar_without_run_id_becomes_its_own_complete_run(conn, tmp_path):
    folder = tmp_path / SOURCE
    folder.mkdir()
    (folder / "20250101T060000Z.json").write_bytes(JSON_BODY)
    (folder / "20250101T060000Z.meta.json").write_text(json.dumps({
        "source": SOURCE, "url": "https://t.test/a", "params": {}, "status_code": 200,
        "content_type": "application/json", "fetched_at": "2025-01-01T06:00:00+00:00",
        "sha256": hashlib.sha256(JSON_BODY).hexdigest(), "size_bytes": len(JSON_BODY),
        "data_file": "20250101T060000Z.json",
    }), encoding="utf-8")

    stats = load_source(conn, folder)

    assert (stats.inserted, stats.runs) == (1, 1)
    assert conn.execute("SELECT run_id, page FROM raw.fetches WHERE source = %s", (SOURCE,)).fetchone() == (
        "20250101T060000Z", 1)
    assert conn.execute("SELECT complete FROM raw.runs WHERE source = %s", (SOURCE,)).fetchone()[0] is True


@responses.activate
def test_loading_the_same_files_twice_adds_nothing(conn, tmp_path):
    fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)

    first = load_source(conn, tmp_path / SOURCE)
    second = load_source(conn, tmp_path / SOURCE)

    assert (first.inserted, first.runs) == (1, 1)
    assert (second.inserted, second.skipped, second.runs) == (0, 1, 0)
    assert count(conn) == 1


@responses.activate
def test_identical_content_on_a_later_run_is_a_separate_row(conn, tmp_path):
    clock = Clock()
    fetch(tmp_path, clock, "https://t.test/a", JSON_BODY)
    clock.now += timedelta(hours=7)
    Extractor(config("https://t.test/a"), raw_dir=tmp_path, clock=clock).run()

    load_source(conn, tmp_path / SOURCE)

    assert count(conn) == 2
    assert count(conn, "raw.runs") == 2
    assert conn.execute("SELECT count(DISTINCT sha256) FROM raw.fetches WHERE source = %s", (SOURCE,)).fetchone()[0] == 1


@responses.activate
def test_html_is_stored_as_text(conn, tmp_path):
    html = "<html><body><h1>Jobs – Nairobi</h1></body></html>"
    fetch(tmp_path, Clock(), "https://t.test/h", html.encode(), ext="html", content_type="text/html")

    load_source(conn, tmp_path / SOURCE)

    payload, text = conn.execute(
        "SELECT payload, payload_text FROM raw.fetches WHERE source = %s", (SOURCE,)
    ).fetchone()
    assert payload is None
    assert text == html


@responses.activate
def test_data_file_without_sidecar_is_ignored(conn, tmp_path):
    result = fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)
    result.pages[0].meta_path.unlink()  # simulates a write that crashed before its sidecar

    stats = load_source(conn, tmp_path / SOURCE)

    assert (stats.inserted, stats.skipped) == (0, 0)


@responses.activate
def test_tampered_file_is_rejected(conn, tmp_path):
    result = fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)
    result.pages[0].data_path.write_bytes(b'{"jobs": []}')

    with pytest.raises(IntegrityError):
        load_source(conn, tmp_path / SOURCE)
