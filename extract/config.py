"""Load and validate the source registry (config/sources.yml, plus one source per company board)."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_SOURCES_PATH = Path(__file__).resolve().parent.parent / "config" / "sources.yml"
REQUIRED_KEYS = ("enabled", "url", "ext", "min_interval_seconds")


@dataclass(frozen=True)
class SourceConfig:
    name: str
    enabled: bool
    url: str                    # may contain ${ENV_VAR} placeholders, resolved only when sending
    ext: str
    min_interval_seconds: int
    params: dict = field(default_factory=dict)      # may contain ${ENV_VAR} placeholders
    extractor: str = "generic"  # which class in extract/sources.py handles this source
    max_pages: int = 1          # a run that would need more pages stops and is marked incomplete
    page_delay_seconds: float = 0.0
    method: str = "GET"
    json_body: dict | None = None
    options: dict = field(default_factory=dict)     # extractor-specific settings


def _source_from_dict(name: str, raw: dict, **overrides) -> SourceConfig:
    missing = [k for k in REQUIRED_KEYS if k not in raw and k not in overrides]
    if missing:
        raise ValueError(f"source '{name}' is missing required keys: {missing}")
    values = dict(
        name=name,
        enabled=bool(raw.get("enabled")),
        url=raw.get("url"),
        ext=str(raw.get("ext", "")).lstrip("."),
        min_interval_seconds=int(raw.get("min_interval_seconds", 0)),
        params=raw.get("params") or {},
        extractor=raw.get("extractor", "generic"),
        max_pages=int(raw.get("max_pages", 1)),
        page_delay_seconds=float(raw.get("page_delay_seconds", 0)),
        method=str(raw.get("method", "GET")).upper(),
        json_body=raw.get("json_body"),
        options=raw.get("options") or {},
    )
    values.update(overrides)
    if values["max_pages"] < 1:
        raise ValueError(f"source '{name}': max_pages must be at least 1")
    return SourceConfig(**values)


def load_sources(path: Path = DEFAULT_SOURCES_PATH, boards_path: Path | None = None) -> dict[str, SourceConfig]:
    """Return {source name: SourceConfig}: every source in sources.yml, plus one source per company
    board in the boards CSV whose platform is listed under board_platforms. Fails loudly on bad config."""
    from extract.boards import DEFAULT_BOARDS_PATH, board_url, load_boards  # avoids a circular import

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    sources = {name: _source_from_dict(name, raw) for name, raw in (data.get("sources") or {}).items()}

    platforms = data.get("board_platforms") or {}
    for board in load_boards(boards_path or DEFAULT_BOARDS_PATH):
        template = platforms.get(board.platform)
        if template is None:
            raise ValueError(f"company board {board.source_name}: unknown platform '{board.platform}'")
        if board.source_name in sources:
            raise ValueError(f"company board {board.source_name} clashes with a source in sources.yml")
        sources[board.source_name] = _source_from_dict(
            board.source_name,
            template,
            enabled=bool(template.get("enabled")) and board.enabled,
            url=board_url(template["url"], board.slug),
            options={**(template.get("options") or {}), "platform": board.platform, "company": board.company},
        )
    return sources
