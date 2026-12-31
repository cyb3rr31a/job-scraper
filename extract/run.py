"""Command line entry point:  python -m extract.run remotive"""
import sys

from extract.base import ExtractionError, Extractor, RateLimitedError, SourceDisabledError
from extract.config import load_sources


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m extract.run <source>")
        return 2
    sources = load_sources()
    name = argv[0]
    if name not in sources:
        print(f"unknown source '{name}'. Known: {', '.join(sources)}")
        return 2
    try:
        result = Extractor(sources[name]).run()
    except (SourceDisabledError, RateLimitedError, ExtractionError) as exc:
        print(f"skipped: {exc}")  # expected outcomes, so no traceback
        return 1
    print(f"saved {result.data_path} ({result.size_bytes} bytes, sha256 {result.sha256[:12]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
