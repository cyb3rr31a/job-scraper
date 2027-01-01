from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import Extractor
from extract.config import SourceConfig
from extract.sources import JobicyExtractor
from load.db import connect, ensure_tables
from load.loader import load_source
from maintenance.prune import prune, prune_raw_files, prune_raw_rows, validate_windows

SOURCE = "test_prune"
URL = "https://t.test/jobs"
BASE = datetime(2025, 1, 1, 6, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def conn():
    """Work is rolled back after every test, so the real tables are never touched."""
    c = connect()
    ensure_tables(c)
    yield c
    c.rollback()
    c.close()


def cfg(**kw):
    return SourceConfig(name=SOURCE, enabled=True, url=URL, ext="json", min_interval_seconds=0, **kw)


def setup_runs(raw_dir, days_after_base):
    """One single-page run per day offset."""
    responses.add(responses.GET, URL, body=b'{"jobs": []}', content_type="application/json")
    return [Extractor(cfg(), raw_dir=raw_dir, clock=lambda d=d: BASE + timedelta(days=d)).run()
            for d in days_after_base]


def data_files(raw_dir):
    return sorted(p.name for p in (raw_dir / SOURCE).glob("*.json")
                  if not p.name.endswith((".meta.json", ".run.json")))


def manifests(raw_dir):
    return sorted(p.name for p in (raw_dir / SOURCE).glob("*.run.json"))


def source_rows(conn, table="raw.fetches"):
    return conn.execute(f"SELECT count(*) FROM {table} WHERE source = %s", (SOURCE,)).fetchone()[0]


@responses.activate
def test_old_loaded_files_are_deleted_and_recent_ones_kept(conn, tmp_path):
    setup_runs(tmp_path, [0, 10, 100])  # days after Jan 1
    load_source(conn, tmp_path / SOURCE)
    now = BASE + timedelta(days=120)  # 90 day cutoff = day 30, so days 0 and 10 are old

    deleted, skipped = prune_raw_files(conn, tmp_path, 90, now)

    assert (deleted, skipped) == (2, 0)
    assert len(data_files(tmp_path)) == 1
    assert len(list((tmp_path / SOURCE).glob("*.meta.json"))) == 1  # sidecars go with their data files
    assert len(manifests(tmp_path)) == 1  # old run manifests go too


@responses.activate
def test_old_files_that_were_never_loaded_are_not_deleted(conn, tmp_path):
    setup_runs(tmp_path, [0, 100])
    # note: nothing loaded into the database
    deleted, skipped = prune_raw_files(conn, tmp_path, 90, BASE + timedelta(days=200))

    assert (deleted, skipped) == (0, 1)
    assert len(data_files(tmp_path)) == 2
    assert len(manifests(tmp_path)) == 2


@responses.activate
def test_newest_run_of_a_source_is_kept_even_when_it_is_old(conn, tmp_path):
    setup_runs(tmp_path, [0, 10])
    load_source(conn, tmp_path / SOURCE)

    deleted, _ = prune_raw_files(conn, tmp_path, 90, BASE + timedelta(days=1000))  # both far past the cutoff

    assert deleted == 1
    assert len(data_files(tmp_path)) == 1


@responses.activate
def test_every_page_of_the_newest_run_is_kept(conn, tmp_path):
    responses.add(responses.GET, URL, json={"jobs": [], "nextCursor": "x"})
    responses.add(responses.GET, URL, json={"jobs": [], "nextCursor": "y"})
    responses.add(responses.GET, URL, json={"jobs": [], "nextCursor": None})
    JobicyExtractor(cfg(max_pages=5), raw_dir=tmp_path, clock=lambda: BASE).run()  # one run, 3 pages
    load_source(conn, tmp_path / SOURCE)

    deleted, _ = prune_raw_files(conn, tmp_path, 90, BASE + timedelta(days=1000))
    prune_raw_rows(conn, 365, BASE + timedelta(days=1000))

    assert deleted == 0
    assert len(data_files(tmp_path)) == 3
    assert source_rows(conn) == 3


@responses.activate
def test_dry_run_changes_nothing_but_reports_counts(conn, tmp_path):
    setup_runs(tmp_path, [0, 10, 100])
    load_source(conn, tmp_path / SOURCE)

    stats = prune(conn, tmp_path, 90, 365, now=BASE + timedelta(days=500), dry_run=True)

    assert stats.files_deleted == 2
    assert stats.rows_deleted >= 2  # at least our two old rows (other sources' old rows may count too)
    assert len(data_files(tmp_path)) == 3
    assert len(manifests(tmp_path)) == 3
    assert source_rows(conn) == 3
    assert source_rows(conn, "raw.runs") == 3


@responses.activate
def test_old_rows_are_deleted_but_newest_run_per_source_is_kept(conn, tmp_path):
    setup_runs(tmp_path, [0, 10, 100])
    load_source(conn, tmp_path / SOURCE)

    # 365 day cutoff from day 500 = day 135: all three runs are old, the newest (day 100) must survive
    prune_raw_rows(conn, 365, BASE + timedelta(days=500))

    assert source_rows(conn) == 1
    assert source_rows(conn, "raw.runs") == 1
    newest = conn.execute("SELECT run_id FROM raw.runs WHERE source = %s", (SOURCE,)).fetchone()[0]
    assert newest.startswith("20250411")  # Jan 1 + 100 days


def test_rows_must_outlive_files():
    with pytest.raises(ValueError):
        validate_windows(files_days=400, rows_days=365)
    with pytest.raises(ValueError):
        validate_windows(files_days=0, rows_days=365)
    validate_windows(files_days=90, rows_days=365)  # fine
