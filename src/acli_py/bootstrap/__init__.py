"""The composition root: the one place that wires infrastructure into the application.

Front ends (the CLI, the shell, the TUI) never build Jira clients, catalogs or handlers
themselves: they open a site (`accounts`) and ask for a ready bus or catalog (`wiring`).
Swapping an adapter (a fake Jira in tests, another backend later) means changing this package.
"""

from acli_py.bootstrap.accounts import (
    SETTINGS,
    Account,
    Atlassian,
    Config,
    Credential,
    Site,
    forget_product,
    forget_token,
    normalize_url,
    open_atlassian,
    open_site,
    product_credential,
    save_product,
    shell_history_path,
    sign_in,
    site_host,
    token_of,
    token_store,
)
from acli_py.bootstrap.wiring import (
    History,
    SiteResolver,
    Views,
    build_api_bus,
    build_bus,
    build_catalog,
    operations,
    query_history,
    saved_views,
)

__all__ = [
    "SETTINGS",
    "Account",
    "Atlassian",
    "Config",
    "Credential",
    "History",
    "Site",
    "SiteResolver",
    "Views",
    "build_api_bus",
    "build_bus",
    "build_catalog",
    "forget_product",
    "forget_token",
    "normalize_url",
    "open_atlassian",
    "open_site",
    "operations",
    "product_credential",
    "query_history",
    "save_product",
    "saved_views",
    "shell_history_path",
    "sign_in",
    "site_host",
    "token_of",
    "token_store",
]
