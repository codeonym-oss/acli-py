"""Statuspage's everyday commands: incidents and components."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.markup import escape

from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    YesOpt,
    fail,
    fmt,
    guarded,
)
from acli_py.presentation.cli.products.session import connect_api, show

page_app = typer.Typer(help="Status pages.", no_args_is_help=True)
incident_app = typer.Typer(help="Incidents.", no_args_is_help=True)
component_app = typer.Typer(help="Components, and how they are doing.", no_args_is_help=True)

PageOpt = Annotated[
    str | None, typer.Option("--page-id", help="Page id (default: `config set statuspage-id`).")
]
StatusOpt = Annotated[
    str | None,
    typer.Option("--status", "-s", help="investigating, identified, monitoring, resolved…"),
]
AffectsOpt = Annotated[
    list[str] | None,
    typer.Option("--component", "-c", help="A component it affects: ID=major_outage."),
]


def _incident(name: str | None, status: str | None, body: str | None, impact: str | None,
              affects: list[str] | None) -> dict[str, object]:  # fmt: skip
    fields: dict[str, object] = {
        "name": name, "status": status, "body": body, "impact_override": impact
    }  # fmt: skip
    components = {}
    for item in affects or []:
        number, equals, state = item.partition("=")
        if not equals:
            raise fail(f"--component takes ID=STATUS, got {escape(item)!r}.")
        components[number] = state
    if components:
        fields["components"] = components
        fields["component_ids"] = list(components)
    return {k: v for k, v in fields.items() if v is not None}


@page_app.command("list")
@guarded
def pages(as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List your status pages."""
    view = connect_api().read("statuspage/pages/get-list-of-pages")
    show(view, fmt(as_json, chosen=out), ("id", "name", "Domain=subdomain", "url"))


@incident_app.command("list")
@guarded
def incident_list(
    unresolved: Annotated[
        bool, typer.Option("--unresolved", help="Only what is still going on.")
    ] = False,
    page: PageOpt = None,
    limit: LimitOpt = 25,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List incidents, newest first."""
    name = "get-list-of-unresolved-incidents" if unresolved else "get-list-of-incidents"
    view = connect_api().read(f"statuspage/incidents/{name}", {"page_id": page}, limit=limit)
    columns = ("id", "name", "status", "Impact=impact", "Created=created_at", "Link=shortlink")
    show(view, fmt(as_json, chosen=out), columns, empty="No incidents.")


@incident_app.command("create")
@guarded
def incident_create(
    name: Annotated[str, typer.Argument(help="Its title.")],
    body: Annotated[str, typer.Option("--body", "-b", help="What people are told.")],
    status: StatusOpt = "investigating",
    impact: Annotated[
        str | None, typer.Option("--impact", help="none, minor, major or critical.")
    ] = None,
    affects: AffectsOpt = None,
    page: PageOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Open an incident: it is public, and subscribers are told.

    [dim]acli-py statuspage incident create "API errors" -b "On it" -c abc123=major_outage[/]
    """
    incident = _incident(name, status, body, impact, affects)
    session = connect_api(dry_run, yes=yes)
    view = session.run(
        "statuspage/incidents/create-incident", {"page_id": page}, body={"incident": incident}
    )
    if not view.answer.planned:
        output.success(f"Opened {escape(name)} ({view.to_json().get('id')})")


@incident_app.command("update")
@guarded
def incident_update(
    incident: Annotated[str, typer.Argument(help="Incident id.")],
    status: StatusOpt = None,
    body: Annotated[
        str | None, typer.Option("--body", "-b", help="What people are told now.")
    ] = None,
    affects: AffectsOpt = None,
    page: PageOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Post an update on an incident, or resolve it with --status resolved."""
    fields = _incident(None, status, body, None, affects)
    if not fields:
        raise fail("Nothing to say: pass --status, --body or --component.")
    values = {"page_id": page, "incident_id": incident}
    session = connect_api(dry_run, yes=yes)
    view = session.run(
        "statuspage/incidents/update-incident-patch", values, body={"incident": fields}
    )
    if not view.answer.planned:
        output.success(f"Updated {escape(incident)}")


@component_app.command("list")
@guarded
def component_list(page: PageOpt = None, as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List components and their status."""
    name = "statuspage/components/get-list-of-components"
    view = connect_api().read(name, {"page_id": page, "per_page": 100}, all_pages=True)
    show(view, fmt(as_json, chosen=out), ("id", "name", "status", "description"))


@component_app.command("set")
@guarded
def component_set(
    component: Annotated[str, typer.Argument(help="Component id.")],
    status: Annotated[
        str,
        typer.Argument(
            help="operational, degraded_performance, partial_outage, major_outage, "
            "under_maintenance."
        ),
    ],
    page: PageOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Set a component's status."""
    values = {"page_id": page, "component_id": component}
    session = connect_api(dry_run, yes=yes)
    view = session.run(
        "statuspage/components/update-component-patch", values,
        body={"component": {"status": status}},
    )  # fmt: skip
    if not view.answer.planned:
        output.success(f"{escape(component)} is {escape(status)}")
