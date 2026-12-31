import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import ExtractionError, Extractor, RateLimitedError, SourceDisabledError
from extract.config import SourceConfig, load_sources

URL = "https://example.test/api/jobs"
# Deliberately awkward bytes (odd spacing, non-ASCII) to prove nothing is re-encoded or reformatted.
BODY = '{ "jobs":[ {"title":"Data Engineer – Nairobi"} ] }\n'.encode("utf-8")


class FakeClock:
    def __init__(self):
        self.now = datetime(2025, 1, 15, 6, 0, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


def make_config(**overrides) -> SourceConfig:
    base = dict(name="demo", enabled=True, url=URL, ext="json", min_interval_seconds=3600, params={"a": "1"})
    base.update(overrides)
    return SourceConfig(**base)


@pytest.fixture
def clock():
    return FakeClock()


@responses.activate
def test_saves_response_bytes_unchanged_with_metadata(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY, content_type="application/json")

    result = Extractor(make_config(), raw_dir=tmp_path, clock=clock).run()

    assert result.data_path.name == "20250115T060000Z.json"
    assert result.data_path.read_bytes() == BODY  # byte-for-byte identical
    meta = json.loads(result.meta_path.read_text(encoding="utf-8"))
    assert meta["sha256"] == hashlib.sha256(BODY).hexdigest()
    assert meta["size_bytes"] == len(BODY)
    assert meta["status_code"] == 200
    assert meta["source"] == "demo"
    assert meta["params"] == {"a": "1"}


@responses.activate
def test_http_error_raises_and_writes_nothing(tmp_path, clock):
    responses.add(responses.GET, URL, status=500)

    with pytest.raises(ExtractionError):
        Extractor(make_config(), raw_dir=tmp_path, clock=clock).run()

    assert list(tmp_path.rglob("*")) == []  # no data file, no sidecar, no leftovers


@responses.activate
def test_rate_limit_blocks_second_run_until_interval_passes(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY)
    extractor = Extractor(make_config(min_interval_seconds=3600), raw_dir=tmp_path, clock=clock)
    extractor.run()

    clock.now += timedelta(minutes=30)
    with pytest.raises(RateLimitedError):
        extractor.run()
    assert len(responses.calls) == 1  # the blocked run never hit the network

    clock.now += timedelta(minutes=31)  # now 61 minutes after the first fetch
    second = extractor.run()
    assert second.data_path.exists()
    data_files = [p for p in (tmp_path / "demo").glob("*.json") if not p.name.endswith(".meta.json")]
    assert len(data_files) == 2  # one per successful run


@responses.activate
def test_failed_fetch_does_not_start_the_rate_limit_clock(tmp_path, clock):
    responses.add(responses.GET, URL, status=500)
    extractor = Extractor(make_config(), raw_dir=tmp_path, clock=clock)
    with pytest.raises(ExtractionError):
        extractor.run()

    responses.replace(responses.GET, URL, body=BODY)
    assert extractor.run().data_path.exists()  # allowed immediately, not rate limited


@responses.activate
def test_disabled_source_is_skipped_without_network_call(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY)

    with pytest.raises(SourceDisabledError):
        Extractor(make_config(enabled=False), raw_dir=tmp_path, clock=clock).run()

    assert len(responses.calls) == 0


def test_registry_loads_remotive_with_its_rate_limit():
    sources = load_sources()
    remotive = sources["remotive"]
    assert remotive.enabled is True
    assert remotive.min_interval_seconds >= 6 * 3600  # Remotive asks for max ~4 requests per day
