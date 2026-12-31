"""Load raw files (written by the extractors) into raw.fetches.

Only files that have a .meta.json sidecar are loaded: the extractor writes the sidecar last,
so a data file without one is an incomplete fetch and is ignored.
The loader never commits. The caller decides when to commit.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

INSERT_SQL = """
INSERT INTO raw.fetches
    (source, data_file, sha256, fetched_at, url, params, status_code,
     content_type, size_bytes, payload, payload_text)
VALUES
    (%(source)s, %(data_file)s, %(sha256)s, %(fetched_at)s, %(url)s, %(params)s::jsonb,
     %(status_code)s, %(content_type)s, %(size_bytes)s, %(payload)s::jsonb, %(payload_text)s)
ON CONFLICT (source, data_file) DO NOTHING
"""


class IntegrityError(Exception):
    """A raw file's bytes no longer match the hash recorded when it was fetched."""


@dataclass(frozen=True)
class LoadStats:
    inserted: int
    skipped: int  # already loaded


def load_source(conn: psycopg.Connection, source_dir: Path) -> LoadStats:
    inserted = skipped = 0
    for meta_path in sorted(Path(source_dir).glob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        data_path = meta_path.parent / meta["data_file"]
        body = data_path.read_bytes()

        if hashlib.sha256(body).hexdigest() != meta["sha256"]:
            raise IntegrityError(f"{data_path} does not match its recorded sha256")

        text = body.decode("utf-8")
        is_json = data_path.suffix.lower() == ".json"
        cur = conn.execute(
            INSERT_SQL,
            {
                "source": meta["source"],
                "data_file": meta["data_file"],
                "sha256": meta["sha256"],
                "fetched_at": datetime.fromisoformat(meta["fetched_at"]),
                "url": meta["url"],
                "params": json.dumps(meta.get("params") or {}),
                "status_code": meta["status_code"],
                "content_type": meta.get("content_type"),
                "size_bytes": meta["size_bytes"],
                "payload": text if is_json else None,  # Postgres parses the text into jsonb
                "payload_text": None if is_json else text,
            },
        )
        if cur.rowcount == 1:
            inserted += 1
        else:
            skipped += 1
    return LoadStats(inserted, skipped)
