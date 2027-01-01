"""Command line entry point:  python -m load.run [source]   (no argument = every folder in raw/)"""
import sys
from pathlib import Path

from extract.base import DEFAULT_RAW_DIR
from load.db import connect, ensure_tables
from load.loader import load_source


def main(argv: list[str]) -> int:
    raw_dir = Path(DEFAULT_RAW_DIR)
    names = argv or sorted(p.name for p in raw_dir.iterdir() if p.is_dir())
    with connect() as conn:  # commits on clean exit, rolls back on error
        ensure_tables(conn)
        for name in names:
            stats = load_source(conn, raw_dir / name)
            print(f"{name}: {stats.inserted} pages loaded, {stats.skipped} already loaded, {stats.runs} runs loaded")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
