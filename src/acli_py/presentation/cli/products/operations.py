"""`acli-py PRODUCT api GROUP OPERATION`: every REST operation as a command of its own.

Commands are built from the catalog when they are asked for: naming a group reads the product's
file, naming an operation builds that one command. Path parameters are arguments; query
parameters and the body's top-level fields are options, typed and explained as Atlassian
documents them; `--field body.value=…` and `--data` reach the rest of the body.
"""

from __future__ import annotations

import inspect
import json
import keyword
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer
import typer.main
from rich.markup import escape
from typer.core import TyperGroup

from acli_py.application.commands.run_operation.command import RunOperation
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.bootstrap import operations
from acli_py.domain.rest.answers import page_size_param, turns_pages
from acli_py.domain.rest.call import CallError, assignments
from acli_py.domain.rest.operation import Operation, Param, option_name
from acli_py.domain.rest.products import Product, product
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    OutputOpt,
    YesOpt,
    fmt,
    guarded,
    read_text,
)
from acli_py.presentation.cli.products.session import connect_api, show

TYPES: dict[str, type] = {"integer": int, "number": float, "boolean": bool}
# Our own options, which a parameter of the same name makes way for.
TAKEN = {"data", "field", "file", "out-file", "schema", "json", "output", "columns", "limit",
         "all", "dry-run", "yes", "help"}  # fmt: skip
METAVARS = {"string": "TEXT", "integer": "INTEGER", "number": "NUMBER", "object": "JSON"}

DataOpt = Annotated[
    str | None,
    typer.Option(
        "--data",
        "-d",
        help="The whole body as JSON, or @file, or '-' for stdin. Other options are set in it.",
        show_default=False,
    ),
]
FieldOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--field",
        "-F",
        help="Set a body field: NAME=TEXT, or NAME:=JSON. Dots go inside: body.value='<p>Hi</p>'.",
        show_default=False,
    ),
]
FileOpt = Annotated[
    list[str] | None,
    typer.Option("--file", help="A file to send: PATH, or FIELD=PATH.", show_default=False),
]
OutFileOpt = Annotated[
    Path | None,
    typer.Option("--out-file", help="Save the answer to this file.", show_default=False),
]
ColumnsOpt = Annotated[
    str | None,
    typer.Option(
        "--columns",
        help="Fields to show, comma-separated; dots go inside: id,title,version.number.",
        show_default=False,
    ),
]
MostOpt = Annotated[
    int | None,
    typer.Option(
        "--limit",
        "-l",
        min=1,
        help="Show at most this many, over as many pages as it takes (default: one page).",
        show_default=False,
    ),
]


# ── building a command from an operation ─────────────────────────────────────


@dataclass(frozen=True)
class Slot:
    """One parameter as the command takes it: its Python name, and its option."""

    param: Param
    key: str
    option: str
    argument: bool = False


def slots(operation: Operation) -> list[Slot]:
    """Return how each parameter and body field is given on the command line.

    What the client finds by itself (the cloud id) isn't asked for, and what a setting can fill
    (the organization) is an option instead of an argument.
    """
    of = product(operation.product)
    found: list[Slot] = []
    options = set(TAKEN)
    listing = operation.reads
    for param in operation.params:
        if param.name in of.found and param.where == "path":
            continue
        name = option_name(param.name)
        if param.where == "path" and param.name not in of.settings:
            found.append(Slot(param, _python(f"arg_{name}"), name, argument=True))
            continue
        if listing and param.where == "query" and name == "limit":
            continue  # --limit does it, over several pages
        if name in options:
            name = f"param-{name}"
        options.add(name)
        found.append(Slot(param, _python(f"opt_{name}"), name))
    for field in operation.body.fields if operation.body else ():
        if field.item_type == "file":
            continue  # --file
        name = option_name(field.name)
        if name in options:
            name = f"body-{name}"
        if name not in options:
            options.add(name)
            found.append(Slot(field, _python(f"set_{name}"), name))
    return found


def _python(name: str) -> str:
    name = name.replace("-", "_")
    return f"{name}_" if keyword.iskeyword(name) else name


def explain(param: Param) -> str:
    """Return a parameter's help: what it is, what it can be, and what it is by default."""
    parts = [" ".join(param.help.split())]
    if param.choices and len(param.choices) <= 20:
        parts.append(f"One of: {', '.join(param.choices)}.")
    if param.default and param.default not in param.help:
        parts.append(f"(default: {param.default})")
    if param.must_be_given and param.where != "path":
        parts.append("(required)")
    return escape(" ".join(p for p in parts if p))


