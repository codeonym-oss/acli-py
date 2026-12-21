"""Drive the console with Textual's pilot, against the fake products over real HTTP."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from textual.widgets import Button, DataTable, Input, Static, TextArea, Tree

from acli_py.bootstrap import build_api_bus, operations
from acli_py.domain.rest.call import CallError
from acli_py.domain.rest.operation import Param
from acli_py.presentation.cli.products.session import connect_api
from acli_py.presentation.tui.console import Console, hint, typed
from acli_py.presentation.tui.screens import ConfirmScreen
from tests.conftest import run_cli

SIZE = (150, 50)
V2 = "site/wiki/api/v2"


def console(product: str | None = "confluence", *, dry_run: bool = False) -> Console:
    session = connect_api(dry_run)
    session.atlassian.quiet()
    return Console(build_api_bus(session.atlassian), operations(), product=product)


async def until(pilot, ready, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        await pilot.pause(0.02)
        if ready():
            await pilot.pause(0.02)
            return
    raise AssertionError(f"never happened; the state line says {state(pilot.app)!r}")


def state(app) -> str:
    return str(app.query_one("#state", Static).render())


async def fill(app, pilot, **values: str) -> None:
    for key, (param, _) in app.fields.items():
        if param.name in values:
            app.query_one(f"#{key}", Input).value = values[param.name]
    await pilot.pause()


def drive(app, steps) -> None:
    async def run() -> None:
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await steps(pilot)

    asyncio.run(run())


def test_find_an_operation_run_it_and_read_a_row(atlassian):
    atlassian.answers[f"GET {V2}/spaces"] = {"results": [{"id": "7", "key": "DOCS"}]}
    app = console()

    async def steps(pilot):
        await pilot.press("slash")
        await pilot.press(*"get spaces")
        tree = app.query_one("#tree", Tree)
        await until(pilot, lambda: "found" in state(app))
        assert str(tree.root.children[0].label) == "get-spaces"
        await pilot.press("enter", "down", "enter")
        await until(pilot, lambda: app.operation is not None)
        assert app.operation is not None
        assert app.operation.id == "confluence/space/get-spaces"
        await fill(app, pilot, keys="DOCS, OPS")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "1 items" in state(app))
        assert atlassian.requests[-1].query["keys"] == ["DOCS", "OPS"]
        app.query_one("#table", DataTable).focus()
        await pilot.press("enter")
        await until(pilot, lambda: app.query_one("#json", TextArea).text.startswith("{"))
        assert json.loads(app.query_one("#json", TextArea).text)["key"] == "DOCS"

    drive(app, steps)


def test_a_change_asks_first(atlassian):
    atlassian.answers[f"DELETE {V2}/pages/12"] = 204
    app = console()

    async def steps(pilot):
        await app.show_operation(operations().find("confluence/page/delete-page"))
        await fill(app, pilot, id="12")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("n")
        await until(pilot, lambda: "Not sent" in state(app))
        assert atlassian.writes() == []
        app.query_one("#run", Button).press()
        await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await until(pilot, lambda: state(app) == "Done.")
        assert [r.method for r in atlassian.writes()] == ["DELETE"]

    drive(app, steps)


def test_a_dry_run_shows_the_request_and_sends_nothing(atlassian):
    app = console(dry_run=True)

    async def steps(pilot):
        await app.show_operation(operations().find("confluence/page/create-page"))
        await fill(app, pilot, spaceId="7", title="T")
        app.query_one("#body", TextArea).text = '{"status": "draft"}'
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "nothing was sent" in state(app))
        assert "DRY RUN" in state(app)
        plan = json.loads(app.query_one("#json", TextArea).text)
        assert plan["body"] == {"spaceId": "7", "title": "T", "status": "draft"}

    drive(app, steps)
    assert atlassian.requests == []


def test_files_are_sent_from_the_form(atlassian, tmp_path):
    picture = tmp_path / "me.png"
    picture.write_bytes(b"PNG")
    app = console(None)
    atlassian.answers |= {
        "POST site/rest/api/3/project/P/avatar2": {"id": "1"},
        "POST bitbucket/repositories/a/b/src": 204,
    }
    by_name = {o.path: o for o in operations().everything() if o.method == "POST"}

    async def steps(pilot):
        await app.show_operation(by_name["/rest/api/3/project/{projectIdOrKey}/avatar2"])
        await fill(app, pilot, projectIdOrKey="P", File=str(picture))
        await pilot.press("ctrl+r")
        await until(pilot, lambda: state(app) == "Done.")
        assert atlassian.writes()[-1].raw == b"PNG"
        await app.show_operation(by_name["/repositories/{workspace}/{repo_slug}/src"])
        await fill(app, pilot, workspace="a", repo_slug="b", File=f"img/me.png={picture}")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await until(pilot, lambda: len(atlassian.writes()) == 2)
        assert b'name="img/me.png"' in atlassian.writes()[-1].raw

    drive(app, steps)


def test_what_is_wrong_shows_on_the_state_line(atlassian):
    app = console()

    async def steps(pilot):
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "pick an operation" in state(app))
        await app.show_operation(operations().find("confluence/page/get-page-by-id"))
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "needs id" in state(app))
        await fill(app, pilot, id="404")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "answer 404" in state(app))
        await app.show_operation(operations().find("confluence/page/create-page"))
        app.query_one("#body", TextArea).text = "{"
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "not valid JSON" in state(app))

    drive(app, steps)


def test_every_answer_has_a_place(atlassian):
    app = console(None)
    text = "gateway/jira/forms/cloud/cloud-1/issue/D-1/form/f/format/pdf"
    atlassian.answers |= {
        f"GET {V2}/pages/1": {"id": "1", "title": "One"},
        f"GET {text}": b"%PDF",
        "GET bitbucket/repositories/a/b/pullrequests/3/diff": "diff --git",
    }

    async def steps(pilot):
        await app.show_operation(operations().find("confluence/page/get-page-by-id"))
        await fill(app, pilot, id="1")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: state(app) == "Done.")
        assert app.query_one("#table", DataTable).get_row_at(0)[0] == "id"
        await app.show_operation(operations().find("forms/forms-on-issue/get-form-pdf"))
        await fill(app, pilot, issueIdOrKey="D-1", formId="f")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: "A file" in state(app))
        diff = "bitbucket/pull-requests/list-changes-in-pull-request"
        await app.show_operation(operations().find(diff))
        await fill(app, pilot, workspace="a", repo_slug="b", pull_request_id="3")
        await pilot.press("ctrl+r")
        await until(pilot, lambda: app.query_one("#json", TextArea).text == "diff --git")

    drive(app, steps)


def test_every_product_opens_in_the_tree(atlassian):
    app = console(None)

    async def steps(pilot):
        tree = app.query_one("#tree", Tree)
        assert len(tree.root.children) == 15
        trello = next(n for n in tree.root.children if n.data == "trello")
        trello.expand()
        await until(pilot, lambda: bool(trello.children))
        assert "cards" in [str(n.label) for n in trello.children]
        app.query_one("#search", Input).value = "acknowledge alert"
        await until(pilot, lambda: "found" in state(app))
        assert str(tree.root.children[0].label).startswith("ops ")
        app.query_one("#search", Input).value = ""
        await until(pilot, lambda: len(tree.root.children) == 15)

    drive(app, steps)


def test_lists_and_hints():
    assert typed(Param("a", "[string]"), "x, y") == ["x", "y"]
    assert typed(Param("a", "[object]"), '[{"b": 1}]') == [{"b": 1}]
    assert typed(Param("a"), "x, y") == "x, y"
    for wrong in ("[", "x"):
        with pytest.raises(CallError):
            typed(Param("a", "[object]"), wrong)
    assert hint(Param("a", choices=("x", "y"), default="x")) == "x | y  (default: x)"
    assert hint(Param("a", "[integer]")) == "integer, or several with commas"


def test_the_tui_commands_open_the_console(atlassian, monkeypatch):
    opened: list[Console] = []
    monkeypatch.setattr(Console, "run", lambda self: opened.append(self))
    for args in (("tui",), ("tui", "trello"), ("-n", "bitbucket", "tui")):
        result, out = run_cli(*args)
        assert result.exit_code == 0, out
    assert [c.product for c in opened] == [None, "trello", "bitbucket"]
    assert opened[2].bus.site.dry_run
    result, out = run_cli("tui", "nope")
    assert result.exit_code == 1
    assert "no product called" in out
