from __future__ import annotations

from dataclasses import dataclass, field

from mediary.cqrs import Command, command

from acli_py.application.changes import Change
from acli_py.domain.rest.answers import Answer
from acli_py.domain.rest.call import Call


@command
@dataclass(frozen=True)
class RunOperation(Command[Answer]):
    """Send a call that changes something, and return its answer.

    `call` is complete (see `CompleteCall`), so the question names exactly what is changed.
    """

    call: Call = field(hash=False)

    @property
    def key(self) -> str:
        """Return what the audit log keeps the call under: 'trello DELETE /cards/5f…'."""
        return f"{self.call.operation.product} {self.call.operation.method} {self.call.shown_url()}"

    def change(self) -> Change:
        """Return what this command changes; creating one thing goes ahead without asking."""
        operation = self.call.operation
        return Change(
            "",
            (self.key,),
            f"({operation.method} {self.call.shown_url()}{self.call.shown_query()})",
            subject=operation.summary or operation.name,
            adds=operation.adds,
            destructive=operation.destructive,
        )
