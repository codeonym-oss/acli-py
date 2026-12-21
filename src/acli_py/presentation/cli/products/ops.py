"""JSM Operations' everyday commands: alerts, and who is on call."""

from __future__ import annotations

from typing import Annotated

import typer

from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    YesOpt,
    fmt,
    guarded,
    read_text,
)
from acli_py.presentation.cli.products.session import connect_api, show

alert_app = typer.Typer(help="Alerts.", no_args_is_help=True)
schedule_app = typer.Typer(help="On-call schedules.", no_args_is_help=True)

AlertArg = Annotated[str, typer.Argument(help="Alert id.")]


@alert_app.command("list")
@guarded
def alert_list(
    query: Annotated[
        str | None, typer.Argument(help="Alert query, e.g. 'status: open AND priority: P1'.")
    ] = "status: open",
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List alerts, open ones by default, newest first."""
    values = {"query": query, "sort": "createdAt", "order": "desc"}
    view = connect_api().read("ops/alerts/list-alerts", values, limit=limit, all_pages=all_pages)
    columns = ("id", "Priority=priority", "Message=message", "Status=status",
               "Acknowledged=acknowledged", "Created=createdAt")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns, empty="No alerts.")


@alert_app.command("view")
@guarded
def alert_view(alert: AlertArg, as_json: JsonOpt = False) -> None:
    """Show an alert."""
    show(connect_api().read("ops/alerts/get-alert", {"id": alert}), fmt(as_json))


@alert_app.command("create")
@guarded
def alert_create(
    message: Annotated[str, typer.Argument(help="What is wrong.")],
    priority: Annotated[str | None, typer.Option("--priority", "-p", help="P1 to P5.")] = None,
    description: Annotated[str | None, typer.Option("--description", "-d")] = None,
    alias: Annotated[
        str | None, typer.Option("--alias", help="A name that groups repeats of the same alert.")
    ] = None,
    tags: Annotated[list[str] | None, typer.Option("--tag", help="A tag.")] = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Raise an alert."""
    fields = {"message": message, "priority": priority, "description": description,
              "alias": alias, "tags": tags}  # fmt: skip
    show(connect_api(dry_run, yes=yes).run("ops/alerts/create-alert", fields=fields),
         done="Raised the alert")  # fmt: skip


@alert_app.command("ack")
@guarded
def alert_ack(alert: AlertArg, dry_run: DryRunOpt = False, yes: YesOpt = False) -> None:
    """Acknowledge an alert."""
    session = connect_api(dry_run, yes=yes)
    show(session.run("ops/alerts/acknowledge-alert", {"id": alert}), done="Acknowledged")


@alert_app.command("close")
@guarded
def alert_close(alert: AlertArg, dry_run: DryRunOpt = False, yes: YesOpt = False) -> None:
    """Close an alert."""
    session = connect_api(dry_run, yes=yes)
    show(session.run("ops/alerts/close-alert", {"id": alert}), done="Closed")


@alert_app.command("note")
@guarded
def alert_note(
    alert: AlertArg,
    note: Annotated[str, typer.Argument(help="The note ('-' for stdin).")],
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Add a note to an alert."""
    session = connect_api(dry_run, yes=yes)
    fields = {"note": read_text(note, None)}
    show(session.run("ops/alerts/add-alert-note", {"id": alert}, fields=fields), done="Noted")


@schedule_app.command("list")
@guarded
def schedule_list(as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List on-call schedules."""
    view = connect_api().read("ops/schedules/list-schedules", all_pages=True)
    columns = ("id", "Name=name", "Timezone=timezone", "Enabled=enabled")
    show(view, fmt(as_json, chosen=out), columns)


@schedule_app.command("on-call")
@guarded
def schedule_on_call(
    schedule: Annotated[str, typer.Argument(help="Schedule id.")],
    after: Annotated[bool, typer.Option("--next", help="Who comes after them instead.")] = False,
    as_json: JsonOpt = False,
) -> None:
    """Show who is on call."""
    name = "list-next-on-call-responders" if after else "list-on-call-responders"
    show(connect_api().read(f"ops/schedule-on-calls/{name}", {"scheduleId": schedule}),
         fmt(as_json))  # fmt: skip
