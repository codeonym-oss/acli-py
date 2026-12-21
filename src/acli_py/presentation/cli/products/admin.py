"""Administration's everyday commands: organizations, users, groups, and the audit log."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.markup import escape

from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    YesOpt,
    fmt,
    guarded,
)
from acli_py.presentation.cli.products.session import connect_api, show, show_done

org_app = typer.Typer(help="Organizations your key manages.", no_args_is_help=True)
user_app = typer.Typer(help="People in the organization.", no_args_is_help=True)
group_app = typer.Typer(help="Groups and who is in them.", no_args_is_help=True)

OrgOpt = Annotated[
    str | None, typer.Option("--org-id", help="Organization id (default: `config set org-id`).")
]
DirectoryOpt = Annotated[
    str, typer.Option("--directory", help="Directory id; '-' is every directory.")
]


@org_app.command("list")
@guarded
def org_list(as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List organizations; save one with `acli-py config set org-id ID`."""
    view = connect_api().read("admin/orgs/get-orgs", all_pages=True)
    show(view, fmt(as_json, chosen=out), ("id", "Name=attributes.name"))


@user_app.command("list")
@guarded
def user_list(
    text: Annotated[str | None, typer.Argument(help="Part of a name or email.")] = None,
    directory: DirectoryOpt = "-",
    org: OrgOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List or search the organization's users."""
    view = connect_api().read(
        "admin/users/search-directory-users", {"orgId": org, "directoryId": directory},
        fields={"searchTerm": text}, limit=limit, all_pages=all_pages,
    )  # fmt: skip
    columns = ("accountId", "Name=name", "Email=email", "Status=accountStatus")
    show(view, fmt(as_json, chosen=out), columns)


@user_app.command("suspend")
@guarded
def user_suspend(
    account: Annotated[str, typer.Argument(help="Account id.")],
    directory: Annotated[str, typer.Option("--directory", help="Directory id.")],
    org: OrgOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Take away a user's access to the directory's products (`restore` gives it back)."""
    values = {"orgId": org, "directoryId": directory, "accountId": account}
    session = connect_api(dry_run, yes=yes)
    view = session.run("admin/users/suspend-user-access-in-directory", values)
    show_done(view, f"Suspended {escape(account)}")


@user_app.command("restore")
@guarded
def user_restore(
    account: Annotated[str, typer.Argument(help="Account id.")],
    directory: Annotated[str, typer.Option("--directory", help="Directory id.")],
    org: OrgOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Give a suspended user their access back."""
    values = {"orgId": org, "directoryId": directory, "accountId": account}
    session = connect_api(dry_run, yes=yes)
    view = session.run("admin/users/restore-user-access-in-directory", values)
    show_done(view, f"Restored {escape(account)}")


@group_app.command("list")
@guarded
def group_list(
    text: Annotated[str | None, typer.Argument(help="Part of a name.")] = None,
    directory: DirectoryOpt = "-",
    org: OrgOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List or search groups."""
    view = connect_api().read(
        "admin/groups/search-directory-groups", {"orgId": org, "directoryId": directory},
        fields={"searchTerm": text}, limit=limit, all_pages=all_pages,
    )  # fmt: skip
    show(view, fmt(as_json, chosen=out), ("id", "Name=name", "Description=description"))


@group_app.command("members")
@guarded
def group_members(
    group: Annotated[str, typer.Argument(help="Group id.")],
    directory: DirectoryOpt = "-",
    org: OrgOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List who is in a group."""
    view = connect_api().read(
        "admin/users/search-directory-users", {"orgId": org, "directoryId": directory},
        fields={"groupIds": [group]}, limit=limit, all_pages=all_pages,
    )  # fmt: skip
    show(view, fmt(as_json, chosen=out), ("accountId", "Name=name", "Email=email"))


@group_app.command("add")
@guarded
def group_add(
    group: Annotated[str, typer.Argument(help="Group id.")],
    account: Annotated[str, typer.Argument(help="Account id.")],
    directory: Annotated[str, typer.Option("--directory", help="Directory id.")],
    org: OrgOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Put a user in a group."""
    values = {"orgId": org, "directoryId": directory, "groupId": group}
    session = connect_api(dry_run, yes=yes)
    view = session.run("admin/groups/add-user-to-group", values, fields={"accountId": account})
    show_done(view, f"Added {escape(account)}")


@group_app.command("remove")
@guarded
def group_remove(
    group: Annotated[str, typer.Argument(help="Group id.")],
    account: Annotated[str, typer.Argument(help="Account id.")],
    directory: Annotated[str, typer.Option("--directory", help="Directory id.")],
    org: OrgOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Take a user out of a group."""
    values = {"orgId": org, "directoryId": directory, "groupId": group, "accountId": account}
    view = connect_api(dry_run, yes=yes).run("admin/groups/remove-user-from-group", values)
    show_done(view, f"Removed {escape(account)}")


@guarded
def events(
    text: Annotated[str | None, typer.Argument(help="Words to look for.")] = None,
    since: Annotated[
        str | None, typer.Option("--from", help="From this time, in Unix milliseconds.")
    ] = None,
    org: OrgOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Read the organization's audit log, newest first."""
    values = {"orgId": org, "q": text, "from": since}
    view = connect_api().read("admin/events/get-events", values, limit=limit, all_pages=all_pages)
    columns = ("Time=attributes.time", "Action=attributes.action", "By=attributes.actor.name",
               "id")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns, empty="No events.")
