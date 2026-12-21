"""A product's command group: its everyday commands, its whole API, and `--guide`.

No postponed annotations here: Typer reads `--guide` from one that is a local value.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

import typer

from acli_py.domain.rest.products import PRODUCTS, Product
from acli_py.presentation import guides, output
from acli_py.presentation.cli.products import (
    admin,
    bitbucket,
    confluence,
    service,
    statuspage,
    trello,
)
from acli_py.presentation.cli.products.operations import api_app


@dataclass(frozen=True)
class Everyday:
    """A product's hand-written commands: groups, and commands of their own."""

    groups: dict[str, typer.Typer] = field(default_factory=dict)
    commands: dict[str, Callable[..., Any]] = field(default_factory=dict)


EVERYDAY = {
    "confluence": Everyday(
        {
            "page": confluence.page_app,
            "blog": confluence.blog_app,
            "space": confluence.space_app,
            "comment": confluence.comment_app,
            "label": confluence.label_app,
            "attachment": confluence.attachment_app,
        },
        {"search": confluence.search},
    ),
    "jsm": Everyday(
        {"desk": service.desk_app, "request": service.request_app, "queue": service.queue_app}
    ),
    "ops": Everyday({"alert": service.alert_app, "schedule": service.schedule_app}),
    "assets": Everyday({"object": service.object_app, "schema": service.schema_app}),
    "bitbucket": Everyday(
        {
            "repo": bitbucket.repo_app,
            "pr": bitbucket.pr_app,
            "pipeline": bitbucket.pipeline_app,
            "branch": bitbucket.branch_app,
        }
    ),
    "trello": Everyday(
        {"board": trello.board_app, "list": trello.list_app, "card": trello.card_app},
        {"search": trello.search},
    ),
    "statuspage": Everyday(
        {
            "page": statuspage.page_app,
            "incident": statuspage.incident_app,
            "component": statuspage.component_app,
        }
    ),
    "admin": Everyday(
        {"org": admin.org_app, "user": admin.user_app, "group": admin.group_app},
        {"events": admin.events},
    ),
}


def guide_option(topic: str) -> Any:
    """Return the `--guide` option, printing one guide and leaving."""

    def print_guide(wanted: bool) -> None:
        if wanted:
            output.lines([guides.read(topic)])
            raise typer.Exit()

    return typer.Option(
        "--guide",
        is_eager=True,
        callback=print_guide,
        help="Print the guide: how to work with it, for people and AI agents.",
    )


def product_app(of: Product, everyday: Everyday | None = None) -> typer.Typer:
    """Return a product's command group."""
    everyday = everyday or EVERYDAY.get(of.key, Everyday())
    app = typer.Typer(
        no_args_is_help=True,
        rich_markup_mode="rich",
        help=f"{of.title}: {of.about}",
    )

    def group(guide: Annotated[bool, guide_option(of.key)] = False) -> None:
        pass

    app.callback()(group)
    for name, sub in everyday.groups.items():
        app.add_typer(sub, name=name, rich_help_panel="Everyday")
    for name, command in everyday.commands.items():
        app.command(name, rich_help_panel="Everyday")(command)
    app.add_typer(api_app(of), name="api", rich_help_panel="Everything else")
    return app


def product_apps(jira: Everyday) -> dict[str, typer.Typer]:
    """Return every product's group by name; Jira's everyday commands are its own modules'."""
    return {p.key: product_app(p, jira if p.key == "jira" else None) for p in PRODUCTS}
