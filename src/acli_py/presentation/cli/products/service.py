"""Everyday commands for the service products: JSM's desks and requests, Operations, Assets."""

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
from acli_py.presentation.cli.products.session import connect_api, show

desk_app = typer.Typer(help="Service desks.", no_args_is_help=True)
request_app = typer.Typer(help="Customer requests.", no_args_is_help=True)
queue_app = typer.Typer(help="Queues, and the requests in them.", no_args_is_help=True)
alert_app = typer.Typer(help="Alerts.", no_args_is_help=True)
schedule_app = typer.Typer(help="On-call schedules.", no_args_is_help=True)
object_app = typer.Typer(help="Assets objects.", no_args_is_help=True)
schema_app = typer.Typer(help="Object schemas and their types.", no_args_is_help=True)

DeskOpt = Annotated[
    str | None,
    typer.Option("--desk", help="Service desk id or project key (default: `config set`)."),
]
RequestArg = Annotated[str, typer.Argument(help="Request key, e.g. HELP-12.")]
AlertArg = Annotated[str, typer.Argument(help="Alert id.")]
DESK = ("service-desk", "--desk ID")


# ── service desks and requests ───────────────────────────────────────────────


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
    values = {"serviceDeskId": session.setting(DESK[0], desk, DESK[1])}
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
    values = {
        "serviceDeskId": desk or session.config.defaults.get("service-desk"),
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
    values: dict[str, Any] = {"summary": summary, "description": read_text(description, None)}
    values.update(assignments(fields or []))
    body = {
        "serviceDeskId": session.setting(DESK[0], desk, DESK[1]),
        "requestTypeId": kind,
        "requestFieldValues": {k: v for k, v in values.items() if v is not None},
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
    if not view.answer.planned:
        output.success(f"Commented on {escape(key)}{' (internal)' if internal else ''}")


@queue_app.command("list")
@guarded
def queue_list(desk: DeskOpt = None, as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List a desk's queues and how many requests wait in each."""
    session = connect_api()
    values = {"serviceDeskId": session.setting(DESK[0], desk, DESK[1]), "includeCount": True}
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
    values = {"serviceDeskId": session.setting(DESK[0], desk, DESK[1]), "queueId": queue}
    view = session.read("jsm/servicedesk/get-issues-in-queue", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    columns = ("key", "Summary=fields.summary", "Status=fields.status.name",
               "Reporter=fields.reporter.displayName", "Created=fields.created")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns, empty="The queue is empty.")


# ── operations ───────────────────────────────────────────────────────────────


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


# ── assets ───────────────────────────────────────────────────────────────────


@object_app.command("search")
@guarded
def object_search(
    aql: Annotated[str, typer.Argument(help="AQL, e.g. 'objectType = Laptop'.")],
    limit: LimitOpt = 25,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Find objects with AQL.

    [dim]acli-py assets object search 'objectType = Laptop AND Owner = "Bob"' --json[/]
    """
    view = connect_api().read(
        "assets/object/objects-by-aql", fields={"qlQuery": aql}, limit=limit, all_pages=all_pages
    )
    columns = ("Key=objectKey", "Name=label", "Type=objectType.name", "id", "Updated=updated")
    show(view, fmt(as_json, chosen=out), columns, empty="No objects.")


@object_app.command("view")
@guarded
def object_view(
    number: Annotated[str, typer.Argument(help="Object id.")], as_json: JsonOpt = False
) -> None:
    """Show an object and its attributes."""
    data = connect_api().read("assets/object/object-find", {"id": number}).to_json()
    if as_json:
        output.print_json(data)
        return
    rows = [("Type", escape(str(dig(data, "objectType.name") or "")))]
    for attribute in data.get("attributes") or []:
        name = dig(attribute, "objectTypeAttribute.name") or attribute.get("objectTypeAttributeId")
        values = [str(v.get("displayValue") or v.get("value") or "")
                  for v in attribute.get("objectAttributeValues") or []]  # fmt: skip
        rows.append((escape(str(name)), escape(", ".join(filter(None, values)))))
    title = f"{data.get('objectKey')} {data.get('label')}"
    output.console.print(output.details(escape(title), rows))


@schema_app.command("list")
@guarded
def schema_list(as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List object schemas."""
    view = connect_api().read("assets/objectschema/schema-list", all_pages=True)
    columns = ("id", "Key=objectSchemaKey", "Name=name", "Objects=objectCount",
               "Types=objectTypeCount")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns)


@schema_app.command("types")
@guarded
def schema_types(
    schema: Annotated[str, typer.Argument(help="Schema id.")],
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List a schema's object types."""
    name = "assets/objectschema/schema-find-all-object-types-flat"
    view = connect_api().read(name, {"id": schema})
    show(view, fmt(as_json, chosen=out), ("id", "Name=name", "Objects=objectCount"))
