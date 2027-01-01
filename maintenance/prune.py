"""Retention: delete old raw files and old raw.fetches rows.

Order matters. Files are pruned first (default 90 days), database rows later (default 365 days).
Rows must outlive files: a row deleted while its file still existed would just be loaded again.
Hidden-closed-jobs (180 days) is handled in dbt, not here.

Safety rules
  * A file is only deleted if its row is already in raw.fetches (never destroy unloaded data).
  * The newest run of every source (all its pages) is always kept, however old.
  * The sidecar is deleted before the data file, so a crash can't leave a sidecar pointing at nothing.
  * Nothing here commits. The caller decides.
"""
import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import yaml

from extract.base import DEFAULT_RAW_DIR

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "retention.yml"


@dataclass(frozen=True)
class PruneStats:
    files_deleted: int
    files_skipped_unloaded: int
    rows_deleted: int


def load_retention(path: Path = DEFAULT_CONFIG) -> tuple[int, int]:
    """Return (raw_files_days, raw_rows_days), validating that rows outlive files."""
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    files_days, rows_days = int(cfg["raw_files_days"]), int(cfg["raw_rows_days"])
    validate_windows(files_days, rows_days)
    return files_days, rows_days


def validate_windows(files_days: int, rows_days: int) -> None:
    if files_days <= 0 or rows_days <= 0:
        raise ValueError("retention windows must be positive")
    if files_days > rows_days:
        raise ValueError(
            f"raw_files_days ({files_days}) must not exceed raw_rows_days ({rows_days}): "
            "rows must outlive files, or old files would be reloaded"
        )


def prune_raw_files(
    conn: psycopg.Connection, raw_dir: Path, older_than_days: int, now: datetime, dry_run: bool = False
) -> tuple[int, int]:
    """Delete loaded raw page files (and old run manifests) older than the window.
    Every file of a source's newest run is kept. Returns (pages deleted, pages skipped because not loaded)."""
    cutoff = now - timedelta(days=older_than_days)
    deleted = skipped = 0
    for source_dir in sorted(p for p in Path(raw_dir).iterdir() if p.is_dir()):
        metas = [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(source_dir.glob("*.meta.json"))]
        manifests = sorted(source_dir.glob("*.run.json"))
        run_ids = [_run_id(m) for _, m in metas] + [p.name.removesuffix(".run.json") for p in manifests]
        if not run_ids:
            continue
        newest_run = max(run_ids)  # run ids are UTC timestamps, so the largest is the newest

        for meta_path, meta in metas:
            if _run_id(meta) == newest_run or datetime.fromisoformat(meta["fetched_at"]) >= cutoff:
                continue
            loaded = conn.execute(
                "SELECT 1 FROM raw.fetches WHERE source = %s AND data_file = %s",
                (meta["source"], meta["data_file"]),
            ).fetchone()
            if not loaded:
                skipped += 1
                continue
            if not dry_run:
                meta_path.unlink()  # sidecar first: a crash can't leave a sidecar pointing at nothing
                (source_dir / meta["data_file"]).unlink(missing_ok=True)
            deleted += 1

        for manifest_path in manifests:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            if m["run_id"] == newest_run or datetime.fromisoformat(m["started_at"]) >= cutoff:
                continue
            loaded = conn.execute(
                "SELECT 1 FROM raw.runs WHERE source = %s AND run_id = %s", (m["source"], m["run_id"])
            ).fetchone()
            if loaded and not dry_run:
                manifest_path.unlink()
    return deleted, skipped


def _run_id(meta: dict) -> str:
    """Old sidecars have no run_id: their run id is the data file name without extension."""
    return meta.get("run_id") or Path(meta["data_file"]).stem


def prune_raw_rows(conn: psycopg.Connection, older_than_days: int, now: datetime, dry_run: bool = False) -> int:
    """Delete raw.fetches and raw.runs rows older than the window, always keeping each source's
    newest run (all its pages). Returns the number of raw.fetches rows deleted."""
    fetches_where = """
        FROM raw.fetches f
        WHERE f.fetched_at < %(cutoff)s
          AND f.run_id <> (SELECT g.run_id FROM raw.fetches g WHERE g.source = f.source
                           ORDER BY g.fetched_at DESC, g.id DESC LIMIT 1)
    """
    runs_where = """
        FROM raw.runs r
        WHERE r.started_at < %(cutoff)s
          AND r.run_id <> (SELECT s.run_id FROM raw.runs s WHERE s.source = r.source
                           ORDER BY s.started_at DESC LIMIT 1)
    """
    params = {"cutoff": now - timedelta(days=older_than_days)}
    if dry_run:
        return conn.execute("SELECT count(*) " + fetches_where, params).fetchone()[0]
    conn.execute(
        "DELETE FROM raw.runs WHERE (source, run_id) IN (SELECT r.source, r.run_id " + runs_where + ")", params
    )
    return conn.execute("DELETE FROM raw.fetches WHERE id IN (SELECT f.id " + fetches_where + ")", params).rowcount


def prune(
    conn: psycopg.Connection,
    raw_dir: Path,
    files_days: int,
    rows_days: int,
    now: datetime | None = None,
    dry_run: bool = False,
) -> PruneStats:
    validate_windows(files_days, rows_days)
    now = now or datetime.now(timezone.utc)
    deleted, skipped = prune_raw_files(conn, raw_dir, files_days, now, dry_run)  # files first, rows second
    rows = prune_raw_rows(conn, rows_days, now, dry_run)
    return PruneStats(deleted, skipped, rows)


def main(argv: list[str]) -> int:
    from load.db import connect

    parser = argparse.ArgumentParser(description="Delete old raw files and raw.fetches rows.")
    parser.add_argument("--dry-run", action="store_true", help="report what would be deleted, change nothing")
    args = parser.parse_args(argv)

    files_days, rows_days = load_retention()
    with connect() as conn:  # commits on clean exit
        stats = prune(conn, Path(DEFAULT_RAW_DIR), files_days, rows_days, dry_run=args.dry_run)
    label = "would delete" if args.dry_run else "deleted"
    print(
        f"{label}: {stats.files_deleted} raw files older than {files_days}d "
        f"({stats.files_skipped_unloaded} skipped, not loaded), {stats.rows_deleted} rows older than {rows_days}d"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
