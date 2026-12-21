"""Bitbucket's everyday commands: repositories, pull requests, pipelines and branches."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer
from rich.markdown import Markdown
from rich.markup import escape

from acli_py.application.queries.read_operation.view import dig
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    WebOpt,
    YesOpt,
    fail,
    fmt,
    guarded,
    open_url,
    read_text,
)
from acli_py.presentation.cli.products.session import ApiSession, connect_api, show

repo_app = typer.Typer(help="Repositories.", no_args_is_help=True)
pr_app = typer.Typer(help="Pull requests: open, review, merge.", no_args_is_help=True)
pipeline_app = typer.Typer(help="Pipelines: run, watch, stop.", no_args_is_help=True)
branch_app = typer.Typer(help="Branches.", no_args_is_help=True)

RepoOpt = Annotated[
    str | None,
    typer.Option(
        "--repo", "-R", help="REPO or WORKSPACE/REPO (defaults: `config set repo`, `workspace`)."
    ),
]
WorkspaceOpt = Annotated[
    str | None, typer.Option("--workspace", "-w", help="Workspace (default: `config set`).")
]
NumberArg = Annotated[int, typer.Argument(help="Pull request number.")]
BuildArg = Annotated[str, typer.Argument(help="Pipeline build number or uuid.")]
PR_COLUMNS = ("id", "title", "state", "Author=author.display_name",
              "From=source.branch.name", "To=destination.branch.name")  # fmt: skip
PIPELINE_COLUMNS = ("Build=build_number", "State=state.name", "Result=state.result.name",
                    "Branch=target.ref_name", "Started=created_on",
                    "Seconds=build_seconds_used")  # fmt: skip


def repository(session: ApiSession, repo: str | None) -> dict[str, Any]:
    """Return the workspace and repository a command works on."""
    workspace, _, name = (repo or "").rpartition("/")
    return {
        "workspace": session.setting("workspace", workspace or None, "--repo WORKSPACE/REPO"),
        "repo_slug": session.setting("repo", name or None, "--repo REPO"),
    }


# ── repositories ─────────────────────────────────────────────────────────────


@repo_app.command("list")
@guarded
def repo_list(
    workspace: WorkspaceOpt = None,
    query: Annotated[
        str | None, typer.Option("--query", "-q", help='Bitbucket filter: name ~ "api".')
    ] = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List a workspace's repositories, the latest changed first."""
    session = connect_api()
    values = {
        "workspace": session.setting("workspace", workspace, "--workspace NAME"),
        "q": query,
        "sort": "-updated_on",
    }
    view = session.read("bitbucket/repositories/list-repositories-in-workspace", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    columns = ("Repository=full_name", "Language=language", "Private=is_private",
               "Updated=updated_on", "Description=description")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns)


@repo_app.command("view")
@guarded
def repo_view(repo: RepoOpt = None, web: WebOpt = False, as_json: JsonOpt = False) -> None:
    """Show a repository."""
    session = connect_api()
    view = session.read("bitbucket/repositories/get-repository", repository(session, repo))
    if web:
        open_url(str(dig(view.to_json(), "links.html.href")))
        return
    show(view, fmt(as_json))


