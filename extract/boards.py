"""Company job boards (Greenhouse, Lever, Ashby).

The company list lives in dbt_project/seeds/company_boards.csv, shared with dbt (which uses it
for company names). Each board becomes its own source, named <platform>_<slug>, e.g. greenhouse_andela.
That keeps boards independent: a broken slug fails only its own run, so it can't make another
company's jobs look missing, and every board has its own rate limit and lifecycle.

Per-platform settings (URL template with {slug}, params, interval) are under board_platforms
in config/sources.yml.
"""
import csv
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOARDS_PATH = ROOT / "dbt_project" / "seeds" / "company_boards.csv"


@dataclass(frozen=True)
class Board:
    platform: str
    slug: str
    company: str
    enabled: bool

    @property
    def source_name(self) -> str:
        return board_source_name(self.platform, self.slug)


def board_source_name(platform: str, slug: str) -> str:
    """greenhouse + 'My Company' -> greenhouse_my-company. Must match the dbt staging models."""
    return f"{platform}_{re.sub(r'[^a-z0-9]+', '-', slug.lower()).strip('-')}"


def board_url(template: str, slug: str) -> str:
    return template.replace("{slug}", quote(slug, safe=""))


def load_boards(path: Path = DEFAULT_BOARDS_PATH) -> list[Board]:
    """Read the company list. Fails loudly on a bad row or a duplicate board."""
    boards, seen = [], set()
    with open(path, newline="", encoding="utf-8") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            platform, slug = (row.get("platform") or "").strip(), (row.get("slug") or "").strip()
            enabled = (row.get("enabled") or "").strip().lower()
            if not platform or not slug or enabled not in ("true", "false"):
                raise ValueError(f"{path.name} line {line_no}: need platform, slug and enabled=true/false")
            board = Board(platform, slug, (row.get("company") or slug).strip(), enabled == "true")
            if board.source_name in seen:
                raise ValueError(f"{path.name} line {line_no}: duplicate board {board.source_name}")
            seen.add(board.source_name)
            boards.append(board)
    return boards


def run_boards(configs, make_extractor, sleep, delay_seconds: float, expected_errors: tuple):
    """Run several board sources one after another, pausing between them.
    A board that fails is reported and skipped; the others still run.
    Returns a list of (source name, RunResult or the exception)."""
    outcomes = []
    for i, config in enumerate(configs):
        if i and delay_seconds:
            sleep(delay_seconds)
        try:
            outcomes.append((config.name, make_extractor(config).run()))
        except expected_errors as exc:
            outcomes.append((config.name, exc))
    return outcomes