def signature(slot: Slot) -> inspect.Parameter:
    """Return the parameter of the command's function that a slot becomes, as Typer reads it."""
    param = slot.param
    kind: Any = TYPES.get(param.item_type, str)
    metavar = METAVARS.get(param.item_type)
    if slot.argument:
        info: Any = typer.Argument(
            help=explain(param), metavar=slot.option.upper().replace("-", "_"), show_default=False
        )
        annotation: Any = Annotated[str, info]
        default: Any = inspect.Parameter.empty
    else:
        flag = f"--{slot.option}"
        if kind is bool and not param.many:
            flag, metavar = f"--{slot.option}/--no-{slot.option}", None
        info = typer.Option(
            flag,
            help=explain(param),
            metavar=metavar,
            show_default=False,
            rich_help_panel="Body" if param.where == "body" else "Parameters",
            autocompletion=(lambda: list(param.choices)) if param.choices else None,
        )
        annotation = Annotated[list[kind] | None if param.many else kind | None, info]
        default = None
    return inspect.Parameter(
        slot.key, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=annotation
    )


def example(operation: Operation, slotted: list[Slot]) -> str:
    """Return a command line that would work, with stand-ins for the values."""
    words = [operation.command]
    words += [s.option.upper().replace("-", "_") for s in slotted if s.argument]
    for slot in slotted:
        if not slot.argument and slot.param.must_be_given and slot.param.where != "path":
            value = {"boolean": "", "integer": " 1", "number": " 1.5", "object": " '{…}'"}.get(
                slot.param.item_type, f" {slot.param.choices[0] if slot.param.choices else '…'}"
            )
            words.append(f"--{slot.option}{value}")
    if operation.body and (operation.body.is_form or operation.body.is_file):
        files = operation.body.files
        if files or not operation.body.fields:
            name = files[0].name if files else "NAME"
            words.append("--file PATH" if operation.body.is_file else f"--file {name}=PATH")
    if operation.reads:
        words.append("--json")
    return " ".join(words)


def describe(operation: Operation, slotted: list[Slot]) -> str:
    """Return the command's help text, in Rich markup."""
    of = product(operation.product)
    notes = []
    if operation.deprecated:
        notes.append("[yellow]Deprecated: Atlassian is removing it.[/]")
    if operation.experimental:
        notes.append("[yellow]Experimental: it may change.[/]")
    kind = "Changes data: it asks first, unless --yes."
    if operation.reads or operation.adds:
        kind = "Reads only." if operation.reads else "Creates something, without asking."
    parts = [
        f"{escape(operation.summary)}.",
        *notes,
        escape(operation.description),
        f"{operation.method} {escape(operation.path)}  ·  {kind}",
        f"API reference: {of.docs_url}",
        f"[dim]{escape(example(operation, slotted))}\n"
        f"{escape(operation.command)} --schema      # its parameters and body, as JSON[/]",
    ]
    return "\n\n".join(p for p in parts if p)


def body_from(data: str | None) -> Any:
    """Return the JSON of --data: inline, @file, or '-' for stdin."""
    if data is None:
        return None
    from_file = Path(data[1:]) if data.startswith("@") else None
    text = read_text(None if from_file else data, from_file)
    try:
        return json.loads(text) if text and text.strip() else None
    except ValueError as error:
        raise CallError(f"--data is not valid JSON: {error}") from None


def files_from(operation: Operation, given: list[str] | None) -> list[tuple[str, str]]:
    """Return the files to send, each with its form field.

    A bare PATH goes in the operation's file field, or in one of the file's own name when the
    form takes any; it is the whole body when there is no form.
    """
    if not given:
        return []
    body = operation.body
    names = [f.name for f in body.files] if body else []
    found: list[tuple[str, str]] = []
    for item in given:
        name, equals, path = item.partition("=")
        if not equals or (name not in names and Path(item).exists()):
            name, path = "", item
            if body and body.is_form:
                name = names[0] if names else Path(item).name
        if not Path(path).is_file():
            raise CallError(f"no file called {path!r}")
        found.append((name, path))
    if len(found) > 1 and not (body and body.is_form):
        raise CallError(f"{operation.id} takes one file")
    return found


def pages(operation: Operation) -> bool:
    """Return whether an operation answers page by page (Bitbucket's specs don't say)."""
    fields = operation.body.fields if operation.body else ()
    accepts = frozenset(p.name for p in (*operation.params, *fields))
    return bool(
        page_size_param(accepts)
        or turns_pages(accepts)
        or (operation.product == "bitbucket" and operation.name.startswith("list-"))
    )


