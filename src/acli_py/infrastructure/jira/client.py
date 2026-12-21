"""A Jira Cloud REST client (platform v3 and Agile 1.0) with retries and a dry-run mode.

In dry-run mode every read still goes to Jira, so commands can resolve their targets and
show real names, but no write leaves the machine: each one is recorded as a `PlannedRequest`,
handed to `on_plan`, and answered with a stand-in response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from requests.auth import HTTPBasicAuth

from acli_py.application.dry_run import DRY_RUN_ID as DRY_RUN_ID
from acli_py.infrastructure.http import HttpClient

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    import requests

    from acli_py.application.dry_run import PlannedRequest

API = "/rest/api/3"
AGILE = "/rest/agile/1.0"
PAGE_SIZE = 50
SEARCH_PAGE_SIZE = 100

# POSTs that only read. They run even in dry-run mode.
READ_ONLY_POSTS = (
    f"{API}/search/jql",
    f"{API}/search/approximate-count",
    f"{API}/issue/bulkfetch",
    f"{API}/jql/parse",
)


def normalize_url(url: str) -> str:
    """Return the site URL with a scheme and no trailing slash."""
    url = url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    return url


def site_host(url: str) -> str:
    """Return the host part of a site URL."""
    return normalize_url(url).split("://", 1)[1].split("/", 1)[0]


class JiraClient(HttpClient):
    """Jira Cloud REST calls, with retries and an optional dry run."""

    def __init__(
        self,
        base_url: str,
        email: str,
        token: str,
        *,
        dry_run: bool = False,
        on_response: Callable[[requests.Response], None] | None = None,
        on_plan: Callable[[PlannedRequest], None] | None = None,
        retries: int = 5,
    ) -> None:
        super().__init__(
            normalize_url(base_url),
            HTTPBasicAuth(email, token),
            dry_run=dry_run,
            on_response=on_response,
            on_plan=on_plan,
            retries=retries,
        )

    def is_write(self, method: str, path: str) -> bool:
        """Return whether a request changes something in Jira."""
        method = method.upper()
        if method in ("GET", "HEAD", "OPTIONS"):
            return False
        return not (method == "POST" and path.split("?", 1)[0] in READ_ONLY_POSTS)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        raw: bool = False,
    ) -> Any:
        """Send a request and return its JSON (or the response itself with `raw`)."""
        resp = self.send(
            method,
            path,
            writes=self.is_write(method, path),
            params=params,
            body=body,
            files=files,
            headers=headers,
            stream=raw,
        )
        if resp is None:
            return {"id": DRY_RUN_ID, "key": DRY_RUN_ID, "dryRun": True}
        if raw:
            return resp
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            return resp.text

    def get(self, path: str, **params: Any) -> Any:
        """GET a JSON resource."""
        return self.request("GET", path, params=params)

    def post(self, path: str, body: Any = None, **params: Any) -> Any:
        """POST a JSON body and return the JSON response."""
        return self.request("POST", path, params=params, body=body)

    def put(self, path: str, body: Any = None, **params: Any) -> Any:
        """PUT a JSON body and return the JSON response."""
        return self.request("PUT", path, params=params, body=body)

    def delete(self, path: str, **params: Any) -> Any:
        """DELETE a resource."""
        return self.request("DELETE", path, params=params)

    # ── pagination ───────────────────────────────────────────────────────────

    def paged(
        self,
        path: str,
        *,
        limit: int | None = None,
        key: str = "values",
        page_size: int = PAGE_SIZE,
        **params: Any,
    ) -> Iterator[dict]:
        """Yield items from a startAt/maxResults endpoint, up to `limit` (None: all)."""
        start = 0
        seen = 0
        while True:
            size = page_size if limit is None else min(page_size, limit - seen)
            data = self.get(path, startAt=start, maxResults=size, **params)
            page = data if isinstance(data, list) else data.get(key, [])
            for item in page:
                yield item
                seen += 1
                if limit is not None and seen >= limit:
                    return
            start += len(page)
            if not page or (isinstance(data, list) and len(page) < size):
                return
            if isinstance(data, dict):
                if data.get("isLast") is True:
                    return
                if "total" in data and start >= data["total"]:
                    return

    def search(
        self,
        jql: str,
        fields: list[str] | None = None,
        *,
        limit: int | None = None,
        expand: str | None = None,
    ) -> Iterator[dict]:
        """Yield issues matching `jql`, up to `limit` (None: all)."""
        token: str | None = None
        seen = 0
        while True:
            size = SEARCH_PAGE_SIZE if limit is None else min(SEARCH_PAGE_SIZE, limit - seen)
            body: dict[str, Any] = {"jql": jql, "maxResults": size, "fields": fields or ["key"]}
            if expand:
                body["expand"] = expand
            if token:
                body["nextPageToken"] = token
            data = self.post(f"{API}/search/jql", body)
            for issue in data.get("issues", []):
                yield issue
                seen += 1
                if limit is not None and seen >= limit:
                    return
            token = data.get("nextPageToken")
            if not token or data.get("isLast", False):
                return

    def search_page(
        self, jql: str, fields: list[str], *, size: int = PAGE_SIZE, token: str | None = None
    ) -> tuple[list[dict], str | None]:
        """Return one page of issues matching `jql`, and the token of the next (None: last)."""
        body: dict[str, Any] = {"jql": jql, "maxResults": size, "fields": fields}
        if token:
            body["nextPageToken"] = token
        data = self.post(f"{API}/search/jql", body)
        following = None if data.get("isLast", False) else data.get("nextPageToken")
        return list(data.get("issues", [])), following

    def validate_jql(self, jql: str) -> list[str]:
        """Return Jira's errors for `jql` (empty when it is valid)."""
        data = self.post(f"{API}/jql/parse", {"queries": [jql]}, validation="strict")
        queries = data.get("queries") or [{}]
        return list(queries[0].get("errors") or [])

    def count(self, jql: str) -> int:
        """Return Jira's approximate count of issues matching `jql`."""
        return int(self.post(f"{API}/search/approximate-count", {"jql": jql}).get("count", 0))

    # ── common reads ─────────────────────────────────────────────────────────

    def myself(self) -> dict:
        """Return the calling account's profile."""
        return self.get(f"{API}/myself")

    def issue(self, key: str, fields: list[str] | None = None, expand: str | None = None) -> dict:
        """Return one issue."""
        params: dict[str, Any] = {"expand": expand}
        if fields:
            params["fields"] = ",".join(fields)
        return self.get(f"{API}/issue/{key}", **params)

    def fields(self) -> list[dict]:
        """Return every field on the site."""
        return self.get(f"{API}/field")

    def transitions(self, key: str) -> list[dict]:
        """Return the transitions available on an issue now."""
        return self.get(f"{API}/issue/{key}/transitions").get("transitions", [])

    def link_types(self) -> list[dict]:
        """Return the issue link types."""
        return self.get(f"{API}/issueLinkType").get("issueLinkTypes", [])

    def filter(self, filter_id: str) -> dict:
        """Return a saved filter."""
        return self.get(f"{API}/filter/{filter_id}")

    def download(self, path: str, dest: Path) -> int:
        """Stream a binary resource to `dest`, returning the bytes written."""
        resp = self.request("GET", path, headers={"Accept": "*/*"}, raw=True)
        written = 0
        with resp, dest.open("wb") as handle:
            for chunk in resp.iter_content(chunk_size=65536):
                handle.write(chunk)
                written += len(chunk)
        return written