@repo_app.command("create")
@guarded
def repo_create(
    repo: Annotated[str, typer.Argument(help="REPO or WORKSPACE/REPO.")],
    project: Annotated[
        str | None, typer.Option("--project", "-p", help="Key of the project to put it in.")
    ] = None,
    description: Annotated[str | None, typer.Option("--description", "-d")] = None,
    public: Annotated[bool, typer.Option("--public", help="Anyone can read it.")] = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Create a repository, private unless --public."""
    session = connect_api(dry_run, yes=yes)
    fields = {"scm": "git", "is_private": not public, "description": description}
    if project:
        fields["project.key"] = project
    view = session.run(
        "bitbucket/repositories/create-repository", repository(session, repo), fields=fields
    )
    if not view.answer.planned:
        output.success(f"Created {escape(str(dig(view.to_json(), 'full_name')))}")


# ── pull requests ────────────────────────────────────────────────────────────


@pr_app.command("list")
@guarded
def pr_list(
    repo: RepoOpt = None,
    state: Annotated[
        list[str] | None,
        typer.Option("--state", "-s", help="OPEN (the default), MERGED, DECLINED, SUPERSEDED."),
    ] = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List a repository's pull requests, open ones unless --state."""
    session = connect_api()
    states = [s.upper() for s in state or ["OPEN"]]
    operation = "bitbucket/pull-requests/list-pull-requests"
    values = {**repository(session, repo), "state": states}
    show(session.read(operation, values, limit=limit, all_pages=all_pages),
         fmt(as_json, chosen=out), PR_COLUMNS, empty="No pull requests.")  # fmt: skip


@pr_app.command("view")
@guarded
def pr_view(
    number: NumberArg, repo: RepoOpt = None, web: WebOpt = False, as_json: JsonOpt = False
) -> None:
    """Show a pull request."""
    session = connect_api()
    values = {**repository(session, repo), "pull_request_id": number}
    view = session.read("bitbucket/pull-requests/get-pull-request", values)
    data = view.to_json()
    link = str(dig(data, "links.html.href") or "")
    if web:
        open_url(link)
        return
    if as_json:
        output.print_json(data)
        return
    rows = [
        ("State", data.get("state")),
        ("Author", escape(str(dig(data, "author.display_name") or ""))),
        ("Branches", escape(f"{dig(data, 'source.branch.name')} → "
                            f"{dig(data, 'destination.branch.name')}")),
        ("Approved by", [escape(str(dig(p, "user.display_name")))
                         for p in data.get("participants") or [] if p.get("approved")]),
        ("Comments", data.get("comment_count")),
        ("Updated", data.get("updated_on")),
        ("Link", escape(link)),
    ]  # fmt: skip
    output.console.print(output.details(f"#{number} {escape(str(data.get('title')))}", rows))
    if text := dig(data, "summary.raw") or data.get("description"):
        output.console.print(Markdown(str(text)))


@pr_app.command("create")
@guarded
def pr_create(
    title: Annotated[str, typer.Option("--title", "-t", help="Its title.")],
    source: Annotated[str, typer.Option("--source", "-s", help="The branch to merge.")],
    destination: Annotated[
        str | None, typer.Option("--into", help="Where to (default: the main branch).")
    ] = None,
    body: Annotated[
        str | None, typer.Option("--body", "-b", help="Description, in Markdown ('-': stdin).")
    ] = None,
    body_file: Annotated[Path | None, typer.Option("--body-file", "-f")] = None,
    reviewers: Annotated[
        list[str] | None, typer.Option("--reviewer", "-r", help="A reviewer's account id or uuid.")
    ] = None,
    close: Annotated[
        bool, typer.Option("--close-branch", help="Delete the branch once merged.")
    ] = False,
    repo: RepoOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Open a pull request.

    [dim]acli-py bitbucket pr create -R acme/api -t "Fix login" -s fix/login --close-branch[/]
    """
    session = connect_api(dry_run, yes=yes)
    fields: dict[str, Any] = {
        "title": title,
        "source.branch.name": source,
        "destination.branch.name": destination,
        "description": read_text(body, body_file),
        "close_source_branch": close,
        "reviewers": [{"uuid" if r.startswith("{") else "account_id": r} for r in reviewers or []]
        or None,
    }
    view = session.run(
        "bitbucket/pull-requests/create-pull-request", repository(session, repo), fields=fields
    )
    if not view.answer.planned:
        data = view.to_json()
        link = escape(str(dig(data, "links.html.href")))
        output.success(f"Opened pull request {data.get('id')}: {link}")


def _act(number: int, repo: str | None, operation: str, done: str, dry_run: bool, yes: bool,
         fields: dict[str, Any] | None = None) -> None:  # fmt: skip
    session = connect_api(dry_run, yes=yes)
    values = {**repository(session, repo), "pull_request_id": number}
    view = session.run(f"bitbucket/pull-requests/{operation}", values, fields=fields)
    if not view.answer.planned:
        output.success(f"{done} pull request {number}")


@pr_app.command("approve")
@guarded
def pr_approve(
    number: NumberArg, repo: RepoOpt = None, dry_run: DryRunOpt = False, yes: YesOpt = False
) -> None:
    """Approve a pull request."""
    _act(number, repo, "approve-pull-request", "Approved", dry_run, yes)


@pr_app.command("merge")
@guarded
def pr_merge(
    number: NumberArg,
    strategy: Annotated[
        str | None, typer.Option("--strategy", help="merge_commit, squash, fast_forward…")
    ] = None,
    message: Annotated[
        str | None, typer.Option("--message", "-m", help="The merge commit's message.")
    ] = None,
    close: Annotated[
        bool | None, typer.Option("--close-branch/--keep-branch", help="Delete the branch.")
    ] = None,
    repo: RepoOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Merge a pull request."""
    fields = {"merge_strategy": strategy, "message": message, "close_source_branch": close}
    _act(number, repo, "merge-pull-request", "Merged", dry_run, yes, fields)


@pr_app.command("decline")
@guarded
def pr_decline(
    number: NumberArg, repo: RepoOpt = None, dry_run: DryRunOpt = False, yes: YesOpt = False
) -> None:
    """Decline a pull request."""
    _act(number, repo, "decline-pull-request", "Declined", dry_run, yes)


@pr_app.command("comment")
@guarded
def pr_comment(
    number: NumberArg,
    body: Annotated[str, typer.Option("--body", "-b", help="Markdown, or '-' for stdin.")],
    repo: RepoOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Comment on a pull request."""
    text = read_text(body, None)
    if not text or not text.strip():
        raise fail("The comment is empty.")
    fields = {"content.raw": text}
    _act(number, repo, "create-comment-on-pull-request", "Commented on", dry_run, yes, fields)


@pr_app.command("diff")
@guarded
def pr_diff(number: NumberArg, repo: RepoOpt = None) -> None:
    """Print a pull request's diff.

    [dim]acli-py bitbucket pr diff 12 | delta[/]
    """
    session = connect_api()
    values = {**repository(session, repo), "pull_request_id": number}
    show(session.read("bitbucket/pull-requests/list-changes-in-pull-request", values))


# ── pipelines and branches ───────────────────────────────────────────────────


@pipeline_app.command("list")
@guarded
def pipeline_list(
    repo: RepoOpt = None,
    limit: LimitOpt = 20,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List the latest pipelines."""
    session = connect_api()
    values = {**repository(session, repo), "sort": "-created_on"}
    view = session.read("bitbucket/pipelines/list-pipelines", values, limit=limit)
    show(view, fmt(as_json, chosen=out), PIPELINE_COLUMNS)


@pipeline_app.command("view")
@guarded
def pipeline_view(build: BuildArg, repo: RepoOpt = None, as_json: JsonOpt = False) -> None:
    """Show a pipeline and its steps."""
    session = connect_api()
    values = {**repository(session, repo), "pipeline_uuid": build}
    pipeline = session.read("bitbucket/pipelines/get-pipeline", values)
    steps = session.read("bitbucket/pipelines/list-steps-for-pipeline", values, limit=100)
    if as_json:
        output.print_json({**pipeline.to_json(), "steps": steps.rows or []})
        return
    data = pipeline.to_json()
    rows = [(c.partition("=")[0], dig(data, c.partition("=")[2])) for c in PIPELINE_COLUMNS]
    output.console.print(output.details(f"Pipeline {escape(build)}", rows))
    show(steps, columns=("Step=name", "State=state.name", "Result=state.result.name",
                         "Seconds=duration_in_seconds"))  # fmt: skip


@pipeline_app.command("run")
@guarded
def pipeline_run(
    branch: Annotated[str, typer.Option("--branch", "-b", help="The branch to run on.")],
    custom: Annotated[
        str | None, typer.Option("--custom", "-c", help="A custom pipeline's name.")
    ] = None,
    variables: Annotated[
        list[str] | None, typer.Option("--var", help="A variable: KEY=VALUE.")
    ] = None,
    repo: RepoOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Start a pipeline."""
    target: dict[str, Any] = {
        "type": "pipeline_ref_target", "ref_type": "branch", "ref_name": branch
    }  # fmt: skip
    if custom:
        target["selector"] = {"type": "custom", "pattern": custom}
    made = []
    for item in variables or []:
        key, equals, value = item.partition("=")
        if not equals:
            raise fail(f"--var takes KEY=VALUE, got {escape(item)!r}.")
        made.append({"key": key, "value": value})
    session = connect_api(dry_run, yes=yes)
    view = session.run(
        "bitbucket/pipelines/run-pipeline", repository(session, repo),
        body={"target": target, **({"variables": made} if made else {})},
    )  # fmt: skip
    if not view.answer.planned:
        output.success(f"Started pipeline {dig(view.to_json(), 'build_number')}")


@pipeline_app.command("stop")
@guarded
def pipeline_stop(
    build: BuildArg, repo: RepoOpt = None, dry_run: DryRunOpt = False, yes: YesOpt = False
) -> None:
    """Stop a running pipeline."""
    session = connect_api(dry_run, yes=yes)
    values = {**repository(session, repo), "pipeline_uuid": build}
    show(session.run("bitbucket/pipelines/stop-pipeline", values), done="Stopping it")


@branch_app.command("list")
@guarded
def branch_list(
    repo: RepoOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List a repository's branches, the latest changed first."""
    session = connect_api()
    values = {**repository(session, repo), "sort": "-target.date"}
    view = session.read("bitbucket/refs/list-open-branches", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    columns = ("Name=name", "Commit=target.hash", "Date=target.date", "By=target.author.raw")
    show(view, fmt(as_json, chosen=out), columns)
