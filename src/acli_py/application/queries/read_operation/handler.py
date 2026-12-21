from __future__ import annotations

from typing import Any

from mediary.cqrs import query_handler

from acli_py.application.ports import RestApi
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.domain.rest.answers import Answer, items, next_page, page_size_param, turns_pages
from acli_py.domain.rest.call import Call

BIGGEST_PAGE = 100


@query_handler
def read_operation(request: ReadOperation, api: RestApi) -> AnswerView:
    """Send the call, and follow its pages as far as asked."""
    if request.save_to is not None:
        return AnswerView(api.send(request.call, request.save_to))
    paging = request.all_pages or request.limit is not None
    call = _sized(request) if paging else request.call
    answer = api.send(call)
    found = items(answer.data)
    accepts = call.accepts()
    if not paging or found is None:
        # A bare list doesn't say whether it is the last page, so nothing is claimed about it.
        said = isinstance(answer.data, dict)
        return AnswerView(answer, more=said and bool(_next(call, answer.data)))
    asked: list[dict[str, Any]] = []
    page, more = found, _next(call, answer.data)
    found = list(found)
    while more and more not in asked and not _enough(found, request.limit):
        asked.append(more)
        call = call.page(more)
        data = api.send(call).data
        before, page = page, items(data) or []
        if page and page == before:  # an API that doesn't turn the page would never end
            more = None
            break
        found += page
        more = _next(call, data)
    if request.all_pages and not more and not turns_pages(accepts):
        more = _full(call, found)
    if request.limit is not None:
        more = more or found[request.limit :]
        found = found[: request.limit]
    return AnswerView(Answer(found), more=bool(more))


def _next(call: Call, data: Any) -> dict[str, Any] | None:
    return next_page(data, call.asked(), call.accepts(), call.first_page())


def _full(call: Call, found: list[Any]) -> bool:
    """Return whether an answer that can't be continued is as long as it may be: it may be cut."""
    if not (name := page_size_param(call.accepts())):
        return False
    default = next((p.default for p in call.operation.params if p.name == name), "")
    size = call.asked().get(name) or default
    return str(size).isdigit() and len(found) >= int(size)


def _enough(found: list[Any], limit: int | None) -> bool:
    return limit is not None and len(found) >= limit


def _sized(request: ReadOperation) -> Call:
    """Ask for no more than needed when the limit is small, unless the user gave a page size.

    A bigger limit is left to turning pages, as each API has its own biggest page; one that has
    no pages to turn is asked for it all.
    """
    accepts = request.call.accepts()
    name = page_size_param(accepts)
    if not name or request.limit is None or name in request.call.asked():
        return request.call
    if request.limit >= BIGGEST_PAGE and turns_pages(accepts):
        return request.call
    return request.call.page({name: request.limit})
