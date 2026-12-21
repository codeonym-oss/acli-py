"""Ways into any API without knowing its commands: `api`, `graphql` and `find`."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qsl

import typer
from rich.markup import escape

from acli_py.application.commands.run_operation.command import RunOperation
from acli_py.application.queries.find_operations.query import FindOperations
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.bootstrap import operations
from acli_py.domain.rest.call import assignments
from acli_py.domain.rest.operation import SAFE_METHODS, Body, Operation, Param
from acli_py.domain.rest.products import BY_KEY, Product, product
from acli_py.domain.rest.search import words
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    OutputOpt,
    YesOpt,
    fail,
    fmt,
    guarded,
    read_text,
)
from acli_py.presentation.cli.products.operations import (
    DataOpt,
    FieldOpt,
    MostOpt,
    OutFileOpt,
    body_from,
)
from acli_py.presentation.cli.products.session import connect_api, show
from acli_py.presentation.output import Column, Format

METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH")
PRODUCTS_HELP = f"One of: {', '.join(BY_KEY)}."

ProductOpt = Annotated[str | None, typer.Option("--product", "-P", help=PRODUCTS_HELP)]


def raw_operation(of: Product, method: str, path: str, query: list[str]) -> Operation:
    """Return an operation for any method and path, with what the catalog knows about it.

    A path starting with '/' goes from the product's server, any other from its API's root. A
    POST counts as a change unless the catalog says it only reads.
    """
    if "://" in path:
        raise ValueError(f"give the path alone, not the whole address: {path}")
    url = of.root[: of.root.index("}") + 1] + path if path.startswith("/") else f"{of.root}/{path}"
    known = operations().match(of.key, method, url)
    reads = known.reads if known else method in SAFE_METHODS
    params = tuple(Param(name, "[string]") for name in dict.fromkeys(query))
    if known:
        # Known so that pages can be followed; what is required is up to the API here.
        params += tuple(
            replace(p, required=False)
            for p in known.params
            if p.where == "query" and p.name not in query
        )
    return Operation(
        of.key, "raw", method.lower(), method, url, params=params, reads=reads,
        body=(known.body if known else None) or Body("application/json"),
    )  # fmt: skip


@guarded
def api(
    method: Annotated[str, typer.Argument(help="GET, POST, PUT, DELETE or PATCH.")],
    path: Annotated[
        str,
        typer.Argument(help="Path: /rest/api/3/myself, or just myself. {cloudId} is filled in."),
    ],
    of: ProductOpt = "jira",
    data: DataOpt = None,
    fields: FieldOpt = None,
    query: Annotated[
        list[str] | None, typer.Option("--query", "-q", help="Query parameter KEY=VALUE.")
    ] = None,
    limit: MostOpt = None,
    all_pages: AllOpt = False,
    out_file: OutFileOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Call any endpoint of any product with your credentials, and print the JSON.

    For what has no command yet: every documented operation is under `acli-py PRODUCT api`, and
    `acli-py find` looks one up. A path without a leading '/' starts at the product's API
    (/rest/api/3 for Jira, /wiki/api/v2 for Confluence). Changes ask first, honour --dry-run
    and are kept in the audit log.

    [dim]acli-py api GET myself
    acli-py api GET pages -q limit=5 --product confluence
    acli-py api POST /rest/api/3/issue -d @issue.json --dry-run
    acli-py api GET members/me -P trello[/]
    """
    method = method.upper()
    if method not in METHODS:
        raise fail(f"Unsupported method {escape(method)}.")
    values: dict[str, list[str]] = {}
    path, _, inline = path.partition("?")
    for key, value in parse_qsl(inline, keep_blank_values=True):  # escaped, as in any address
        values.setdefault(key, []).append(value)
    for item in query or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise fail(f"--query takes KEY=VALUE, got {escape(item)!r}.")
        values.setdefault(key, []).append(value)
    operation = raw_operation(product(of or "jira"), method, path, list(values))
    session = connect_api(dry_run, yes=yes)
    call = session.call(
        operation, values, fields=dict(assignments(fields or [])), body=body_from(data)
    )
    if operation.reads:
        view = session.send(ReadOperation(call, limit, all_pages, out_file))
    else:
        view = AnswerView(session.send(RunOperation(call)))
    show(view, Format.json, save_to=out_file)


# ── GraphQL ──────────────────────────────────────────────────────────────────


