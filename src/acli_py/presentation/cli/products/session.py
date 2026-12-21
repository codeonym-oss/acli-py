"""A session for any product, and showing what its API answers."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.markup import escape

from acli_py.application.bus import Bus
from acli_py.application.commands.run_operation.command import RunOperation
from acli_py.application.queries.complete_call.query import CompleteCall
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView, cell
from acli_py.bootstrap import (
    Account,
    Atlassian,
    Config,
    Credential,
    build_api_bus,
    open_atlassian,
    operations,
)
from acli_py.domain.rest.answers import Answer
from acli_py.domain.rest.call import Call, build_call
from acli_py.domain.rest.operation import Operation
from acli_py.domain.rest.products import product
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    TerminalConfirmer,
    account_token,
    env_flag,
    fail,
    pick_account,
    state,
    trace_response,
)
from acli_py.presentation.output import Column, Format


@dataclass
class ApiSession:
    """Every product's API, with the user's settings, asking and auditing like Jira's commands."""

    atlassian: Atlassian
    config: Config
    bus: Bus = field(repr=False)

    @property
    def dry_run(self) -> bool:
        """Return whether writes are only shown."""
        return self.atlassian.dry_run

    def send(self, message: Any) -> Any:
        """Send a query or command on the bus, and wait for its answer."""
        return asyncio.run(self.bus.send(message))

    def call(
        self,
        operation: str | Operation,
        values: Mapping[str, Any] | None = None,
        *,
        fields: Mapping[str, Any] | None = None,
        body: Any = None,
        files: Sequence[tuple[str, str]] = (),
    ) -> Call:
        """Return a call to an operation (or its id), complete and checked."""
        found = operations().find(operation) if isinstance(operation, str) else operation
        of = product(found.product)
        supplied = (*of.settings, *of.found)
        call = build_call(
            found, values or {}, fields=fields, body=body, files=files, supplied=supplied
        )
        return self.send(CompleteCall(call))

    def read(
        self,
        operation: str,
        values: Mapping[str, Any] | None = None,
        *,
        fields: Mapping[str, Any] | None = None,
        limit: int | None = None,
        all_pages: bool = False,
        save_to: Path | None = None,
    ) -> AnswerView:
        """Read through an operation, following its pages; fields that are None aren't sent."""
        call = self.call(operation, values, fields=_given(fields))
        return self.send(ReadOperation(call, limit, all_pages, save_to))

    def run(
        self,
        operation: str,
        values: Mapping[str, Any] | None = None,
        *,
        fields: Mapping[str, Any] | None = None,
        body: Any = None,
        files: Sequence[tuple[str, str]] = (),
    ) -> AnswerView:
        """Change something through an operation, asking first; None fields aren't sent."""
        call = self.call(operation, values, fields=_given(fields), body=body, files=files)
        return AnswerView(self.send(RunOperation(call)))

    def setting(self, name: str, given: str | None, option: str) -> str:
        """Return what was given, else the default saved for it, else fail saying how to give it."""
        value = given or self.config.defaults.get(name)
        if not value:
            raise fail(
                f"Pass [bold]{option}[/], or set a default with "
                f"[bold]acli-py config set {name} VALUE[/]."
            )
        return value


def _given(fields: Mapping[str, Any] | None) -> dict[str, Any]:
    return {name: value for name, value in (fields or {}).items() if value is not None}


def site_account(config: Config) -> tuple[Account, str]:
    """Return the site account to use and its token, or fail saying how to log in."""
    account = pick_account(config)
    return account, account_token(account)


def connect_api(
    dry_run: bool = False, *, yes: bool = False, offered: Credential | None = None
) -> ApiSession:
    """Open every product's API, closed when the command ends; nobody has to be logged in yet."""
    config = Config.load()
    atlassian = open_atlassian(
        config,
        lambda: site_account(config),
        offered=offered,
        dry_run=dry_run or state.dry_run or env_flag("ACLI_PY_DRY_RUN"),
        on_response=trace_response if state.debug else None,
        on_plan=output.show_plan,
    )
    state.sites.append(atlassian)
    bus = build_api_bus(atlassian, confirmer=TerminalConfirmer(), assume_yes=yes)
    return ApiSession(atlassian, config, bus)


# ── showing answers ──────────────────────────────────────────────────────────


def path_column(spec: str) -> Column:
    """Return a column for `fields.status.name`, or `Status=fields.status.name`."""
    header, equals, path = spec.partition("=")
    if not equals:
        path = spec
        header = spec.rpartition(".")[2] if not spec.endswith(".name") else spec.split(".")[-2]
        header = header[:1].upper() + header[1:]
    first = path in ("key", "id", "accountId", "uuid")
    return Column(header, lambda row: cell(row, path), style="cyan" if first else None)


def show(
    view: AnswerView,
    chosen: Format = Format.table,
    columns: Sequence[str] | None = None,
    *,
    empty: str = "Nothing found.",
    done: str = "Done.",
    save_to: Path | None = None,
) -> None:
    """Print an answer: a list as a table (or as `chosen`), one thing as its fields.

    `columns` are the fields to show (`status.name`, or `Header=path`); without them, the
    telling ones the items have. JSON is always the API's own, untouched.
    """
    answer = view.answer
    if answer.planned:
        return
    if answer.saved_to:
        output.success(f"Saved {escape(answer.saved_to)}")
        return
    if answer.content is not None:
        _show_bytes(answer.content, answer.type)
        return
    if save_to is None and isinstance(answer.data, str):
        output.lines([answer.data.rstrip("\n")])
        return
    if answer.data is None:
        output.success(done)
        return
    rows = view.rows
    if chosen is Format.json:
        output.print_json(view.to_json())
    elif rows is not None:
        made = [path_column(c) for c in columns or view.columns()] or [Column("Value", str)]
        output.emit(rows, made, chosen, empty=empty)
    elif chosen is not Format.table:
        made = [path_column(c) for c in columns or AnswerView(Answer([answer.data])).columns()]
        output.emit([answer.data], made, chosen)
    elif columns:
        output.lines(cell(answer.data, c.rpartition("=")[2]) for c in columns)
    else:
        fields = [(escape(k), escape(v)) for k, v in view.details()]
        output.console.print(output.details("Answer", fields))
    if view.more:
        output.info("There may be more: pass [bold]--all[/] or a bigger [bold]--limit[/].")


def show_done(view: AnswerView, done: str) -> None:
    """Say that a change is made, unless it was only planned."""
    if not view.answer.planned:
        output.success(done)


def _show_bytes(content: bytes, kind: str) -> None:
    if sys.stdout.isatty():
        raise fail(
            f"The answer is a file ({escape(kind or 'binary')}, {len(content)} bytes): "
            "save it with [bold]--out-file PATH[/], or pipe it on."
        )
    sys.stdout.buffer.write(content)
    sys.stdout.flush()
