"""Source-specific pagination. Each class only decides what the next request is.
Everything else (rate limits, raw files, manifests, secrets) comes from extract.base.Extractor.
"""
from dataclasses import replace

import requests

from extract.base import Extractor, PageRequest


class JobicyExtractor(Extractor):
    """Cursor pagination: repeat the same filters plus the response's nextCursor until it is null."""

    def next_request(self, previous, response, page):
        cursor = response.json().get("nextCursor")
        if not cursor:
            return None
        return replace(previous, params={**self.config.params, "cursor": cursor})


class HimalayasExtractor(Extractor):
    """Search pagination: for each query in options.queries, page=1, 2, ... until a page has no jobs.
    Himalayas says short pages can happen before the end, so only an empty page stops a query."""

    def _queries(self) -> list[str | None]:
        return list(self.config.options.get("queries") or [None])

    def _request(self, query: str | None, page: int) -> PageRequest:
        params = {**self.config.params, "page": page}
        if query is not None:
            params["q"] = query
        return PageRequest(self.config.url, params)

    def first_request(self):
        return self._request(self._queries()[0], 1)

    def next_request(self, previous, response, page):
        queries = self._queries()
        query = previous.params.get("q")
        if response.json().get("jobs"):
            return self._request(query, previous.params["page"] + 1)
        index = queries.index(query)
        if index + 1 < len(queries):
            return self._request(queries[index + 1], 1)
        return None


class JoobleExtractor(Extractor):
    """POST search: the JSON body carries the page number. Stops on a page with no jobs."""

    def first_request(self):
        body = {**(self.config.json_body or {}), "page": 1}
        return PageRequest(self.config.url, dict(self.config.params), "POST", body)

    def next_request(self, previous, response, page):
        if not response.json().get("jobs"):
            return None
        return replace(previous, json_body={**previous.json_body, "page": previous.json_body["page"] + 1})


class ReliefWebExtractor(Extractor):
    """Offset pagination: offset grows by limit until a page returns fewer than limit items."""

    def first_request(self):
        return PageRequest(self.config.url, {**self.config.params, "offset": 0})

    def next_request(self, previous, response, page):
        limit = int(self.config.params.get("limit", 10))
        if len(response.json().get("data") or []) < limit:
            return None
        return replace(previous, params={**previous.params, "offset": previous.params["offset"] + limit})


class JobicyStatusExtractor(Extractor):
    """Checks whether stored Jobicy jobs are still open. One request per batch of up to 100 ids.
    The ids are decided by the caller (see extract.jobicy_status), not by the config."""

    BATCH = 100

    def __init__(self, config, ids: list[str], **kwargs):
        super().__init__(config, **kwargs)
        self._batches = [ids[i:i + self.BATCH] for i in range(0, len(ids), self.BATCH)]

    def _request(self, index: int) -> PageRequest:
        return PageRequest(self.config.url, {**self.config.params, "ids": ",".join(self._batches[index])})

    def first_request(self):
        return self._request(0) if self._batches else None

    def next_request(self, previous, response, page):
        return self._request(page) if page < len(self._batches) else None


EXTRACTORS: dict[str, type[Extractor]] = {
    "generic": Extractor,
    "jobicy": JobicyExtractor,
    "himalayas": HimalayasExtractor,
    "jooble": JoobleExtractor,
    "reliefweb": ReliefWebExtractor,
    "jobicy_status": JobicyStatusExtractor,
}
