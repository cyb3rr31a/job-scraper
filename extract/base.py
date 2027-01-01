"""The extractor contract shared by every source.

One run of a source:  enabled? -> rate limit ok? -> fetch page 1, 2, ... -> write the run manifest.

Files written for a run with id R (a UTC timestamp) in raw/<source>/:
  R-p001.<ext>        page 1, exactly the bytes the source sent
  R-p001.meta.json    page 1 metadata (written after its data file)
  ...
  R.run.json          the run manifest, written last and only if every page was fetched

A run without a manifest failed part-way. Its pages are kept and loaded as observations,
but the lifecycle never treats it as proof that a job disappeared.
A manifest with "complete": false means the run hit max_pages, so it also proves nothing.

Secrets: url, params and json_body may contain ${ENV_VAR} placeholders. They are resolved only
when the request is sent. Files always record the placeholder, never the value.
"""
import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Mapping

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from extract.config import SourceConfig

DEFAULT_RAW_DIR = Path(__file__).resolve().parent.parent / "raw"
USER_AGENT = os.environ.get("SCRAPER_USER_AGENT", "job-scraper/0.1 (personal job search project)")
TIMEOUT = (10, 30)  # (connect seconds, read seconds)
FILENAME_TIME_FORMAT = "%Y%m%dT%H%M%SZ"  # no colons: Windows forbids them in filenames
PLACEHOLDER = re.compile(r"\$\{([A-Z0-9_]+)\}")


class SourceDisabledError(Exception):
    """The source has enabled: false in sources.yml."""


class RateLimitedError(Exception):
    """The last fetch was too recent for this source's min_interval_seconds."""


class ExtractionError(Exception):
    """A request failed after retries, the server returned an error status, or the run can't start."""


class MissingCredentialError(ExtractionError):
    """A ${ENV_VAR} placeholder refers to an environment variable that isn't set."""


@dataclass(frozen=True)
class PageRequest:
    """One HTTP request. Values are templates: they may still contain ${ENV_VAR} placeholders."""
    url: str
    params: dict = field(default_factory=dict)
    method: str = "GET"
    json_body: dict | None = None


