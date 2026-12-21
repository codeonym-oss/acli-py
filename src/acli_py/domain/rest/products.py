"""The Atlassian products: what each is for, how it signs in, and what fills its paths."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


class SignIn(StrEnum):
    """How requests to a product are signed."""

    site = "site"  # the account of `acli-py auth login`: email and API token
    basic = "basic"  # an email and an API token of its own
    trello = "trello"  # an API key and a token
    bearer = "bearer"  # one API key
    statuspage = "statuspage"  # one API key, sent the Statuspage way


@dataclass(frozen=True)
class Product:
    """One Atlassian product, as a command: `acli-py KEY …`.

    `settings` maps path parameters to the setting that fills them when they are left out
    (`orgId` → `org-id`); `found` are the ones the client looks up on the site by itself.
    `root` is where a relative path given to `acli-py api` goes.
    """

    key: str
    title: str
    about: str
    sign_in: SignIn
    root: str
    token_url: str
    docs_url: str
    settings: Mapping[str, str] = field(default_factory=dict, hash=False)
    found: tuple[str, ...] = ()
    fallbacks: Mapping[str, str] = field(default_factory=dict, hash=False)
    check: str = ""  # the operation that proves a key works: 'group/name'

    @property
    def own_key(self) -> bool:
        """Return whether the product has a key of its own, rather than the site account."""
        return self.sign_in is not SignIn.site


TOKENS = "https://id.atlassian.com/manage-profile/security/api-tokens"
DOCS = "https://developer.atlassian.com/cloud"

PRODUCTS = (
    Product(
        "jira", "Jira", "Work items, projects, boards, sprints, workflows, fields and permissions.",
        SignIn.site, "{site}/rest/api/3", TOKENS, f"{DOCS}/jira/platform/rest/v3/",
    ),
    Product(
        "confluence", "Confluence", "Pages, blog posts, spaces, comments, attachments and search.",
        SignIn.site, "{site}/wiki/api/v2", TOKENS, f"{DOCS}/confluence/rest/v2/",
    ),
    Product(
        "jsm", "Jira Service Management", "Service desks, customer requests, queues and SLAs.",
        SignIn.site, "{site}/rest/servicedeskapi", TOKENS, f"{DOCS}/jira/service-desk/rest/",
    ),
    Product(
        "ops", "JSM Operations", "Alerts, on-call schedules, escalations and status pages.",
        SignIn.site, "{gateway}/jsm/ops/api/{cloudId}/v1", TOKENS,
        f"{DOCS}/jira/service-desk-ops/rest/v2/", found=("cloudId",),
    ),
    Product(
        "assets", "Assets", "Object schemas, object types, objects and imports (CMDB).",
        SignIn.site, "{gateway}/ex/jira/{cloudId}/jsm/assets/workspace/{workspaceId}/v1", TOKENS,
        f"{DOCS}/assets/rest/", found=("cloudId", "workspaceId"),
    ),
    Product(
        "forms", "Forms", "Forms on work items, customer requests and projects.",
        SignIn.site, "{gateway}/jira/forms/cloud/{cloudId}", TOKENS,
        f"{DOCS}/forms/rest/", found=("cloudId",),
    ),
    Product(
        "automation", "Automation", "Automation rules, manual rules and templates.",
        SignIn.site, "{gateway}/automation/public/{product}/{cloudid}/rest/v1", TOKENS,
        f"{DOCS}/automation/rest/", settings={"product": "automation-product"},
        found=("cloudid",), fallbacks={"product": "jira"},
    ),
    Product(
        "bitbucket", "Bitbucket", "Repositories, pull requests, pipelines and branches.",
        SignIn.basic, "{bitbucket}", TOKENS, f"{DOCS}/bitbucket/rest/",
        settings={"workspace": "workspace", "repo_slug": "repo"}, check="users/get-current-user",
    ),
    Product(
        "trello", "Trello", "Boards, lists, cards, checklists and members.",
        SignIn.trello, "{trello}", "https://trello.com/power-ups/admin", f"{DOCS}/trello/rest/",
        check="members/get-member",
    ),
    Product(
        "compass", "Compass", "Component metrics, events, packages and attachments.",
        SignIn.site, "{site}/gateway/api/compass/v1", TOKENS, f"{DOCS}/compass/rest/",
    ),
    Product(
        "focus", "Focus", "Focus areas, organizations and funds.",
        SignIn.site, "{site}/gateway/api/focus/v1", TOKENS, f"{DOCS}/focus/rest/",
    ),
    Product(
        "teams", "Teams", "Atlassian teams, their members and external links.",
        SignIn.site, "{gateway}/public/teams/v1", TOKENS,
        "https://developer.atlassian.com/platform/teams/rest/v1/",
        settings={"orgId": "org-id"},
    ),
    Product(
        "statuspage", "Statuspage", "Status pages, incidents, components and subscribers.",
        SignIn.statuspage, "{statuspage}", "https://manage.statuspage.io/",
        "https://developer.statuspage.io/", settings={"page_id": "statuspage-id"},
        check="pages/get-list-of-pages",
    ),
    Product(
        "admin", "Atlassian Administration",
        "Organizations, users, groups, policies, API tokens and audit events.",
        SignIn.bearer, "{gateway}/admin/v1", "https://admin.atlassian.com/",
        f"{DOCS}/admin/", settings={"orgId": "org-id"}, check="orgs/get-orgs",
    ),
    Product(
        "scim", "User provisioning (SCIM)", "Users and groups synced from an identity provider.",
        SignIn.bearer, "{gateway}/scim/directory/{directoryId}", "https://admin.atlassian.com/",
        f"{DOCS}/admin/user-provisioning/rest/",
        settings={"directoryId": "scim-directory-id", "orgId": "org-id"},
    ),
)  # fmt: skip

BY_KEY = {p.key: p for p in PRODUCTS}


def product(key: str) -> Product:
    """Return a product by its key; raises `ValueError` naming the known ones."""
    found = BY_KEY.get(key.strip().lower())
    if found is None:
        raise ValueError(f"no product called {key!r}: choose one of {', '.join(BY_KEY)}")
    return found
