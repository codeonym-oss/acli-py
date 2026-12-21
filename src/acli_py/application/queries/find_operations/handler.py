from __future__ import annotations

from mediary.cqrs import query_handler

from acli_py.application.ports import Operations
from acli_py.application.queries.find_operations.query import FindOperations
from acli_py.domain.rest.operation import Operation
from acli_py.domain.rest.search import search


@query_handler
def find_operations(request: FindOperations, catalog: Operations) -> tuple[Operation, ...]:
    """Rank the catalog's operations."""
    among = catalog.of(request.product) if request.product else catalog.everything()
    return tuple(search(among, request.words)[: request.limit])