@dataclass(frozen=True)
class PageResult:
    page: int
    data_path: Path
    meta_path: Path
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class RunResult:
    source: str
    run_id: str
    pages: list[PageResult]
    complete: bool
    manifest_path: Path


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_session() -> requests.Session:
    """A session that retries transient failures (429 and 5xx) with exponential backoff."""
    retry = Retry(
        total=3,
        backoff_factor=2,  # waits 0s, 4s, 8s between attempts
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers["User-Agent"] = USER_AGENT
    return session


class Extractor:
    """Generic extractor: one GET (or POST) per run. Subclasses override next_request() to paginate."""

    def __init__(
        self,
        config: SourceConfig,
        raw_dir: Path = DEFAULT_RAW_DIR,
        session: requests.Session | None = None,
        clock: Callable[[], datetime] = _utc_now,
        sleep: Callable[[float], None] = time.sleep,
        env: Mapping[str, str] | None = None,
    ):
        self.config = config
        self.source_dir = Path(raw_dir) / config.name
        self.session = session or build_session()
        self.clock = clock
        self.sleep = sleep
        self.env = os.environ if env is None else env
        self._secrets: set[str] = set()

    # ---- pagination hooks (override in subclasses) ------------------------------
    def first_request(self) -> PageRequest | None:
        c = self.config
        return PageRequest(c.url, dict(c.params), c.method, c.json_body)

    def next_request(self, previous: PageRequest, response: requests.Response, page: int) -> PageRequest | None:
        """Return the request for the next page, or None when the run is finished."""
        return None

    # ---- public entry point -------------------------------------------------------
    def run(self) -> RunResult:
        self._check_enabled()
        self._check_rate_limit()
        started_at = self.clock()
        run_id = started_at.strftime(FILENAME_TIME_FORMAT)
        self._check_no_collision(run_id)

        pages: list[PageResult] = []
        complete = True
        request = self.first_request()
        while request is not None:
            if len(pages) >= self.config.max_pages:
                complete = False  # there was more to fetch: this run can't prove a job disappeared
                break
            if pages and self.config.page_delay_seconds:
                self.sleep(self.config.page_delay_seconds)
            response = self._send(request)
            pages.append(self._save_page(run_id, len(pages) + 1, request, response))
            request = self.next_request(request, response, len(pages))

        manifest_path = self._save_manifest(run_id, started_at, pages, complete)
        return RunResult(self.config.name, run_id, pages, complete, manifest_path)

    # ---- steps --------------------------------------------------------------------
    def _check_enabled(self) -> None:
        if not self.config.enabled:
            # sources.yml for feeds; company_boards.csv (or board_platforms) for company boards
            raise SourceDisabledError(f"{self.config.name} is disabled")

    def _check_rate_limit(self) -> None:
        last = self._last_fetch_time()
        if last is None:
            return
        wait = last + timedelta(seconds=self.config.min_interval_seconds) - self.clock()
        if wait > timedelta(0):
            raise RateLimitedError(
                f"{self.config.name}: last fetch at {last.isoformat()}, "
                f"try again in {int(wait.total_seconds())}s"
            )

    def _last_fetch_time(self) -> datetime | None:
        """Time of the latest page saved, from the newest page sidecar. Partial runs count too,
        because they did send requests."""
        if not self.source_dir.exists():
            return None
        metas = sorted(self.source_dir.glob("*.meta.json"))  # timestamp names sort chronologically
        if not metas:
            return None
        meta = json.loads(metas[-1].read_text(encoding="utf-8"))
        return datetime.fromisoformat(meta["fetched_at"])

    def _check_no_collision(self, run_id: str) -> None:
        if self.source_dir.exists() and any(self.source_dir.glob(f"{run_id}*")):
            raise ExtractionError(f"{self.config.name}: files for run {run_id} already exist")

    def _resolve(self, value):
        """Replace ${ENV_VAR} placeholders with their values, remembering them for redaction."""
        if isinstance(value, str):
            def sub(match):
                name = match.group(1)
                if not self.env.get(name):
                    raise MissingCredentialError(f"{self.config.name}: environment variable {name} is not set")
                self._secrets.add(self.env[name])
                return self.env[name]
            return PLACEHOLDER.sub(sub, value)
        if isinstance(value, dict):
            return {k: self._resolve(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._resolve(v) for v in value]
        return value

    def _redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    def _send(self, request: PageRequest) -> requests.Response:
        url = self._resolve(request.url)
        params = self._resolve(request.params)
        body = self._resolve(request.json_body)
        try:
            response = self.session.request(request.method, url, params=params, json=body, timeout=TIMEOUT)
            response.raise_for_status()
        except requests.RequestException as exc:
            # exception text often contains the full URL, so strip secrets before re-raising
            raise ExtractionError(self._redact(f"{self.config.name}: request failed: {exc}")) from None
        return response

    def _save_page(self, run_id: str, page: int, request: PageRequest, response: requests.Response) -> PageResult:
        stem = f"{run_id}-p{page:03d}"
        data_path = self.source_dir / f"{stem}.{self.config.ext}"
        meta_path = self.source_dir / f"{stem}.meta.json"
        body = response.content  # raw bytes, exactly as sent
        digest = hashlib.sha256(body).hexdigest()
        meta = {
            "source": self.config.name,
            "run_id": run_id,
            "page": page,
            "url": request.url,              # template, never the resolved URL
            "params": request.params,        # template
            "method": request.method,
            "json_body": request.json_body,  # template
            "status_code": response.status_code,
            "content_type": response.headers.get("Content-Type"),
            "fetched_at": self.clock().isoformat(),
            "sha256": digest,
            "size_bytes": len(body),
            "data_file": data_path.name,
        }
        self.source_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(data_path, body)
        _atomic_write(meta_path, json.dumps(meta, indent=2).encode("utf-8"))  # sidecar after data
        return PageResult(page, data_path, meta_path, digest, len(body))

    def _save_manifest(self, run_id: str, started_at: datetime, pages: list[PageResult], complete: bool) -> Path:
        path = self.source_dir / f"{run_id}.run.json"
        manifest = {
            "source": self.config.name,
            "run_id": run_id,
            "started_at": started_at.isoformat(),
            "finished_at": self.clock().isoformat(),
            "pages": len(pages),
            "complete": complete,
            "data_files": [p.data_path.name for p in pages],
        }
        self.source_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, json.dumps(manifest, indent=2).encode("utf-8"))
        return path


def _atomic_write(path: Path, data: bytes) -> None:
    """Write to a temp file in the same folder, then rename, so readers never see a partial file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
