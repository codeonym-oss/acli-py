"""Jira Service Management's everyday commands: desks, customer requests, queues."""

from __future__ import annotations

from typing import Annotated, Any

import typer
from rich.markup import escape

from acli_py.application.queries.read_operation.view import dig
from acli_py.domain.rest.call import assignments
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    YesOpt,
    fail,
    fmt,
    guarded,
    read_text,
)
from acli_py.presentation.cli.products.session import ApiSession, connect_api, show, show_done

desk_app = typer.Typer(help="Service desks.", no_args_is_help=True)
request_app = typer.Typer(help="Customer requests.", no_args_is_help=True)
queue_app = typer.Typer(help="Queues, and the requests in them.", no_args_is_help=True)

DeskOpt = Annotated[
    str | None,
    typer.Option("--desk", help="Service desk id or project key (default: `config set`)."),
]
RequestArg = Annotated[str, typer.Argument(help="Request key, e.g. HELP-12.")]


def desk_id(session: ApiSession, desk: str | None) -> str:
    """Return the id of the desk given, or of the default one; its project's key will do."""
    given = session.setting("service-desk", desk, "--desk ID")
    if given.isdigit():
        return given
    desks = session.read("jsm/servicedesk/get-service-desks", all_pages=True).rows or []
    for each in desks:
        if str(each.get("projectKey")).lower() == given.lower():
            return str(each["id"])
    raise fail(f"No service desk for project {escape(given)}: see [bold]acli-py jsm desk list[/].")


@desk_app.command("list")
@guarded
def desk_list(all_pages: AllOpt = False, limit: LimitOpt = 50, as_json: JsonOpt = False,
              out: OutputOpt = None) -> None:  # fmt: skip
    """List the service desks you can see."""
    view = connect_api().read("jsm/servicedesk/get-service-desks", limit=limit, all_pages=all_pages)
    show(view, fmt(as_json, chosen=out), ("id", "Key=projectKey", "Name=projectName"))


