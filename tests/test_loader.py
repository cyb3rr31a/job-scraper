import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import Extractor
from extract.config import SourceConfig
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


def fetch(tmp_path, clock, url, body, ext="json", content_type="application/json"):
    """Run the real extractor against a fake HTTP response, producing raw files in tmp_path."""
    cfg = SourceConfig(name=SOURCE, enabled=True, url=url, ext=ext, min_interval_seconds=0)
    responses.add(responses.GET, url, body=body, content_type=content_type)
    return Extractor(cfg, raw_dir=tmp_path, clock=clock).run()


def count(conn):
    return conn.execute("SELECT count(*) FROM raw.fetches WHERE source = %s", (SOURCE,)).fetchone()[0]


@responses.activate
def test_json_is_loaded_as_queryable_jsonb(conn, tmp_path):
    fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)

    stats = load_source(conn, tmp_path / SOURCE)

    assert stats.inserted == 1
    row = conn.execute(
        "SELECT payload->'jobs'->0->>'title', payload_text, status_code FROM raw.fetches WHERE source = %s",
        (SOURCE,),
    ).fetchone()
    assert row == ("Data Engineer", None, 200)


@responses.activate
def test_loading_the_same_file_twice_adds_nothing(conn, tmp_path):
    fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)

    first = load_source(conn, tmp_path / SOURCE)
    second = load_source(conn, tmp_path / SOURCE)

    assert (first.inserted, second.inserted, second.skipped) == (1, 0, 1)
    assert count(conn) == 1


@responses.activate
def test_identical_content_on_a_later_fetch_is_a_separate_row(conn, tmp_path):
    clock = Clock()
    fetch(tmp_path, clock, "https://t.test/a", JSON_BODY)
    clock.now += timedelta(hours=7)
    Extractor(
        SourceConfig(name=SOURCE, enabled=True, url="https://t.test/a", ext="json", min_interval_seconds=0),
        raw_dir=tmp_path,
        clock=clock,
    ).run()

    load_source(conn, tmp_path / SOURCE)

    assert count(conn) == 2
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
    result.meta_path.unlink()  # simulates a fetch that crashed before finishing

    stats = load_source(conn, tmp_path / SOURCE)

    assert (stats.inserted, stats.skipped) == (0, 0)


@responses.activate
def test_tampered_file_is_rejected(conn, tmp_path):
    result = fetch(tmp_path, Clock(), "https://t.test/a", JSON_BODY)
    result.data_path.write_bytes(b'{"jobs": []}')

    with pytest.raises(IntegrityError):
        load_source(conn, tmp_path / SOURCE)
