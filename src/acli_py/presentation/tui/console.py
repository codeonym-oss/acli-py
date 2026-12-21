"""`acli-py tui`: every product's operations, to browse, fill in, run and read, full screen.

The tree is the catalog (product → resource → operation) and `/` searches it by words. Picking
an operation opens its form; running it goes over the bus, so a change asks first and lands in
the audit log like any command's, and in a dry run it is only shown.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from rich.markup import escape
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Input,
    Label,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
    Tree,
)

from acli_py.application.changes import Declined
from acli_py.application.commands.run_operation.command import RunOperation
from acli_py.application.errors import SiteError
from acli_py.application.queries.complete_call.query import CompleteCall
from acli_py.application.queries.find_operations.query import FindOperations
from acli_py.application.queries.read_operation.query import ReadOperation
from acli_py.application.queries.read_operation.view import AnswerView, cell
from acli_py.domain.rest.call import Call, CallError, build_call
from acli_py.domain.rest.operation import Operation, Param
from acli_py.domain.rest.products import PRODUCTS, product
from acli_py.presentation.cli.products.operations import files_from
from acli_py.presentation.tui.app import AskInModal

if TYPE_CHECKING:
    from acli_py.application.bus import Bus
    from acli_py.application.ports import Operations

ERRORS = (SiteError, ValueError, LookupError, OSError)
ROWS = 100  # how many items a list is read to
FOUND = 60  # operations a search lists


def hint(param: Param, *, optional: str = "") -> str:
    """Return what an empty field shows: its type, what it can be, its default."""
    if param.choices and len(param.choices) <= 8:
        text = " | ".join(param.choices)
    else:
        kind = {"object": "JSON", "string": "text"}.get(param.item_type, param.item_type)
        text = f"{kind}, or several with commas" if param.many else kind
    default = f"default: {param.default}" if param.default else optional
    return f"{text}  ({default})" if default else text


def typed(param: Param, value: str) -> Any:
    """Return a field's text as its parameter takes it: a list from JSON, or between commas."""
    if not param.many:
        return value
    if value.lstrip().startswith("["):
        try:
            return json.loads(value)
        except ValueError as error:
            raise CallError(f"{param.name}: not valid JSON: {error}") from None
    if param.item_type == "object":
        raise CallError(f"{param.name} takes a JSON list: [{{…}}]")
    return [v.strip() for v in value.split(",") if v.strip()]