def make_command(operation: Operation) -> Callable[..., None]:
    """Return the function Typer turns into the operation's command."""
    slotted = slots(operation)

    def print_schema(wanted: bool) -> None:
        if wanted:
            output.print_json(operation.to_json())
            raise typer.Exit()

    schema_opt = Annotated[
        bool,
        typer.Option(
            "--schema",
            is_eager=True,
            callback=print_schema,
            help="Print the parameters and the body's shape as JSON, and send nothing.",
        ),
    ]

    @guarded
    def run(**given: Any) -> None:
        values = {s.param.name: given[s.key] for s in slotted if s.param.where != "body"}
        fields = {s.param.name: given[s.key] for s in slotted if s.param.where == "body"}
        fields = {k: v for k, v in fields.items() if v is not None}
        fields.update(assignments(given.get("field_") or []))
        body = body_from(given.get("data_"))
        files = files_from(operation, given.get("file_"))
        save_to: Path | None = given.get("out_file_")
        columns = [c.strip() for c in (given["columns_"] or "").split(",") if c.strip()]
        chosen = fmt(given["json_"], chosen=given["output_"])
        session = connect_api(given.get("dry_run_", False), yes=given.get("yes_", False))
        call = session.call(operation, values, fields=fields, body=body, files=files)
        if operation.reads:
            view = session.send(
                ReadOperation(call, given.get("limit_"), given.get("all_", False), save_to)
            )
        else:
            view = AnswerView(session.send(RunOperation(call)))
        show(view, chosen, columns, save_to=save_to)

    extra: list[tuple[str, Any, Any]] = []
    # Some specs leave out a body their operation does take, so a write can always send one.
    is_json = operation.body.is_json if operation.body else not operation.reads
    if is_json or (operation.body and not operation.body.is_form):
        extra.append(("data_", DataOpt, None))
    if is_json or (operation.body and operation.body.is_form):
        extra.append(("field_", FieldOpt, None))
    if operation.body and not operation.body.is_json:
        extra.append(("file_", FileOpt, None))
    if operation.reads:
        if pages(operation):
            extra += [("limit_", MostOpt, None), ("all_", AllOpt, False)]
        extra.append(("out_file_", OutFileOpt, None))
    else:
        extra += [("dry_run_", DryRunOpt, False), ("yes_", YesOpt, False)]
    extra += [
        ("columns_", ColumnsOpt, None),
        ("json_", JsonOpt, False),
        ("output_", OutputOpt, None),
        ("schema_", schema_opt, False),
    ]
    params = [signature(s) for s in slotted] + [
        inspect.Parameter(n, inspect.Parameter.KEYWORD_ONLY, default=d, annotation=a)
        for n, a, d in extra
    ]
    # Typer reads a command's parameters from its signature and annotations.
    run.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    run.__annotations__ = {p.name: p.annotation for p in params}
    run.__name__ = _python(operation.name)
    run.__doc__ = describe(operation, slotted)
    return run


def build(operation: Operation) -> Any:
    """Return an operation as a command."""
    app = typer.Typer(
        add_completion=False,
        rich_markup_mode="rich",
        context_settings={"help_option_names": ["-h", "--help"]},
    )
    app.command(
        operation.name, short_help=escape(operation.summary), deprecated=operation.deprecated
    )(make_command(operation))
    return typer.main.get_command(app)


# ── groups that read the catalog when they are opened ────────────────────────


class Lazy(Mapping[str, Any]):
    """Commands by name, each built the first time it is asked for."""

    def __init__(self, names: list[str], make: Callable[[str], Any]) -> None:
        self.names = names
        self.make = make
        self.made: dict[str, Any] = {}

    def __getitem__(self, name: str) -> Any:
        if name not in self.names:
            raise KeyError(name)
        if name not in self.made:
            self.made[name] = self.make(name)
        return self.made[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self.names)

    def __len__(self) -> int:
        return len(self.names)


def operation_group(name: str, members: list[Operation]) -> Any:
    """Return a group of the API: one command per operation."""
    by_name = {o.name: o for o in members}
    count = f"{len(members)} operation{'' if len(members) == 1 else 's'}"
    some = ", ".join(sorted(by_name, key=len)[:3])
    group = TyperGroup(
        name=name,
        help=f"{count}: {some}{'…' if len(members) > 3 else ''}",
        no_args_is_help=True,
        rich_markup_mode="rich",
        context_settings={"help_option_names": ["-h", "--help"]},
    )
    group.commands = Lazy(sorted(by_name), lambda n: build(by_name[n]))  # type: ignore[assignment]
    return group


def groups_of(key: str) -> Lazy:
    """Return the groups of a product's API."""
    members: dict[str, list[Operation]] = {}
    for operation in operations().of(key):
        members.setdefault(operation.group, []).append(operation)
    return Lazy(sorted(members), lambda n: operation_group(n, members[n]))


def api_app(of: Product) -> typer.Typer:
    """Return `acli-py PRODUCT api`: a group that reads the catalog once it is opened."""

    class ApiGroup(TyperGroup):
        """The product's API, a group per resource."""

        _groups: Lazy | None = None

        @property
        def commands(self) -> Any:
            if ApiGroup._groups is None:
                ApiGroup._groups = groups_of(of.key)
            return ApiGroup._groups

        @commands.setter
        def commands(self, value: Any) -> None:
            pass  # Typer hands over the commands it registered: there are none

    app = typer.Typer(
        cls=ApiGroup,
        no_args_is_help=True,
        rich_markup_mode="rich",
        help=f"Every {of.title} REST operation, as `api GROUP OPERATION`. "
        "Each has --help and --schema.\n\n"
        f"[dim]acli-py find WORDS --product {of.key}      # search them by words[/]",
    )

    @app.callback()
    def group() -> None:
        pass

    group.__doc__ = None
    return app