@guarded
def graphql(
    document: Annotated[str, typer.Argument(help="The query or mutation, @file, or '-'.")],
    variables: Annotated[
        list[str] | None,
        typer.Option("--var", "-v", help="A variable: NAME=TEXT, or NAME:=JSON."),
    ] = None,
    operation_name: Annotated[
        str | None, typer.Option("--operation", help="Which operation to run, if several.")
    ] = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Ask Atlassian's GraphQL gateway, for what has no REST API: Goals, Projects, Compass….

    Anything with a mutation in it counts as a change: it asks first, and a dry run holds it
    back. Errors in the answer are printed and make the command exit 1.

    [dim]acli-py graphql '{ me { user { name accountId } } }'
    acli-py graphql @query.graphql -v cloudId=… -v first:=10[/]
    """
    text = (
        read_text(None, Path(document[1:]))
        if document.startswith("@")
        else read_text(document, None)
    )
    if not text or not text.strip():
        raise fail("The GraphQL document is empty.")
    reads = not re.search(r"\b(mutation|subscription)\b", text)
    operation = Operation(
        "compass", "graphql", "query" if reads else "mutation", "POST",
        "{site}/gateway/api/graphql", "Run a GraphQL query" if reads else "Run a GraphQL mutation",
        body=Body("application/json", required=True), reads=reads,
    )  # fmt: skip
    body: dict[str, Any] = {"query": text, "variables": dict(assignments(variables or []))}
    if operation_name:
        body["operationName"] = operation_name
    session = connect_api(dry_run, yes=yes)
    call = session.call(operation, body=body)
    if reads:
        view = session.send(ReadOperation(call))
    else:
        view = AnswerView(session.send(RunOperation(call)))
    show(view, Format.json)
    data = view.answer.data
    if isinstance(data, dict) and data.get("errors"):
        first = data["errors"][0]
        raise fail(escape(str(first.get("message") if isinstance(first, dict) else first)))


# ── finding commands ─────────────────────────────────────────────────────────


def everyday(root: Any) -> list[tuple[str, str]]:
    """Return every hand-written command with the first line of its help."""
    found: list[tuple[str, str]] = []

    def walk(command: Any, path: list[str]) -> None:
        for name, sub in command.commands.items():
            if sub.hidden or (name == "api" and path):
                continue
            if hasattr(sub, "commands"):
                walk(sub, [*path, name])
            else:
                about = (sub.help or "").strip().splitlines()
                found.append((" ".join([*path, name]), about[0] if about else ""))

    walk(root, [])
    return found


@guarded
def find(
    ctx: typer.Context,
    wanted: Annotated[list[str], typer.Argument(help="What to do, in words: merge pull request.")],
    of: ProductOpt = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", min=1, help="Show at most this many.")
    ] = 15,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Find the command for something, in every product.

    Everyday commands come first, then REST operations. Works offline: it searches what is
    built in. Run a result with --help, or an operation with --schema.

    [dim]acli-py find create page
    acli-py find merge pull request --product bitbucket
    acli-py find on call --json[/]
    """
    text = " ".join(wanted)
    key = product(of).key if of else None
    needed = set(words(text))
    rows = [
        {"command": f"acli-py {path}", "summary": about, "kind": "everyday", "changesData": None}
        for path, about in everyday(ctx.find_root().command)
        if needed
        and needed <= set(words(f"{path} {about}"))
        and (key is None or path.startswith(f"{key} "))
    ]
    rows.sort(key=lambda row: len(words(row["command"])))
    session = connect_api()
    rows += [
        {
            "command": o.command,
            "summary": o.summary,
            "kind": f"{o.method} {o.path}",
            "changesData": not o.reads,
        }
        for o in session.send(FindOperations(text, key, limit))
    ]
    empty = "No command matches every word. Try fewer, or `acli-py PRODUCT api --help`."
    chosen = fmt(as_json, chosen=out)
    if rows and chosen is Format.table:
        for row in rows[:limit]:  # long commands stay whole, to copy
            about = f"[cyan]{escape(row['command'])}[/]\n    {escape(row['summary'])}"
            rest = "" if row["kind"] == "everyday" else f"  [dim]{escape(row['kind'])}[/]"
            output.console.print(about + rest, soft_wrap=True, highlight=False)
        return
    columns = [
        Column("Command", lambda r: r["command"]),
        Column("What it does", lambda r: r["summary"]),
        Column("REST", lambda r: "" if r["kind"] == "everyday" else r["kind"]),
    ]
    output.emit(rows[:limit], columns, chosen, empty=empty)
