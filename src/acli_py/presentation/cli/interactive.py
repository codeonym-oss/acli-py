"""The TUIs and the shells: `tui`, `shell`, and each product's own."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import typer

from acli_py.bootstrap import (
    Config,
    Site,
    build_api_bus,
    build_bus,
    build_catalog,
    operations,
    saved_views,
    shell_history_path,
)
from acli_py.domain.jql import StaticCatalog
from acli_py.domain.jql.catalog import Catalog
from acli_py.domain.rest.products import product as find_product
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    DryRunOpt,
    Session,
    connect,
    env_account,
    fail,
    guarded,
)
from acli_py.presentation.cli.products.session import connect_api


def open_site(session: Session) -> Site:
    """Return the session's site for the interactive layer, with the client made quiet.

    Plans and --debug lines would print over a full-screen UI, so the UI shows them instead.
    """
    session.site.quiet()
    return session.site


@guarded
def tui(
    query: Annotated[
        str | None,
        typer.Argument(help="A smart query or JQL to start with (default: your open work)."),
    ] = None,
    view: Annotated[
        str | None, typer.Option("--view", "-v", help="Start with a saved view, by name.")
    ] = None,
    dry_run: DryRunOpt = False,
) -> None:
    """Browse, search and change issues in a full-screen terminal UI.

    Type a query with completion as you go ([bold]Tab[/]), read issues beside the list, and
    move, assign, comment, relabel or create without leaving it. [bold]?[/] shows every key.

    [dim]acli-py jira tui
    acli-py jira tui '@me is:open sort:-priority'
    acli-py jira tui --view "Current sprint"
    acli-py -n jira tui                       # try it all; nothing is sent[/]
    """
    from acli_py.presentation.tui.app import IssueBrowser  # Textual loads only for the TUI

    session = connect(dry_run)
    views = saved_views()
    if view:
        found = views.find(view)
        if found is None:
            names = ", ".join(v.name for v in views.all())
            raise fail(f"No view called {view!r}. Views: {names}.")
        query = found.query
    site = open_site(session)
    app = IssueBrowser(
        build_bus(site),
        build_catalog(site),
        query=query or "",
        default_project=session.config.defaults.get("project"),
        views=views,
    )
    app.run()


def run_console(product: str | None, dry_run: bool) -> None:
    """Open the console on one product, or on all of them."""
    from acli_py.presentation.tui.console import Console  # Textual loads only for the TUI

    session = connect_api(dry_run)
    session.atlassian.quiet()
    bus = build_api_bus(session.atlassian)
    Console(bus, operations(), product=product).run()


@guarded
def console(
    product: Annotated[
        str | None, typer.Argument(help="Start with this product open, e.g. confluence.")
    ] = None,
    dry_run: DryRunOpt = False,
) -> None:
    """Browse and run every product's operations in a full-screen console.

    Pick an operation in the tree or search for one, fill its form, run it, and read the answer
    as a table or JSON. Changes ask first. Jira's own issue browser is `acli-py jira tui`.

    [dim]acli-py tui
    acli-py tui bitbucket
    acli-py -n tui                       # try it all; nothing is sent[/]
    """
    run_console(find_product(product).key if product else None, dry_run)


def console_of(product: str) -> Callable[..., None]:
    """Return `acli-py PRODUCT tui`."""

    @guarded
    def tui_command(dry_run: DryRunOpt = False) -> None:
        run_console(product, dry_run)

    title = find_product(product).title
    tui_command.__doc__ = f"Browse and run {title} operations in a full-screen console."
    return tui_command


def shell(
    dry_run: DryRunOpt = False,
) -> None:
    """Run acli-py commands at a prompt, with completion that knows your site.

    Tab completes commands, options and values: issue keys, projects, statuses, people,
    labels, and JQL or smart queries as you type them. Commands run instantly, history is
    kept (without tokens), and [bold]dry-run on[/] makes every change a preview.
    `acli-py PRODUCT shell` starts inside one product, so its name can be left out; typing
    `PRODUCT shell` moves there, and `shell` moves back out.

    [dim]acli-py shell
    acli-py -n shell                     # start in dry-run mode[/]
    """
    run_shell(None, dry_run)


def shell_of(product: str) -> Callable[..., None]:
    """Return `acli-py PRODUCT shell`."""

    def shell_command(dry_run: DryRunOpt = False) -> None:
        run_shell(product, dry_run)

    title = find_product(product).title
    shell_command.__doc__ = f"""Run {title} commands at a prompt, without typing `{product}`.

    The other products are there too, by their full names.
    """
    return shell_command


def run_shell(product: str | None, dry_run: bool) -> None:
    """Read and run commands; inside `product`, its commands need no prefix."""
    import typer.main

    from acli_py.presentation.cli import app
    from acli_py.presentation.cli.common import state
    from acli_py.presentation.shell import Shell

    catalog: Catalog = StaticCatalog()
    config = Config.load()
    if config.account or env_account():
        session = connect()
        catalog, account = build_catalog(session.site), session.account.name
    else:
        account = "not logged in (run: auth login)"

    def open_tui(of: str | None, query: str) -> None:
        if of == "jira":
            tui(query or None, view=None, dry_run=repl.dry_run)
        else:
            console(of, dry_run=repl.dry_run)

    repl = Shell(
        typer.main.get_command(app),
        catalog,
        history=shell_history_path(),
        account=account,
        dry_run=dry_run or state.dry_run,
        open_tui=open_tui,
        output=output.errors.print,
        product=product,
    )
    repl.run()
