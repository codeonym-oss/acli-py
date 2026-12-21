"""Accounts, settings and connections: how front ends sign in and open a site.

The settings file, the token store and the HTTP client are infrastructure; front ends reach
them only through these functions, and get back a `Site` to build a bus on.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from acli_py.application.errors import SignInError
from acli_py.infrastructure import credentials
from acli_py.infrastructure.atlassian.client import Atlassian, Credential
from acli_py.infrastructure.config import SETTINGS, Account, Config, ProductKey, config_dir
from acli_py.infrastructure.jira.client import JiraClient, normalize_url, site_host
from acli_py.infrastructure.jira.site import Site

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from acli_py.application.dry_run import PlannedRequest
    from acli_py.domain.rest.products import Product

__all__ = [
    "SETTINGS",
    "Account",
    "Atlassian",
    "Config",
    "Credential",
    "ProductKey",
    "Site",
    "forget_product",
    "forget_token",
    "normalize_url",
    "open_atlassian",
    "open_site",
    "product_credential",
    "save_product",
    "shell_history_path",
    "sign_in",
    "site_host",
    "token_of",
    "token_store",
]


def token_of(account: Account) -> str | None:
    """Return the API token saved for `account`, if any."""
    return credentials.load_token(account.name, account.token_backend)


def open_site(
    account: Account,
    token: str,
    *,
    dry_run: bool = False,
    on_response: Callable[[Any], Any] | None = None,
    on_plan: Callable[[PlannedRequest], Any] | None = None,
) -> Site:
    """Open a connection to `account`'s site; close it with `Site.close`.

    `on_response` hears of every HTTP response (for --debug), `on_plan` of every write a dry
    run plans instead of sending.
    """
    client = JiraClient(account.url, account.email, token, dry_run=dry_run,
                        on_response=on_response, on_plan=on_plan)  # fmt: skip
    return Site(client, account.url, account.account_id, account.display_name)


def product_credential(config: Config, product: Product) -> Credential | None:
    """Return a product's own key: from ACLI_PY_<PRODUCT>_TOKEN (and _USER), else as saved."""
    prefix = f"ACLI_PY_{product.key.upper()}"
    if token := os.environ.get(f"{prefix}_TOKEN"):
        return Credential(os.environ.get(f"{prefix}_USER", ""), token)
    saved = config.keys.get(product.key)
    if saved is None:
        return None
    name = credentials.product_token_name(product.key)
    token = credentials.stored_token(name, saved.token_backend)
    return Credential(saved.user, token) if token else None


def save_product(config: Config, product: Product, who: Credential) -> str:
    """Keep a product's key, and return where its token is, in words."""
    name = credentials.product_token_name(product.key)
    backend = credentials.save_token(name, who.token)
    config.keys[product.key] = ProductKey(who.user, backend)
    config.save()
    return credentials.describe(backend)


def forget_product(config: Config, product: Product) -> bool:
    """Forget a product's key; return whether there was one."""
    if config.keys.pop(product.key, None) is None:
        return False
    credentials.delete_token(credentials.product_token_name(product.key))
    config.save()
    return True


def open_atlassian(
    config: Config,
    account: Callable[[], tuple[Account, str]],
    *,
    offered: Credential | None = None,
    dry_run: bool = False,
    on_response: Callable[[Any], Any] | None = None,
    on_plan: Callable[[PlannedRequest], Any] | None = None,
) -> Atlassian:
    """Open every product's API; each server is only connected to when a call needs it.

    `account` returns the site account and its token when a product signed in with it is used.
    `offered` is a key being tried out at login, instead of the saved one.
    """

    def credential(product: Product) -> Credential:
        if not product.own_key:
            who, token = account()
            return Credential(who.email, token, normalize_url(who.url))
        found = offered or product_credential(config, product)
        if found is None:
            raise SignInError(
                f"{product.title} has a key of its own, and none is saved. "
                f"Run `acli-py auth login --product {product.key}`, or set "
                f"ACLI_PY_{product.key.upper()}_TOKEN."
            )
        return found

    return Atlassian(
        credential,
        config.defaults,
        url=config.account.url if config.account else "",
        dry_run=dry_run,
        on_response=on_response,
        on_plan=on_plan,
    )


def sign_in(site: str, email: str, token: str) -> Account:
    """Check the token with the site, store it, and make the account the active one.

    Raises `SignInError` when the site rejects it.
    """
    url = normalize_url(site)
    client = JiraClient(url, email, token, retries=2)
    try:
        me = client.myself()
    finally:
        client.close()
    account = Account(
        url=url,
        email=email,
        account_id=me.get("accountId", ""),
        display_name=me.get("displayName", ""),
        time_zone=me.get("timeZone", ""),
    )
    account.token_backend = credentials.save_token(account.name, token)
    config = Config.load()
    config.accounts[account.name] = account
    config.active = account.name
    config.save()
    return account


def forget_token(account: Account) -> None:
    """Delete the account's API token from wherever it is stored."""
    credentials.delete_token(account.name)


def token_store(account: Account) -> str:
    """Return where the account's token is kept, in words."""
    return credentials.describe(account.token_backend)


def shell_history_path() -> Path:
    """Return where the shell keeps its history."""
    return config_dir() / "shell-history"
