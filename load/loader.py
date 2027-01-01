"""Load raw files (written by the extractors) into raw.fetches and raw.runs.

Pages: only files with a .meta.json sidecar are loaded. The extractor writes the sidecar after
the data file, so a data file without one is an incomplete write and is ignored.
Runs: each <run_id>.run.json manifest becomes a raw.runs row.
Old files (written before runs existed) have no run_id in their sidecar: each counts as a
complete one-page run whose id is the file name without extension.
The loader never commits. The caller decides when to commit.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

INSERT_PAGE_SQL = """
INSERT INTO raw.fetches
    (source, data_file, run_id, page, sha256, fetched_at, url, params, status_code,
     content_type, size_bytes, payload, payload_text)
VALUES
    (%(source)s, %(data_file)s, %(run_id)s, %(page)s, %(sha256)s, %(fetched_at)s, %(url)s, %(params)s::jsonb,
     %(status_code)s, %(content_type)s, %(size_bytes)s, %(payload)s::jsonb, %(payload_text)s)
ON CONFLICT (source, data_file) DO NOTHING
"""

INSERT_RUN_SQL = """
INSERT INTO raw.runs (source, run_id, started_at, finished_at, pages, complete)
VALUES (%(source)s, %(run_id)s, %(started_at)s, %(finished_at)s, %(pages)s, %(complete)s)
ON CONFLICT (source, run_id) DO NOTHING
"""


class IntegrityError(Exception):
    """A raw file's bytes no longer match the hash recorded when it was fetched."""


@dataclass(frozen=True)
class LoadStats:
    inserted: int  # pages newly loaded
    skipped: int   # pages already loaded
    runs: int      # runs newly loaded


def load_source(conn: psycopg.Connection, source_dir: Path) -> LoadStats:
    source_dir = Path(source_dir)
    inserted = skipped = runs = 0

    for meta_path in sorted(source_dir.glob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        data_path = source_dir / meta["data_file"]
        body = data_path.read_bytes()
        if hashlib.sha256(body).hexdigest() != meta["sha256"]:
            raise IntegrityError(f"{data_path} does not match its recorded sha256")

        legacy = "run_id" not in meta
        run_id = Path(meta["data_file"]).stem if legacy else meta["run_id"]
        fetched_at = datetime.fromisoformat(meta["fetched_at"])
        text = body.decode("utf-8")
        is_json = data_path.suffix.lower() == ".json"
        cur = conn.execute(INSERT_PAGE_SQL, {
            "source": meta["source"],
            "data_file": meta["data_file"],
            "run_id": run_id,
            "page": meta.get("page", 1),
            "sha256": meta["sha256"],
            "fetched_at": fetched_at,
            "url": meta["url"],
            "params": json.dumps(meta.get("params") or {}),
            "status_code": meta["status_code"],
            "content_type": meta.get("content_type"),
            "size_bytes": meta["size_bytes"],
            "payload": text if is_json else None,  # Postgres parses the text into jsonb
            "payload_text": None if is_json else text,
        })
        if cur.rowcount == 1:
            inserted += 1
        else:
            skipped += 1
        if legacy:  # an old whole-fetch file is its own complete run
            runs += conn.execute(INSERT_RUN_SQL, {
                "source": meta["source"], "run_id": run_id, "started_at": fetched_at,
                "finished_at": fetched_at, "pages": 1, "complete": True,
            }).rowcount

    for manifest_path in sorted(source_dir.glob("*.run.json")):
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        runs += conn.execute(INSERT_RUN_SQL, {
            "source": m["source"], "run_id": m["run_id"],
            "started_at": datetime.fromisoformat(m["started_at"]),
            "finished_at": datetime.fromisoformat(m["finished_at"]),
            "pages": m["pages"], "complete": m["complete"],
        }).rowcount

    return LoadStats(inserted, skipped, runs)
