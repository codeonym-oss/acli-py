from __future__ import annotations

from dataclasses import dataclass

from mediary.cqrs import Query, query

from acli_py.domain.rest.operation import Operation


@query
@dataclass(frozen=True)
class FindOperations(Query[tuple[Operation, ...]]):
    """Return up to `limit` operations matching every word of `words`, best first."""

    words: str
    product: str | None = None
    limit: int = 20
