import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from extract.base import (
    ExtractionError,
    Extractor,
    MissingCredentialError,
    RateLimitedError,
    SourceDisabledError,
)
from extract.config import SourceConfig, load_sources
from extract.sources import EXTRACTORS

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


def page_files(folder):
    return [p for p in folder.glob("*.json") if not p.name.endswith((".meta.json", ".run.json"))]


@pytest.fixture
def clock():
    return FakeClock()


@responses.activate
def test_saves_page_bytes_unchanged_with_sidecar_and_manifest(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY, content_type="application/json")

    result = Extractor(make_config(), raw_dir=tmp_path, clock=clock).run()

    assert result.run_id == "20250115T060000Z"
    assert result.complete is True
    page = result.pages[0]
    assert page.data_path.name == "20250115T060000Z-p001.json"
    assert page.data_path.read_bytes() == BODY  # byte-for-byte identical
    meta = json.loads(page.meta_path.read_text(encoding="utf-8"))
    assert meta["sha256"] == hashlib.sha256(BODY).hexdigest()
    assert (meta["run_id"], meta["page"], meta["status_code"], meta["params"]) == ("20250115T060000Z", 1, 200, {"a": "1"})
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert result.manifest_path.name == "20250115T060000Z.run.json"
    assert (manifest["pages"], manifest["complete"]) == (1, True)
    assert manifest["data_files"] == ["20250115T060000Z-p001.json"]


@responses.activate
def test_http_error_raises_and_writes_nothing(tmp_path, clock):
    responses.add(responses.GET, URL, status=500)

    with pytest.raises(ExtractionError):
        Extractor(make_config(), raw_dir=tmp_path, clock=clock).run()

    assert list(tmp_path.rglob("*")) == []  # no page, no sidecar, no manifest, no leftovers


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
    extractor.run()
    assert len(page_files(tmp_path / "demo")) == 2  # one page per successful run


@responses.activate
def test_failed_fetch_does_not_start_the_rate_limit_clock(tmp_path, clock):
    responses.add(responses.GET, URL, status=500)
    extractor = Extractor(make_config(), raw_dir=tmp_path, clock=clock)
    with pytest.raises(ExtractionError):
        extractor.run()

    responses.replace(responses.GET, URL, body=BODY)
    assert extractor.run().pages[0].data_path.exists()  # allowed immediately, not rate limited


@responses.activate
def test_disabled_source_is_skipped_without_network_call(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY)

    with pytest.raises(SourceDisabledError):
        Extractor(make_config(enabled=False), raw_dir=tmp_path, clock=clock).run()

    assert len(responses.calls) == 0


@responses.activate
def test_same_run_id_twice_is_refused_instead_of_overwriting(tmp_path, clock):
    responses.add(responses.GET, URL, body=BODY)
    extractor = Extractor(make_config(min_interval_seconds=0), raw_dir=tmp_path, clock=clock)
    extractor.run()

    with pytest.raises(ExtractionError):
        extractor.run()  # same clock second, same run id


@responses.activate
def test_secret_placeholders_are_sent_but_never_written(tmp_path, clock):
    responses.add(responses.GET, "https://example.test/api/s3cret-key", body=BODY)
    config = make_config(url="https://example.test/api/${TEST_KEY}", params={"app": "${TEST_APP}"})
    env = {"TEST_KEY": "s3cret-key", "TEST_APP": "my-app-name"}

    result = Extractor(config, raw_dir=tmp_path, clock=clock, env=env).run()

    assert responses.calls[0].request.url == "https://example.test/api/s3cret-key?app=my-app-name"
    for path in tmp_path.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "s3cret-key" not in text and "my-app-name" not in text
    meta = json.loads(result.pages[0].meta_path.read_text(encoding="utf-8"))
    assert meta["url"] == "https://example.test/api/${TEST_KEY}"


@responses.activate
def test_error_message_does_not_leak_secrets(tmp_path, clock):
    responses.add(responses.GET, "https://example.test/api/s3cret-key", status=403)
    config = make_config(url="https://example.test/api/${TEST_KEY}")

    with pytest.raises(ExtractionError) as err:
        Extractor(config, raw_dir=tmp_path, clock=clock, env={"TEST_KEY": "s3cret-key"}).run()

    assert "s3cret-key" not in str(err.value)
    assert "***" in str(err.value)


@responses.activate
def test_missing_credential_fails_before_any_request(tmp_path, clock):
    config = make_config(url="https://example.test/api/${TEST_KEY}")

    with pytest.raises(MissingCredentialError):
        Extractor(config, raw_dir=tmp_path, clock=clock, env={}).run()

    assert len(responses.calls) == 0


def test_registry_loads_every_source_with_a_known_extractor():
    sources = load_sources()
    assert sources["remotive"].min_interval_seconds >= 6 * 3600  # Remotive asks for max ~4 requests per day
    for name, cfg in sources.items():
        assert cfg.extractor in EXTRACTORS, f"{name} uses unknown extractor {cfg.extractor}"


def test_sources_needing_credentials_are_disabled_until_configured():
    sources = load_sources()
    for name in ("reliefweb", "jooble", "weworkremotely"):
        assert sources[name].enabled is False
