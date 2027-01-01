"""Command line entry point:  python -m extract.run <source>"""
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from extract.base import ExtractionError, RateLimitedError, SourceDisabledError
from extract.config import load_sources
from extract.sources import EXTRACTORS


def build_extractor(config):
    cls = EXTRACTORS.get(config.extractor)
    if cls is None:
        raise ValueError(f"{config.name}: unknown extractor '{config.extractor}'")
    if config.extractor == "jobicy_status":
        from extract.jobicy_status import candidate_ids
        from load.db import connect

        with connect() as conn:
            ids = candidate_ids(conn, datetime.now(timezone.utc))
        return cls(config, ids=ids) if ids else None
    return cls(config)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m extract.run <source>")
        return 2
    load_dotenv()  # API keys and app names live in .env
    sources = load_sources()
    name = argv[0]
    if name not in sources:
        print(f"unknown source '{name}'. Known: {', '.join(sources)}")
        return 2
    extractor = build_extractor(sources[name])
    if extractor is None:
        print(f"{name}: nothing to check")
        return 0
    try:
        result = extractor.run()
    except (SourceDisabledError, RateLimitedError, ExtractionError) as exc:
        print(f"skipped: {exc}")  # expected outcomes, so no traceback
        return 1
    size = sum(p.size_bytes for p in result.pages)
    state = "complete" if result.complete else "INCOMPLETE (hit max_pages)"
    print(f"{name}: run {result.run_id}, {len(result.pages)} pages, {size} bytes, {state}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
