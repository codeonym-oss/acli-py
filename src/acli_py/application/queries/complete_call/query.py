from __future__ import annotations

from dataclasses import dataclass, field

from mediary.cqrs import Query, query

from acli_py.domain.rest.call import Call


@query
@dataclass(frozen=True)
class CompleteCall(Query[Call]):
    """Return `call` ready to send; raises `CallError` naming what is still missing."""

    call: Call = field(hash=False)

    cacheable = False
