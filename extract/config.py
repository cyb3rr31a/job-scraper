"""Load and validate the source registry (config/sources.yml)."""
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


def load_sources(path: Path = DEFAULT_SOURCES_PATH) -> dict[str, SourceConfig]:
    """Read the YAML file and return {source name: SourceConfig}. Fails loudly on bad config."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    sources = {}
    for name, raw in (data.get("sources") or {}).items():
        missing = [k for k in REQUIRED_KEYS if k not in raw]
        if missing:
            raise ValueError(f"source '{name}' is missing required keys: {missing}")
        max_pages = int(raw.get("max_pages", 1))
        if max_pages < 1:
            raise ValueError(f"source '{name}': max_pages must be at least 1")
        sources[name] = SourceConfig(
            name=name,
            enabled=bool(raw["enabled"]),
            url=raw["url"],
            ext=raw["ext"].lstrip("."),
            min_interval_seconds=int(raw["min_interval_seconds"]),
            params=raw.get("params") or {},
            extractor=raw.get("extractor", "generic"),
            max_pages=max_pages,
            page_delay_seconds=float(raw.get("page_delay_seconds", 0)),
            method=raw.get("method", "GET").upper(),
            json_body=raw.get("json_body"),
            options=raw.get("options") or {},
        )
    return sources
