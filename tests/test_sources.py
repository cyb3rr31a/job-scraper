"""Pagination for each source type, against fake HTTP responses."""
import json
from datetime import datetime, timezone

import pytest
import responses
from responses import matchers

from extract.config import SourceConfig
from extract.sources import (
    HimalayasExtractor,
    JobicyExtractor,
    JobicyStatusExtractor,
    JoobleExtractor,
    ReliefWebExtractor,
)

CLOCK = lambda: datetime(2025, 1, 15, 6, 0, 0, tzinfo=timezone.utc)  # noqa: E731


def cfg(name, url, **kw):
    return SourceConfig(name=name, enabled=True, url=url, ext="json", min_interval_seconds=0, **kw)


def manifest(result):
    return json.loads(result.manifest_path.read_text(encoding="utf-8"))


@pytest.fixture
def sleeps():
    return []


def make(cls, config, tmp_path, sleeps, **kw):
    return cls(config, raw_dir=tmp_path, clock=CLOCK, sleep=sleeps.append, **kw)


@responses.activate
def test_jobicy_follows_next_cursor_keeping_filters(tmp_path, sleeps):
    url = "https://jobicy.test/api/jobs"
    responses.add(responses.GET, url, json={"jobs": [{"id": 1}], "nextCursor": "c1"},
                  match=[matchers.query_param_matcher({"count": "100"})])
    responses.add(responses.GET, url, json={"jobs": [{"id": 2}], "nextCursor": "c2"},
                  match=[matchers.query_param_matcher({"count": "100", "cursor": "c1"})])
    responses.add(responses.GET, url, json={"jobs": [{"id": 3}], "nextCursor": None},
                  match=[matchers.query_param_matcher({"count": "100", "cursor": "c2"})])
    config = cfg("jobicy", url, max_pages=10, page_delay_seconds=1, params={"count": 100})

    result = make(JobicyExtractor, config, tmp_path, sleeps).run()

    assert [p.page for p in result.pages] == [1, 2, 3]
    assert result.complete is True
    assert manifest(result)["pages"] == 3
    assert sleeps == [1, 1]  # a pause between pages, none before the first


@responses.activate
def test_run_that_hits_max_pages_is_marked_incomplete(tmp_path, sleeps):
    url = "https://jobicy.test/api/jobs"
    responses.add(responses.GET, url, json={"jobs": [{"id": 1}], "nextCursor": "more"})
    config = cfg("jobicy", url, max_pages=2)

    result = make(JobicyExtractor, config, tmp_path, sleeps).run()

    assert len(result.pages) == 2
    assert result.complete is False
    assert manifest(result)["complete"] is False
    assert len(responses.calls) == 2  # stopped at the cap, no third request


@responses.activate
def test_himalayas_pages_each_query_until_an_empty_page(tmp_path, sleeps):
    url = "https://himalayas.test/jobs/api/search"
    base = {"country": "KE", "sort": "recent"}

    def page(q, n, jobs):
        responses.add(responses.GET, url, json={"jobs": jobs},
                      match=[matchers.query_param_matcher({**base, "q": q, "page": str(n)})])

    page("data", 1, [{"guid": "a"}])
    page("data", 2, [{"guid": "b"}])  # short page: must not stop the query
    page("data", 3, [])
    page("ml", 1, [])
    config = cfg("himalayas", url, max_pages=10, params=base, options={"queries": ["data", "ml"]})

    result = make(HimalayasExtractor, config, tmp_path, sleeps).run()

    assert len(result.pages) == 4
    assert result.complete is True


@responses.activate
def test_jooble_posts_body_with_page_number_and_stops_on_empty(tmp_path, sleeps):
    url = "https://jooble.test/api/key123"
    body = {"keywords": "data", "location": "Kenya"}
    responses.add(responses.POST, url, json={"jobs": [{"id": 1}]},
                  match=[matchers.json_params_matcher({**body, "page": 1})])
    responses.add(responses.POST, url, json={"jobs": []},
                  match=[matchers.json_params_matcher({**body, "page": 2})])
    config = cfg("jooble", "https://jooble.test/api/${JOOBLE_API_KEY}", max_pages=5, json_body=body)

    result = make(JoobleExtractor, config, tmp_path, sleeps, env={"JOOBLE_API_KEY": "key123"}).run()

    assert len(result.pages) == 2
    assert result.complete is True
    meta = json.loads(result.pages[0].meta_path.read_text(encoding="utf-8"))
    assert meta["method"] == "POST"
    assert meta["json_body"] == {**body, "page": 1}
    assert "key123" not in result.pages[0].meta_path.read_text(encoding="utf-8")


@responses.activate
def test_reliefweb_offsets_until_a_short_page(tmp_path, sleeps):
    url = "https://reliefweb.test/v2/jobs"
    params = {"appname": "app", "limit": "2"}
    responses.add(responses.GET, url, json={"data": [{"id": 1}, {"id": 2}]},
                  match=[matchers.query_param_matcher({**params, "offset": "0"})])
    responses.add(responses.GET, url, json={"data": [{"id": 3}]},
                  match=[matchers.query_param_matcher({**params, "offset": "2"})])
    config = cfg("reliefweb", url, max_pages=5, params={"appname": "app", "limit": 2})

    result = make(ReliefWebExtractor, config, tmp_path, sleeps).run()

    assert len(result.pages) == 2
    assert result.complete is True


@responses.activate
def test_jobicy_status_checks_ids_in_batches_of_100(tmp_path, sleeps):
    url = "https://jobicy.test/api/jobs/status"
    responses.add(responses.GET, url, json={"jobs": []})
    ids = [str(i) for i in range(1, 251)]  # 250 ids -> 100 + 100 + 50
    config = cfg("jobicy_status", url, max_pages=10)

    result = make(JobicyStatusExtractor, config, tmp_path, sleeps, ids=ids).run()

    sent = [call.request.params["ids"].split(",") for call in responses.calls]
    assert [len(batch) for batch in sent] == [100, 100, 50]
    assert sent[0][0] == "1" and sent[2][-1] == "250"
    assert result.complete is True
