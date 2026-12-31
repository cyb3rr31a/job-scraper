"""The extractor contract shared by every source.

Flow for one run:  enabled? -> rate limit ok? -> GET -> save raw bytes + sidecar metadata.
The response body is written to disk exactly as received. Nothing is parsed or altered here.
"""
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from extract.config import SourceConfig

DEFAULT_RAW_DIR = Path(__file__).resolve().parent.parent / "raw"
USER_AGENT = os.environ.get("SCRAPER_USER_AGENT", "job-scraper/0.1 (personal job search project)")
TIMEOUT = (10, 30)  # (connect seconds, read seconds)
FILENAME_TIME_FORMAT = "%Y%m%dT%H%M%SZ"  # no colons: Windows forbids them in filenames


class SourceDisabledError(Exception):
    """The source has enabled: false in sources.yml."""


class RateLimitedError(Exception):
    """The last successful fetch was too recent for this source's min_interval_seconds."""


class ExtractionError(Exception):
    """The request failed after retries, or the server returned an error status."""


@dataclass(frozen=True)
class RawResult:
    data_path: Path
    meta_path: Path
    sha256: str
    size_bytes: int


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_session() -> requests.Session:
    """A session that retries transient failures (429 and 5xx) with exponential backoff."""
    retry = Retry(
        total=3,
        backoff_factor=2,  # waits 0s, 4s, 8s between attempts
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers["User-Agent"] = USER_AGENT
    return session


class Extractor:
    def __init__(
        self,
        config: SourceConfig,
        raw_dir: Path = DEFAULT_RAW_DIR,
        session: requests.Session | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ):
        self.config = config
        self.source_dir = Path(raw_dir) / config.name
        self.session = session or build_session()
        self.clock = clock

    # ---- public entry point -------------------------------------------------
    def run(self) -> RawResult:
        self._check_enabled()
        self._check_rate_limit()
        response = self.fetch()
        return self._save(response)

    # ---- steps ---------------------------------------------------------------
    def fetch(self) -> requests.Response:
        """Do the HTTP GET. Sources with unusual requests can override this."""
        try:
            response = self.session.get(self.config.url, params=self.config.params, timeout=TIMEOUT)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ExtractionError(f"{self.config.name}: request failed: {exc}") from exc
        return response

    def _check_enabled(self) -> None:
        if not self.config.enabled:
            raise SourceDisabledError(f"{self.config.name} is disabled in sources.yml")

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
        """Time of the latest successful fetch, read from the newest sidecar file."""
        if not self.source_dir.exists():
            return None
        metas = sorted(self.source_dir.glob("*.meta.json"))  # timestamp names sort chronologically
        if not metas:
            return None
        meta = json.loads(metas[-1].read_text(encoding="utf-8"))
        return datetime.fromisoformat(meta["fetched_at"])

    def _save(self, response: requests.Response) -> RawResult:
        fetched_at = self.clock()
        stamp = fetched_at.strftime(FILENAME_TIME_FORMAT)
        data_path = self.source_dir / f"{stamp}.{self.config.ext}"
        meta_path = self.source_dir / f"{stamp}.meta.json"
        body = response.content  # raw bytes, exactly as sent
        digest = hashlib.sha256(body).hexdigest()

        meta = {
            "source": self.config.name,
            "url": response.url,
            "params": self.config.params,
            "status_code": response.status_code,
            "content_type": response.headers.get("Content-Type"),
            "fetched_at": fetched_at.isoformat(),
            "sha256": digest,
            "size_bytes": len(body),
            "data_file": data_path.name,
        }
        self.source_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(data_path, body)
        _atomic_write(meta_path, json.dumps(meta, indent=2).encode("utf-8"))  # written last = success marker
        return RawResult(data_path, meta_path, digest, len(body))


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
