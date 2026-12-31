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
    url: str
    ext: str
    min_interval_seconds: int
    params: dict = field(default_factory=dict)


def load_sources(path: Path = DEFAULT_SOURCES_PATH) -> dict[str, SourceConfig]:
    """Read the YAML file and return {source name: SourceConfig}. Fails loudly on bad config."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    sources = {}
    for name, raw in (data.get("sources") or {}).items():
        missing = [k for k in REQUIRED_KEYS if k not in raw]
        if missing:
            raise ValueError(f"source '{name}' is missing required keys: {missing}")
        sources[name] = SourceConfig(
            name=name,
            enabled=bool(raw["enabled"]),
            url=raw["url"],
            ext=raw["ext"].lstrip("."),
            min_interval_seconds=int(raw["min_interval_seconds"]),
            params=raw.get("params") or {},
        )
    return sources
