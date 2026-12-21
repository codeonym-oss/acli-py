"""Reading answers from any product: the items in one, and how to ask for the next page.

Atlassian's APIs page in half a dozen ways. `next_page` knows them by what the answer holds, so
one piece of code pages through them all.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlsplit

# Where answers keep their items, most telling first.
ITEM_KEYS = ("values", "results", "data", "issues", "Resources", "items", "entities")
# The parameters that ask for another page.
TURNING = frozenset(
    ("cursor", "nextPageToken", "startAt", "start", "startIndex", "offset", "page", "after")
)
# Lists beside the items that are not the items themselves.
ASIDES = ("warningMessages", "errors", "errorMessages", "warnings", "schemas", "expand", "links")


@dataclass(frozen=True)
class Answer:
    """What a call was answered with: JSON or text in `data`, or raw bytes in `content`.

    A write in a dry run is only `planned`; a download may be `saved_to` a file.
    """

    data: Any = None
    content: bytes | None = None
    type: str = ""
    planned: bool = False
    saved_to: str = ""


def items_key(data: Any) -> str | None:
    """Return the key of the list of items in an answer, or None when it holds none."""
    if not isinstance(data, dict):
        return None
    for key in ITEM_KEYS:
        if isinstance(data.get(key), list):
            return key
    # One list among paging fields (`{"startAt": 0, "worklogs": […]}`) is the items.
    lists = [k for k, v in data.items() if isinstance(v, list) and k not in ASIDES]
    if len(lists) == 1 and not any(k in data for k in ("id", "key", "name", "title", "accountId")):
        return lists[0]
    return None


def items(data: Any) -> list[Any] | None:
    """Return the items of an answer, or None when it is one thing rather than a list."""
    if isinstance(data, list):
        return data
    key = items_key(data)
    return list(data[key]) if key else None


def _link(data: Mapping[str, Any]) -> str | None:
    """Return the link to the next page, wherever the answer keeps it."""
    for holder in (data.get("_links"), data.get("links"), data):
        if isinstance(holder, Mapping) and isinstance(holder.get("next"), str) and holder["next"]:
            return holder["next"]
    paging = data.get("paging")
    if isinstance(paging, Mapping) and isinstance(paging.get("next"), str):
        return paging["next"] or None
    return None


def next_page(
    data: Any, query: Mapping[str, Any], accepts: frozenset[str], first: int = 1
) -> dict[str, Any] | None:
    """Return the query values that ask for the next page, or None after the last.

    `query` is what this page was asked with and `accepts` the query (or body) parameters the
    operation takes; `first` is the number of the first page. Only values are ever taken from a
    link, never its address: a request goes where the operation says, with the credentials meant
    for it.
    """
    if isinstance(data, list):
        return _next_numbered(data, query, accepts, first)
    if not isinstance(data, dict):
        return None
    if token := data.get("nextPageToken"):
        return None if data.get("isLast") is True else {"nextPageToken": token}
    if link := _link(data):
        if "://" not in link and "?" not in link and "cursor" in accepts:
            return {"cursor": link}  # the admin APIs answer with the bare cursor
        found = dict(parse_qsl(urlsplit(link).query))
        moved = {
            k: v
            for k, v in found.items()
            if not isinstance(query.get(k), list) and str(query.get(k)) != v
        }
        return moved or None
    for name in ("cursor", "nextCursor"):
        if data.get(name) and "cursor" in accepts and data[name] != query.get("cursor"):
            return {"cursor": data[name]}
    turning = data.get("pageInfo")
    if isinstance(turning, Mapping) and "after" in accepts:
        more = turning.get("hasNextPage") and turning.get("endCursor")
        return {"after": turning["endCursor"]} if more else None
    found_items = items(data) or []
    if not found_items or data.get("isLast") is True or data.get("isLastPage") is True:
        return None
    if "totalResults" in data:  # SCIM counts from 1
        start = int(data.get("startIndex") or 1) + len(found_items)
        return {"startIndex": start} if start <= int(data["totalResults"]) else None
    for name in ("startAt", "offset"):
        if name in accepts and (name in data or "total" in data):
            start = int(data.get(name) or query.get(name) or 0) + len(found_items)
            done = "total" in data and start >= int(data["total"])
            return None if done else {name: start}
    return None


def _next_numbered(
    data: list[Any], query: Mapping[str, Any], accepts: frozenset[str], first: int
) -> dict[str, Any] | None:
    """Return the next page of a bare list, which only says it is over by being short."""
    if not data:
        return None
    if {"startAt", "maxResults"} <= accepts:
        size = query.get("maxResults")
        if size is not None and len(data) < int(size):
            return None
        return {"startAt": int(query.get("startAt") or 0) + len(data)}
    if "page" in accepts:
        size = query.get("per_page" if "per_page" in accepts else "limit")
        if size is not None and len(data) < int(size):
            return None
        return {"page": int(query.get("page") or first) + 1}
    return None


def turns_pages(accepts: frozenset[str]) -> bool:
    """Return whether an operation can be asked for another page, rather than only a bigger one."""
    return bool(accepts & TURNING)


def page_size_param(accepts: frozenset[str]) -> str | None:
    """Return the parameter that says how many items a page holds."""
    names = ("maxResults", "limit", "pagelen", "per_page", "size", "count", "resultPerPage",
             "first")  # fmt: skip
    return next((n for n in names if n in accepts), None)
