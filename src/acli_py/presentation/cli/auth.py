"""`acli-py auth`: log in with API tokens, keep several accounts, switch between them."""

from __future__ import annotations

import sys
from typing import Annotated

import typer
from rich.markup import escape
from rich.prompt import IntPrompt, Prompt

from acli_py.application.queries.get_person.query import GetPerson
from acli_py.bootstrap import (
    Account,
    Config,
    Credential,
    forget_product,
    forget_token,
    product_credential,
    save_product,
    sign_in,
    token_store,
)
from acli_py.domain.rest.products import PRODUCTS, Product, SignIn
from acli_py.domain.rest.products import product as find_product
from acli_py.presentation import output
from acli_py.presentation.cli.common import JsonOpt, connect, env_account, fail, guarded
from acli_py.presentation.cli.products.session import ApiSession, connect_api
from acli_py.presentation.output import Column, Format

app = typer.Typer(help="Log in, log out, and switch between accounts.", no_args_is_help=True)

OWN_KEYS = tuple(p for p in PRODUCTS if p.own_key)
ProductOpt = Annotated[
    str | None,
    typer.Option(
        "--product",
        "-P",
        help=f"A product with a key of its own: {', '.join(p.key for p in OWN_KEYS)}.",
        autocompletion=lambda: [p.key for p in OWN_KEYS],
    ),
]


@app.command()
@guarded
def login(
    site: Annotated[
        str | None,
        typer.Option("--site", "-s", help="Your site, e.g. your-team.atlassian.net."),
    ] = None,
    email: Annotated[
        str | None, typer.Option("--email", "-e", help="Your Atlassian account email.")
    ] = None,
    of: ProductOpt = None,
    key: Annotated[
        str | None, typer.Option("--key", help="With --product trello: the API key.")
    ] = None,
    token: Annotated[
        str | None,
        typer.Option("--token", "-t", help="API token. Prefer --token-stdin or the prompt."),
    ] = None,
    token_stdin: Annotated[
        bool, typer.Option("--token-stdin", help="Read the API token from standard input.")
    ] = False,
) -> None:
    """Check an API token, store it securely, and use it from then on.

    One login covers every product on your site: Jira, Confluence, JSM, Operations, Assets,
    Forms, Automation, Compass, Focus and Teams. Bitbucket, Trello, Statuspage, Administration
    and SCIM have keys of their own: log in to each with --product.

    [dim]acli-py auth login --site your-team.atlassian.net --email you@example.com
    acli-py auth login --product bitbucket --email you@example.com
    acli-py auth login --product trello --key KEY --token-stdin < token.txt[/]
    """
    if of:
        if site:
            raise fail("--site goes with the site's own login, not with --product.")
        _login_product(find_product(of), key if key is not None else email, token, token_stdin)
        return
    if key:
        raise fail("--key goes with --product trello.")
    site = site or Prompt.ask("Site", console=output.errors)
    email = email or Prompt.ask("Account email", console=output.errors)
    if token_stdin:
        token = sys.stdin.read()
    if not token:
        output.info(f"Create a token at {find_product('jira').token_url}")
        token = Prompt.ask("API token", password=True, console=output.errors)
    token, email = token.strip(), email.strip()
    if not token:
        raise fail("The API token is empty.")
    with output.errors.status("Checking the token…"):
        account = sign_in(site, email, token)
    output.success(
        f"Logged in to [bold]{escape(account.host)}[/] as [bold]{escape(account.display_name)}[/]"
    )
    output.info(f"Token stored in {escape(token_store(account))}")


def _login_product(of: Product, user: str | None, token: str | None, from_stdin: bool) -> None:
    """Check and save the key of a product that has its own."""
    if not of.own_key:
        raise fail(f"{of.title} uses your site's login: run [bold]acli-py auth login[/].")
    names = {SignIn.basic: "Account email", SignIn.trello: "API key"}
    if of.sign_in in names:
        user = user or Prompt.ask(names[of.sign_in], console=output.errors)
    if from_stdin:
        token = sys.stdin.read()
    if not token:
        output.info(f"Create one at {of.token_url}")
        label = "Token" if of.sign_in in names else "API key"
        token = Prompt.ask(label, password=True, console=output.errors)
    who = Credential((user or "").strip(), token.strip())
    if not who.token:
        raise fail("The token is empty.")
    session = connect_api(offered=who)
    if of.check:
        with output.errors.status(f"Checking it with {of.title}…"):
            _check(session, of)
        output.success(f"Logged in to [bold]{of.title}[/]")
    else:
        output.info(f"{of.title} has nothing to check a key with: it is saved as given.")
    if of.key == "admin" and "org-id" not in session.config.defaults:
        orgs = session.read("admin/orgs/get-orgs").rows or []
        if len(orgs) == 1:
            session.config.defaults["org-id"] = str(orgs[0]["id"])
            output.info(f"Your organization is now the default: {escape(str(orgs[0]['id']))}")
    output.info(f"Token stored in {escape(save_product(session.config, of, who))}")


def _check(session: ApiSession, of: Product) -> None:
    values = {"id": "me"} if of.key == "trello" else {}
    session.read(f"{of.key}/{of.check}", values)