class Console(App[None]):
    """The console."""

    TITLE = "acli-py"
    CSS = """
    #left { width: 44; }
    #search { height: 3; }
    #tree { height: 1fr; border: round $panel; }
    #tree:focus { border: round $accent; }
    #form { height: 1fr; border: round $panel; padding: 0 1; }
    #form:focus-within { border: round $accent; }
    #form Input { height: 3; }
    #form Label.field { color: $text-muted; }
    #form Label.section { text-style: bold; padding-top: 1; }
    #form TextArea { height: 8; }
    #form Button { margin: 1 0; }
    #answer { height: 1fr; border: round $panel; }
    #answer DataTable, #answer TextArea { height: 1fr; }
    #state { height: 1; padding: 0 1; color: $text-muted; }
    """
    BINDINGS = [
        Binding("slash", "search", "Search"),
        Binding("ctrl+r", "run", "Run", priority=True),
        Binding("ctrl+t", "tree", "Operations", priority=True),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, bus: Bus, catalog: Operations, *, product: str | None = None) -> None:
        super().__init__()
        self.bus = bus
        self.catalog = catalog
        self.product = product
        self.operation: Operation | None = None
        self.fields: dict[str, tuple[Param, str]] = {}
        self.rows: list[Any] = []
        bus.confirm.confirmer = AskInModal(self)

    # ── layout ───────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        """Lay out the tree, the form and the answer."""
        with Horizontal():
            with Vertical(id="left"):
                yield Input(placeholder="Search operations: create page…", id="search")
                yield Tree("Atlassian", id="tree")
            with Vertical():
                yield VerticalScroll(Static(self._welcome()), id="form")
                with TabbedContent(id="answer"):
                    with TabPane("Table", id="as-table"):
                        yield DataTable(id="table", cursor_type="row", zebra_stripes=True)
                    with TabPane("JSON", id="as-json"):
                        yield TextArea("", id="json", language="json", read_only=True)
        yield Static(id="state")
        yield Footer()

    def _welcome(self) -> str:
        return (
            "[bold]Pick an operation[/] in the tree, or press [bold]/[/] to search.\n\n"
            "Fill its form and press [bold]Ctrl+R[/] to run it. Reading is always safe; "
            "anything that changes data asks first."
        )

    def on_mount(self) -> None:
        """Fill the tree."""
        self.sub_title = product(self.product).title if self.product else "every product"
        self._say("Dry run: changes are only shown." if self.bus.site.dry_run else "Ready.")
        self._browse()
        self.query_one("#tree", Tree).focus()

    def _say(self, text: str, *, bad: bool = False) -> None:
        mark = "[yellow]DRY RUN[/] · " if self.bus.site.dry_run else ""
        shown = f"[red]{escape(text)}[/]" if bad else escape(text)
        self.query_one("#state", Static).update(f"{mark}{shown}")

    # ── the tree ─────────────────────────────────────────────────────────────

    def _browse(self) -> None:
        """Show the products; what is inside one is added when it is opened."""
        tree: Tree[Any] = self.query_one("#tree", Tree)
        tree.clear()
        tree.show_root = False
        for each in PRODUCTS:
            if self.product in (None, each.key):
                node = tree.root.add(each.title, data=each.key)
                if self.product:
                    self._fill(node)
                    node.expand()
        tree.root.expand()

    def _fill(self, node: Any) -> None:
        groups: dict[str, Any] = {}
        for operation in self.catalog.of(node.data):
            if operation.group not in groups:
                groups[operation.group] = node.add(operation.group)
            groups[operation.group].add_leaf(self._label(operation), data=operation)

    def _label(self, operation: Operation) -> Text:
        style = "" if operation.reads else "red" if operation.destructive else "yellow"
        return Text(operation.name, style=style)

    @on(Tree.NodeExpanded, "#tree")
    def _open(self, event: Tree.NodeExpanded[Any]) -> None:
        if isinstance(event.node.data, str) and not event.node.children:
            self._fill(event.node)

    @on(Tree.NodeSelected, "#tree")
    async def _pick(self, event: Tree.NodeSelected[Any]) -> None:
        if isinstance(event.node.data, Operation):
            await self.show_operation(event.node.data)

    def action_search(self) -> None:
        """Go to the search field."""
        self.query_one("#search", Input).focus()

    def action_tree(self) -> None:
        """Go to the tree."""
        self.query_one("#tree", Tree).focus()

    @on(Input.Changed, "#search")
    def _searched(self, event: Input.Changed) -> None:
        if event.value.strip():
            self._search(event.value)
        else:
            self._browse()

    @on(Input.Submitted, "#search")
    def _to_results(self) -> None:
        self.action_tree()

    @work(exclusive=True, group="search")
    async def _search(self, text: str) -> None:
        found = await self.bus.send(FindOperations(text, self.product, FOUND))
        if self.query_one("#search", Input).value != text:
            return
        tree: Tree[Any] = self.query_one("#tree", Tree)
        tree.clear()
        for operation in found:
            label = self._label(operation)
            if not self.product:
                label = Text(f"{operation.product} ", style="dim").append_text(label)
            tree.root.add_leaf(label, data=operation)
        tree.root.expand()
        self._say(f"{len(found)} operations found." if found else "No operation matches.")

    # ── the form ─────────────────────────────────────────────────────────────

    async def show_operation(self, operation: Operation) -> None:
        """Open an operation's form."""
        self.operation = operation
        self.fields = {}
        form = self.query_one("#form", VerticalScroll)
        await form.remove_children()
        await form.mount_all(self._form(operation))
        form.scroll_home(animate=False)
        inputs = form.query(Input)
        (inputs.first() if inputs else form.query_one("#run", Button)).focus()
        self._say(operation.command)

    def _form(self, operation: Operation) -> list[Any]:
        of = product(operation.product)
        notes = [
            f"[bold]{escape(operation.summary or operation.name)}[/]",
            f"[dim]{operation.method} {escape(operation.path)}[/]",
        ]
        if operation.deprecated:
            notes.append("[yellow]Deprecated: Atlassian is removing it.[/]")
        if operation.description:
            notes.append(escape(operation.description))
        made: list[Any] = [Static("\n".join(notes))]
        params = [p for p in operation.params if p.name not in of.found]
        needed = [p for p in params if p.must_be_given or p.where == "path"]
        for param in needed:
            filled = of.settings.get(param.name)
            made += self._field(param, "value", f"else your {filled} setting" if filled else "")
        body = operation.body
        if body and body.fields:
            made.append(Label("Body", classes="section"))
            for field in sorted(body.fields, key=lambda f: not f.required):
                made += self._field(field, "file" if field.item_type == "file" else "body")
        if body and not body.files and (body.is_file or (body.is_form and not body.fields)):
            made += self._field(Param("File", "file", "body"), "file")
        if (body and not body.is_form) or (body is None and not operation.reads):
            title = "Body as JSON (the fields above go into it)"
            made.append(Label(title, classes="section"))
            made.append(TextArea("", id="body", language="json"))
            if body and body.template is not None:
                shape = json.dumps(body.template, indent=2)
                made.append(Static(Text(f"Its shape:\n{shape}", style="dim")))
        made.append(Button("Run  (Ctrl+R)", id="run", variant="primary"))
        if others := [p for p in params if p not in needed]:
            made.append(Label("Optional", classes="section"))
            for param in others:
                made += self._field(param, "value")
        return made

    def _field(self, param: Param, kind: str, optional: str = "") -> list[Any]:
        key = f"field-{len(self.fields)}"
        self.fields[key] = (param, kind)
        mark = " [red]*[/]" if param.must_be_given else ""
        about = f"  [dim]{escape(' '.join(param.help.split())[:160])}[/]" if param.help else ""
        placeholder = "path of a file" if kind == "file" else hint(param, optional=optional)
        if kind == "file" and self.operation and self.operation.body:
            body = self.operation.body
            if body.is_form and not body.files:
                placeholder = "NAME=path of a file"
        return [
            Label(f"[bold]{escape(param.name)}[/]{mark}{about}", classes="field"),
            Input(placeholder=placeholder, id=key),
        ]

    def call(self) -> Call:
        """Return the call the form describes; raises `CallError` saying what is wrong."""
        operation = self.operation
        if operation is None:
            raise CallError("pick an operation first")
        given: dict[str, dict[str, Any]] = {"value": {}, "body": {}}
        files: list[str] = []
        for key, (param, kind) in self.fields.items():
            if text := self.query_one(f"#{key}", Input).value.strip():
                if kind == "file":
                    named = operation.body and param in operation.body.files
                    files.append(f"{param.name}={text}" if named else text)
                else:
                    given[kind][param.name] = typed(param, text)
        body = None
        if areas := self.query("#body"):
            text = areas.first(TextArea).text.strip()
            try:
                body = json.loads(text) if text else None
            except ValueError as error:
                raise CallError(f"the body is not valid JSON: {error}") from None
        of = product(operation.product)
        return build_call(
            operation, given["value"], fields=given["body"], body=body,
            files=files_from(operation, files), supplied=(*of.settings, *of.found),
        )  # fmt: skip

    # ── running ──────────────────────────────────────────────────────────────

    @on(Button.Pressed, "#run")
    def _pressed(self) -> None:
        self.action_run()

    def action_run(self) -> None:
        """Run the operation in the form."""
        self._run_call()

    @work(exclusive=True, group="run")
    async def _run_call(self) -> None:
        try:
            call = await self.bus.send(CompleteCall(self.call()))
            self._say(f"{call.operation.method} {call.shown_url()} …")
            if call.operation.reads:
                view = await self.bus.send(ReadOperation(call, ROWS))
            else:
                view = AnswerView(await self.bus.send(RunOperation(call)))
        except Declined:
            self._say("Not sent.")
            return
        except ERRORS as error:
            self._say(str(error), bad=True)
            return
        self.show_answer(call, view)

    def show_answer(self, call: Call, view: AnswerView) -> None:
        """Show an answer as a table and as JSON."""
        answer = view.answer
        table = self.query_one("#table", DataTable)
        table.clear(columns=True)
        self.rows = []
        if answer.planned:
            plan = {"method": call.operation.method, "url": call.shown_url(),
                    "query": dict(call.query), "body": call.body or dict(call.form)}  # fmt: skip
            self._answer_text(json.dumps(plan, indent=2, ensure_ascii=False))
            self._say(f"Would send {call.operation.method} {call.shown_url()}: nothing was sent.")
            return
        if answer.content is not None:
            self._answer_text("")
            self._say(f"A file ({answer.type}, {len(answer.content)} bytes): "
                      f"{call.operation.command} … --out-file PATH saves it.")  # fmt: skip
            return
        data = view.to_json()
        if isinstance(data, str):
            self._answer_text(data)
            self._say("Done.")
            return
        self._answer_text(json.dumps(data, indent=2, ensure_ascii=False), table=True)
        if view.rows is not None:
            columns = view.columns()
            table.add_columns(*(columns or ["value"]))
            self.rows = view.rows
            for row in view.rows:
                cells = [cell(row, c) for c in columns] if columns else [str(row)]
                table.add_row(*(Text(c) for c in cells))
            more = f" (the first {ROWS})" if view.more else ""
            self._say(f"{len(view.rows)} items{more}. Enter shows one as JSON.")
            return
        table.add_columns("field", "value")
        for name, value in view.details():
            table.add_row(name, Text(value.partition("\n")[0][:200]))
        self._say("Done.")

    def _answer_text(self, text: str, *, table: bool = False) -> None:
        self.query_one("#json", TextArea).text = text
        self.query_one("#answer", TabbedContent).active = "as-table" if table else "as-json"

    @on(DataTable.RowSelected, "#table")
    def _show_row(self, event: DataTable.RowSelected) -> None:
        if event.cursor_row < len(self.rows):
            row = self.rows[event.cursor_row]
            self._answer_text(json.dumps(row, indent=2, ensure_ascii=False))
