from __future__ import annotations

from mediary.cqrs import command_handler

from acli_py.application.commands.run_operation.command import RunOperation
from acli_py.application.ports import RestApi
from acli_py.domain.rest.answers import Answer


@command_handler
def run_operation(request: RunOperation, api: RestApi) -> Answer:
    """Send the call."""
    return api.send(request.call)
