from __future__ import annotations

from mediary.cqrs import query_handler

from acli_py.application.ports import RestApi
from acli_py.application.queries.complete_call.query import CompleteCall
from acli_py.domain.rest.call import Call


@query_handler
def complete_call(request: CompleteCall, api: RestApi) -> Call:
    """Fill the call's path."""
    return api.complete(request.call)