@app.command()
@guarded
def logout(
    account: Annotated[
        str | None,
        typer.Argument(help="Account to remove (email@site, email or site). Default: active."),
    ] = None,
    of: ProductOpt = None,
    everyone: Annotated[
        bool, typer.Option("--all", help="Log out of every account and product.")
    ] = False,
) -> None:
    """Forget an account, or a product's key, and delete its token."""
    config = Config.load()
    if of:
        chosen_product = find_product(of)
        if not forget_product(config, chosen_product):
            raise fail(f"Not logged in to {chosen_product.title}.")
        output.success(f"Logged out of {chosen_product.title}")
        return
    if everyone:
        forgotten = [each for each in OWN_KEYS if forget_product(config, each)]
        for each in forgotten:
            output.success(f"Logged out of {each.title}")
        if forgotten and not config.accounts:
            return
        chosen = list(config.accounts.values())
    elif account:
        chosen = _match(config, account)
    else:
        chosen = [config.account] if config.account else []
    if not chosen:
        raise fail("Not logged in.")
    for gone in chosen:
        forget_token(gone)
        del config.accounts[gone.name]
        output.success(f"Logged out of {escape(gone.name)}")
    if config.active not in config.accounts:
        config.active = next(iter(config.accounts), None)
        if config.active:
            output.info(f"Active account is now {escape(config.active)}")
    config.save()


@app.command()
@guarded
def status(
    check: Annotated[
        bool, typer.Option("--check", help="Also verify the active token and every product's key.")
    ] = False,
    as_json: JsonOpt = False,
) -> None:
    """List the accounts (the active one is marked ●) and the products with their own key.

    An account given by ACLI_PY_SITE, ACLI_PY_EMAIL and ACLI_PY_API_TOKEN is the active one.
    """
    config = Config.load()
    keys = {p: who for p in OWN_KEYS if (who := product_credential(config, p))}
    given = env_account()
    accounts = [*([given] if given else []), *config.accounts.values()]
    active = given or config.account
    if not accounts and not keys:
        raise fail("Not logged in. Run [bold]acli-py auth login[/].")
    if as_json:
        output.print_json(
            [
                {
                    "account": a.name,
                    "site": a.url,
                    "email": a.email,
                    "name": a.display_name,
                    "accountId": a.account_id,
                    "active": a is active,
                }
                for a in accounts
            ]
            + [{"product": p.key, "user": who.user, "active": True} for p, who in keys.items()]
        )
        return
    output.emit(
        accounts,
        [
            Column("", lambda a: "●" if a is active else "", style="green"),
            Column("Site", lambda a: a.host, style="bold"),
            Column("Email", lambda a: a.email),
            Column("Name", lambda a: a.display_name),
            Column("Token", lambda a: a.token_backend, style="dim"),
        ],
        Format.table,
        empty="No site account: run acli-py auth login.",
    )
    for of, who in keys.items():
        shown = f" ({escape(who.user)})" if of.sign_in is SignIn.basic and who.user else ""
        output.console.print(f"[green]●[/] [bold]{of.title}[/]{shown}")
    if check:
        for of in keys:
            if of.check:
                _check(connect_api(), of)
                output.success(f"The key for {of.title} is valid")
            else:
                output.info(f"{of.title} has nothing to check a key with")
        if not accounts:
            return
        session = connect()
        with output.errors.status("Checking the token…"):
            (me,) = session.send(GetPerson()).people
        output.success(
            f"Token for {escape(session.account.name)} is valid ({escape(me.user.name)})"
        )


@app.command()
@guarded
def switch(
    account: Annotated[
        str | None, typer.Argument(help="Account to activate (email@site, email or site).")
    ] = None,
    site: Annotated[str | None, typer.Option("--site", "-s", help="Pick by site.")] = None,
    email: Annotated[str | None, typer.Option("--email", "-e", help="Pick by email.")] = None,
) -> None:
    """Make another saved account the active one (asks which when there are several)."""
    config = Config.load()
    if not config.accounts:
        raise fail("Not logged in. Run [bold]acli-py auth login[/].")
    if account:
        matches = _match(config, account)
    elif site or email:
        matches = config.find(site, email)
    else:
        matches = list(config.accounts.values())
    if not matches:
        raise fail("No saved account matches. See [bold]acli-py auth status[/].")
    if len(matches) > 1:
        if not sys.stdin.isatty():
            raise fail(
                "Several accounts match; name one, e.g. [bold]acli-py auth switch EMAIL@SITE[/]."
            )
        for n, a in enumerate(matches, 1):
            mark = "●" if a.name == config.active else " "
            output.errors.print(f"  [cyan]{n}[/] {mark} {escape(a.name)}")
        pick = IntPrompt.ask(
            "Switch to",
            choices=[str(n) for n in range(1, len(matches) + 1)],
            console=output.errors,
        )
        matches = [matches[pick - 1]]
    config.active = matches[0].name
    config.save()
    output.success(f"Active account: [bold]{escape(config.active)}[/]")


def _match(config: Config, text: str) -> list[Account]:
    wanted = text.lower()
    exact = [a for a in config.accounts.values() if a.name.lower() == wanted]
    if exact:
        return exact
    return [a for a in config.accounts.values() if wanted in (a.email.lower(), a.host.lower())]