@desk_app.command("types")
@guarded
def desk_types(desk: DeskOpt = None, as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List the kinds of request a desk takes, with the ids `request create` wants."""
    session = connect_api()
    values = {"serviceDeskId": desk_id(session, desk)}
    view = session.read("jsm/servicedesk/get-request-types", values, all_pages=True)
    show(view, fmt(as_json, chosen=out), ("id", "name", "description"))


@request_app.command("list")
@guarded
def request_list(
    desk: DeskOpt = None,
    status: Annotated[str | None, typer.Option("--status", help="open, closed or all.")] = "open",
    everyone: Annotated[
        bool, typer.Option("--everyone", help="Every request you can see, not only yours.")
    ] = False,
    text: Annotated[str | None, typer.Option("--text", help="Words in the summary.")] = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List customer requests, your open ones by default."""
    statuses = {"open": "OPEN_REQUESTS", "closed": "CLOSED_REQUESTS", "all": "ALL_REQUESTS"}
    chosen = statuses.get((status or "all").lower())
    if chosen is None:
        raise fail("--status takes open, closed or all.")
    session = connect_api()
    one_desk = desk or session.config.defaults.get("service-desk")
    values = {
        "serviceDeskId": desk_id(session, desk) if one_desk else None,
        "requestStatus": chosen,
        "requestOwnership": ["ALL_REQUESTS" if everyone else "OWNED_REQUESTS"],
        "searchTerm": text,
    }
    view = session.read("jsm/request/get-customer-requests", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    columns = ("Key=issueKey", "Summary=summary", "Status=currentStatus.status",
               "Reporter=reporter.displayName", "Created=createdDate.friendly")  # fmt: skip
    picked = fmt(as_json, chosen=out)
    if picked is output.Format.keys:
        output.lines(str(r["issueKey"]) for r in view.rows or [])
        return
    show(view, picked, columns, empty="No requests.")


@request_app.command("view")
@guarded
def request_view(key: RequestArg, as_json: JsonOpt = False) -> None:
    """Show a request: its fields as the customer sees them, and its SLAs."""
    session = connect_api()
    request = session.read(
        "jsm/request/get-customer-request-by-id-or-key", {"issueIdOrKey": key}
    ).to_json()
    slas = session.read("jsm/request/get-sla-information", {"issueIdOrKey": key}, limit=50).rows
    if as_json:
        output.print_json({**request, "slas": slas or []})
        return
    rows = [
        ("Status", dig(request, "currentStatus.status")),
        ("Reporter", escape(str(dig(request, "reporter.displayName") or ""))),
        ("Created", dig(request, "createdDate.friendly")),
        *((escape(f["label"]), escape(str(f.get("value") or "")))
          for f in request.get("requestFieldValues") or [] if isinstance(f.get("value"), str)),
        *((f"SLA {escape(s['name'])}",
           dig(s, "ongoingCycle.remainingTime.friendly") or "no cycle running")
          for s in slas or []),
        ("Link", dig(request, "_links.web")),
    ]  # fmt: skip
    output.console.print(output.details(escape(request.get("issueKey", key)), rows))


@request_app.command("create")
@guarded
def request_create(
    kind: Annotated[
        str, typer.Option("--type", "-t", help="Request type id (see `jsm desk types`).")
    ],
    summary: Annotated[str, typer.Option("--summary", "-s", help="What it is about.")],
    description: Annotated[
        str | None, typer.Option("--description", "-d", help="More about it ('-' for stdin).")
    ] = None,
    fields: Annotated[
        list[str] | None,
        typer.Option("--field", "-F", help="Another field: ID=TEXT, or ID:=JSON."),
    ] = None,
    on_behalf: Annotated[
        str | None, typer.Option("--for", help="Raise it for this account id.")
    ] = None,
    desk: DeskOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Raise a request.

    [dim]acli-py jsm request create --desk 1 -t 10 -s "New laptop" -d "Mine is broken"[/]
    """
    session = connect_api(dry_run, yes=yes)
    values: dict[str, Any] = {"summary": summary}
    if text := read_text(description, None):
        values["description"] = text
    values.update(assignments(fields or []))
    body = {
        "serviceDeskId": desk_id(session, desk),
        "requestTypeId": kind,
        "requestFieldValues": values,
        **({"raiseOnBehalfOf": on_behalf} if on_behalf else {}),
    }
    view = session.run("jsm/request/create-customer-request", body=body)
    if not view.answer.planned:
        output.success(f"Raised {escape(str(view.to_json().get('issueKey')))}")


@request_app.command("comment")
@guarded
def request_comment(
    key: RequestArg,
    body: Annotated[str, typer.Option("--body", "-b", help="The comment ('-' for stdin).")],
    internal: Annotated[
        bool, typer.Option("--internal", help="Only for agents: the customer won't see it.")
    ] = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Answer a request; the customer sees it unless --internal."""
    text = read_text(body, None)
    if not text or not text.strip():
        raise fail("The comment is empty.")
    session = connect_api(dry_run, yes=yes)
    view = session.run(
        "jsm/request/create-request-comment", {"issueIdOrKey": key},
        fields={"body": text, "public": not internal},
    )  # fmt: skip
    show_done(view, f"Commented on {escape(key)}{' (internal)' if internal else ''}")


@queue_app.command("list")
@guarded
def queue_list(desk: DeskOpt = None, as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List a desk's queues and how many requests wait in each."""
    session = connect_api()
    values = {"serviceDeskId": desk_id(session, desk), "includeCount": True}
    view = session.read("jsm/servicedesk/get-queues", values, all_pages=True)
    show(view, fmt(as_json, chosen=out), ("id", "name", "Requests=issueCount"))


@queue_app.command("issues")
@guarded
def queue_issues(
    queue: Annotated[str, typer.Argument(help="Queue id.")],
    desk: DeskOpt = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List the requests in a queue; `--output keys` pipes into `acli-py jira issue …`."""
    session = connect_api()
    values = {"serviceDeskId": desk_id(session, desk), "queueId": queue}
    view = session.read("jsm/servicedesk/get-issues-in-queue", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    columns = ("key", "Summary=fields.summary", "Status=fields.status.name",
               "Reporter=fields.reporter.displayName", "Created=fields.created")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns, empty="The queue is empty.")
