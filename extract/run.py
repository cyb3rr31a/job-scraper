"""Command line entry point.

  python -m extract.run <source>      one source, e.g. remotive or greenhouse_andela
  python -m extract.run <platform>    every board of a platform: greenhouse, lever or ashby
"""
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

from extract.base import ExtractionError, RateLimitedError, SourceDisabledError
from extract.boards import run_boards
from extract.config import load_sources
from extract.sources import EXTRACTORS

EXPECTED_ERRORS = (SourceDisabledError, RateLimitedError, ExtractionError)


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


def describe(name, result) -> str:
    if isinstance(result, Exception):
        return f"{name}: skipped: {result}"
    size = sum(p.size_bytes for p in result.pages)
    state = "complete" if result.complete else "INCOMPLETE (hit max_pages)"
    return f"{name}: run {result.run_id}, {len(result.pages)} pages, {size} bytes, {state}"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m extract.run <source or platform>")
        return 2
    load_dotenv()  # API keys and app names live in .env
    sources = load_sources()
    name = argv[0]

    board_configs = [c for c in sources.values() if c.options.get("platform") == name]
    if board_configs:
        delay = float(board_configs[0].options.get("board_delay_seconds", 2))
        outcomes = run_boards(board_configs, build_extractor, time.sleep, delay, EXPECTED_ERRORS)
        for board, result in outcomes:
            print(describe(board, result))
        failed = [b for b, r in outcomes if isinstance(r, ExtractionError)]
        print(f"{name}: {len(outcomes) - len(failed)} of {len(outcomes)} boards ok or skipped, {len(failed)} failed")
        return 1 if failed else 0

    if name not in sources:
        print(f"unknown source '{name}'. Known: {', '.join(sorted(sources))}")
        return 2
    extractor = build_extractor(sources[name])
    if extractor is None:
        print(f"{name}: nothing to check")
        return 0
    try:
        result = extractor.run()
    except EXPECTED_ERRORS as exc:
        print(describe(name, exc))  # expected outcomes, so no traceback
        return 1
    print(describe(name, result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
