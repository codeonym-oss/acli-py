"""The `acli-py` command line."""

from typing import Annotated

import typer

from acli_py import __version__
from acli_py.presentation import output
from acli_py.presentation.cli import (
    agile,
    auth,
    config_cmd,
    filters,
    guide,
    helpers,
    history,
    interactive,
    issue,
    issue_parts,
    misc,
    project,
)
from acli_py.presentation.cli.common import close_clients, state
from acli_py.presentation.cli.products import raw
from acli_py.presentation.cli.products.group import Everyday, guide_option, product_apps

app = typer.Typer(
    name="acli-py",
    help="One command line for every Atlassian product: `acli-py PRODUCT COMMAND`. Every change "
    "can be previewed with [bold]--dry-run[/].",
    no_args_is_help=True,
    rich_markup_mode="rich",
    cls=helpers.AliasGroup,
    context_settings={"help_option_names": ["-h", "--help"]},
)

issue.app.add_typer(issue_parts.comment_app, name="comment")
issue.app.add_typer(issue_parts.link_app, name="link")
issue.app.add_typer(issue_parts.attachment_app, name="attachment")
issue.app.add_typer(issue_parts.watcher_app, name="watcher")
issue.app.add_typer(issue_parts.worklog_app, name="worklog")

JIRA = Everyday(
    {
        "issue": issue.app,
        "project": project.app,
        "board": agile.board_app,
        "sprint": agile.sprint_app,
        "filter": filters.filter_app,
        "dashboard": misc.dashboard_app,
        "field": filters.field_app,
        "user": misc.user_app,
        "meta": misc.meta_app,
        "git": helpers.git_app,
    },
    {"standup": helpers.standup},
)

app.add_typer(auth.app, name="auth", rich_help_panel="Setup")
app.add_typer(config_cmd.app, name="config", rich_help_panel="Setup")
app.add_typer(helpers.alias_app, name="alias", rich_help_panel="Setup")
for name, group in product_apps(JIRA).items():
    if name == "jira":
        # acli's name for issues, for muscle memory.
        group.add_typer(issue.app, name="workitem", hidden=True)
    group.command("tui", rich_help_panel="Interactive")(
        interactive.tui if name == "jira" else interactive.console_of(name)
    )
    group.command("shell", rich_help_panel="Interactive")(interactive.shell_of(name))
    app.add_typer(group, name=name, rich_help_panel="Products")
app.command("find", rich_help_panel="Any product")(raw.find)
app.command("api", rich_help_panel="Any product")(raw.api)
app.command("graphql", rich_help_panel="Any product")(raw.graphql)
app.command("log", rich_help_panel="Any product")(history.log)
app.command("undo", rich_help_panel="Any product")(history.undo)
app.command("tui", rich_help_panel="Interactive")(interactive.console)
app.command("shell", rich_help_panel="Interactive")(interactive.shell)
app.command("guide", rich_help_panel="Help")(guide.guide)


def version_callback(value: bool) -> None:
    """Print the version and exit."""
    if value:
        output.console.print(f"acli-py {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            "-n",
            help="Preview every change instead of making it (also ACLI_PY_DRY_RUN=1).",
        ),
    ] = False,
    account: Annotated[
        str | None,
        typer.Option("--account", help="Use this saved account (email@site) for one command."),
    ] = None,
    debug: Annotated[
        bool, typer.Option("--debug", help="Print every HTTP request and its answer.")
    ] = False,
    guide: Annotated[bool, guide_option("start")] = False,
    version: Annotated[
        bool | None,
        typer.Option(
            "--version", "-V", callback=version_callback, is_eager=True, help="Show the version."
        ),
    ] = None,
) -> None:
    """Start with [bold]acli-py auth login[/] and [bold]acli-py guide[/]."""
    state.dry_run, state.debug, state.account = dry_run, debug, account
    state.sites.clear()
    ctx.call_on_close(close_clients)
