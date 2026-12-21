from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from mediary.cqrs import Query, query

from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.domain.rest.call import Call


@query
@dataclass(frozen=True)
class ReadOperation(Query[AnswerView]):
    """Send a call that only reads.

    One page as the API answers it, unless `limit` asks for that many items or `all_pages` for
    every one. `save_to` streams the answer to a file.
    """

    call: Call = field(hash=False)
    limit: int | None = None
    all_pages: bool = False
    save_to: Path | None = None

    # A raw read is asked again to see what is there now.
    cacheable = False
