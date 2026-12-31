from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import Extractor
from extract.config import SourceConfig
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


def fetch_at(raw_dir, when):
    """Run the real extractor with a clock fixed at `when`."""
    cfg = SourceConfig(name=SOURCE, enabled=True, url=URL, ext="json", min_interval_seconds=0)
    return Extractor(cfg, raw_dir=raw_dir, clock=lambda: when).run()


def setup_fetches(raw_dir, days_after_base):
    responses.add(responses.GET, URL, body=b'{"jobs": []}', content_type="application/json")
    return [fetch_at(raw_dir, BASE + timedelta(days=d)) for d in days_after_base]


def data_files(raw_dir):
    return sorted(p.name for p in (raw_dir / SOURCE).glob("*.json") if not p.name.endswith(".meta.json"))


def source_rows(conn):
    return conn.execute("SELECT count(*) FROM raw.fetches WHERE source = %s", (SOURCE,)).fetchone()[0]


@responses.activate
def test_old_loaded_files_are_deleted_and_recent_ones_kept(conn, tmp_path):
    setup_fetches(tmp_path, [0, 10, 100])  # days after Jan 1
    load_source(conn, tmp_path / SOURCE)
    now = BASE + timedelta(days=120)  # 90 day cutoff = day 30, so days 0 and 10 are old

    deleted, skipped = prune_raw_files(conn, tmp_path, 90, now)

    assert (deleted, skipped) == (2, 0)
    assert len(data_files(tmp_path)) == 1
    assert len(list((tmp_path / SOURCE).glob("*.meta.json"))) == 1  # sidecars go with their data files


@responses.activate
def test_old_files_that_were_never_loaded_are_not_deleted(conn, tmp_path):
    setup_fetches(tmp_path, [0, 100])
    # note: nothing loaded into the database
    deleted, skipped = prune_raw_files(conn, tmp_path, 90, BASE + timedelta(days=200))

    assert (deleted, skipped) == (0, 1)
    assert len(data_files(tmp_path)) == 2


@responses.activate
def test_newest_fetch_of_a_source_is_kept_even_when_it_is_old(conn, tmp_path):
    setup_fetches(tmp_path, [0, 10])
    load_source(conn, tmp_path / SOURCE)

    deleted, _ = prune_raw_files(conn, tmp_path, 90, BASE + timedelta(days=1000))  # both far past the cutoff

    assert deleted == 1
    assert len(data_files(tmp_path)) == 1


@responses.activate
def test_dry_run_changes_nothing_but_reports_counts(conn, tmp_path):
    setup_fetches(tmp_path, [0, 10, 100])
    load_source(conn, tmp_path / SOURCE)

    stats = prune(conn, tmp_path, 90, 365, now=BASE + timedelta(days=500), dry_run=True)

    assert stats.files_deleted == 2
    assert stats.rows_deleted >= 2  # at least our two old rows (other sources' old rows may count too)
    assert len(data_files(tmp_path)) == 3
    assert source_rows(conn) == 3


@responses.activate
def test_old_rows_are_deleted_but_newest_row_per_source_is_kept(conn, tmp_path):
    setup_fetches(tmp_path, [0, 10, 100])
    load_source(conn, tmp_path / SOURCE)

    # 365 day cutoff from day 500 = day 135: all three rows are old, the newest (day 100) must survive
    prune_raw_rows(conn, 365, BASE + timedelta(days=500))

    assert source_rows(conn) == 1
    newest = conn.execute("SELECT data_file FROM raw.fetches WHERE source = %s", (SOURCE,)).fetchone()[0]
    assert newest.startswith("20250411")  # Jan 1 + 100 days


def test_rows_must_outlive_files():
    with pytest.raises(ValueError):
        validate_windows(files_days=400, rows_days=365)
    with pytest.raises(ValueError):
        validate_windows(files_days=0, rows_days=365)
    validate_windows(files_days=90, rows_days=365)  # fine
