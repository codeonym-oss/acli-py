from __future__ import annotations

from typing import Any

from mediary.cqrs import query_handler

from acli_py.application.ports import RestApi
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.domain.rest.answers import Answer, items, next_page, page_size_param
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
        return AnswerView(answer, more=said and bool(next_page(answer.data, call.asked(), accepts)))
    asked: list[dict[str, Any]] = []
    more = next_page(answer.data, call.asked(), accepts)
    while more and more not in asked and not _enough(found, request.limit):
        asked.append(more)  # an API that keeps answering with the same page ends the loop
        call = call.page(more)
        data = api.send(call).data
        found += items(data) or []
        more = next_page(data, call.asked(), accepts)
    if request.limit is not None:
        more = more or found[request.limit :]
        found = found[: request.limit]
    return AnswerView(Answer(found), more=bool(more))


def _enough(found: list[Any], limit: int | None) -> bool:
    return limit is not None and len(found) >= limit


def _sized(request: ReadOperation) -> Call:
    """Ask for no more than needed when the limit is small, unless the user gave a page size."""
    name = page_size_param(request.call.accepts())
    if not name or request.limit is None or name in request.call.asked():
        return request.call
    if request.limit >= BIGGEST_PAGE:
        return request.call
    return request.call.page({name: request.limit})
