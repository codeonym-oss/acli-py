"""Trello's everyday commands: boards, lists and cards."""

from __future__ import annotations

import re
from typing import Annotated, Any

import typer
from rich.markdown import Markdown
from rich.markup import escape

from acli_py.application.queries.read_operation.view import AnswerView
from acli_py.domain.rest.answers import Answer
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    DryRunOpt,
    JsonOpt,
    OutputOpt,
    YesOpt,
    fail,
    fmt,
    guarded,
    read_text,
)
from acli_py.presentation.cli.products.session import ApiSession, connect_api, show

board_app = typer.Typer(help="Boards.", no_args_is_help=True)
list_app = typer.Typer(help="A board's lists.", no_args_is_help=True)
card_app = typer.Typer(help="Cards.", no_args_is_help=True)

BoardOpt = Annotated[
    str | None,
    typer.Option("--board", "-b", help="Board id or URL (default: `config set trello-board`)."),
]
CardArg = Annotated[str, typer.Argument(help="Card id, short link or URL.")]
CARD_COLUMNS = ("Card=shortLink", "Name=name", "Due=due", "Labels=labels", "Link=shortUrl")


def ref(text: str) -> str:
    """Return the id in a board's or card's URL, or the id itself."""
    match = re.search(r"trello\.com/[bc]/([^/?#]+)", text)
    return match[1] if match else text


def board_of(session: ApiSession, board: str | None) -> str:
    """Return the board a command works on."""
    return ref(session.setting("trello-board", board, "--board ID"))


def list_named(session: ApiSession, name: str, board: str | None) -> str:
    """Return the id of a list, given it or its name on the board."""
    if re.fullmatch(r"[0-9a-f]{24}", name):
        return name
    number = board_of(session, board)
    lists = session.read("trello/boards/get-lists-on-board", {"id": number}).rows or []
    found = [x for x in lists if x["name"].lower() == name.lower()]
    if len(found) != 1:
        names = ", ".join(escape(x["name"]) for x in lists)
        raise fail(f"{len(found)} lists are called {escape(name)!r}. The board has: {names}.")
    return str(found[0]["id"])


@board_app.command("list")
@guarded
def boards(
    closed: Annotated[bool, typer.Option("--closed", help="Closed boards instead.")] = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List your boards."""
    values = {"id": "me", "filter": "closed" if closed else "open"}
    view = connect_api().read("trello/members/get-boards-that-member-belongs-to", values)
    show(view, fmt(as_json, chosen=out), ("id", "Name=name", "Link=shortUrl"))


@board_app.command("view")
@guarded
def board_view(
    board: Annotated[str | None, typer.Argument(help="Board id or URL.")] = None,
    as_json: JsonOpt = False,
) -> None:
    """Show a board: its lists, and the cards on each."""
    session = connect_api()
    number = board_of(session, board)
    values = {"id": number, "cards": "open"}
    lists = session.read("trello/boards/get-lists-on-board", values).rows or []
    if as_json:
        output.print_json(lists)
        return
    for each in lists:
        cards = each.get("cards") or []
        output.console.print(f"[bold]{escape(each['name'])}[/] [dim]({len(cards)})[/]")
        for card in cards:
            output.console.print(f"  [cyan]{card['shortLink']}[/] {escape(card['name'])}")


@list_app.command("list")
@guarded
def lists_(board: BoardOpt = None, as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List a board's lists."""
    session = connect_api()
    view = session.read("trello/boards/get-lists-on-board", {"id": board_of(session, board)})
    show(view, fmt(as_json, chosen=out), ("id", "Name=name"))


@list_app.command("create")
@guarded
def list_create(
    name: Annotated[str, typer.Argument(help="Its name.")],
    board: BoardOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Add a list to a board."""
    session = connect_api(dry_run, yes=yes)
    # Only the board's long id is taken here.
    found = session.read("trello/boards/get-board", {"id": board_of(session, board)}).to_json()
    view = session.run("trello/lists/create-new-list", {"name": name, "idBoard": found["id"]})
    if not view.answer.planned:
        output.success(f"Created {escape(name)} ({view.to_json()['id']})")


@card_app.command("list")
@guarded
def cards(
    board: BoardOpt = None,
    in_list: Annotated[
        str | None, typer.Option("--list", "-l", help="Only this list, by name or id.")
    ] = None,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List the open cards of a board, or of one list."""
    session = connect_api()
    if in_list:
        values = {"id": list_named(session, in_list, board)}
        view = session.read("trello/lists/get-cards-in-list", values)
    else:
        view = session.read("trello/boards/get-cards-on-board", {"id": board_of(session, board)})
    show(view, fmt(as_json, chosen=out), CARD_COLUMNS, empty="No cards.")


@card_app.command("view")
@guarded
def card_view(card: CardArg, as_json: JsonOpt = False) -> None:
    """Show a card."""
    values = {"id": ref(card), "list": True, "members": True}
    data = connect_api().read("trello/cards/get-card", values).to_json()
    if as_json:
        output.print_json(data)
        return
    rows = [
        ("List", escape(str((data.get("list") or {}).get("name") or ""))),
        ("Members", [escape(m["fullName"]) for m in data.get("members") or []]),
        ("Labels", [escape(x["name"] or x["color"] or "") for x in data.get("labels") or []]),
        ("Due", data.get("due")),
        ("Link", data.get("shortUrl")),
    ]
    output.console.print(output.details(escape(data["name"]), rows))
    if data.get("desc"):
        output.console.print(Markdown(data["desc"]))


@card_app.command("create")
@guarded
def card_create(
    name: Annotated[str, typer.Argument(help="Its name.")],
    in_list: Annotated[str, typer.Option("--list", "-l", help="The list, by name or id.")],
    board: BoardOpt = None,
    desc: Annotated[
        str | None, typer.Option("--desc", "-d", help="Description, in Markdown ('-': stdin).")
    ] = None,
    due: Annotated[str | None, typer.Option("--due", help="YYYY-MM-DD, or a full time.")] = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Add a card.

    [dim]acli-py trello card create "Fix login" --list Doing --due 2027-01-15[/]
    """
    session = connect_api(dry_run, yes=yes)
    values = {
        "name": name,
        "idList": list_named(session, in_list, board),
        "desc": read_text(desc, None),
        "due": due,
    }
    view = session.run("trello/cards/create-new-card", values)
    if not view.answer.planned:
        output.success(f"Created {escape(name)}: {view.to_json().get('shortUrl')}")


def _update(card: str, values: dict[str, Any], done: str, dry_run: bool, yes: bool) -> None:
    session = connect_api(dry_run, yes=yes)
    show_done(session.run("trello/cards/update-card", {"id": ref(card), **values}), done)


def show_done(view: AnswerView, done: str) -> None:
    """Say that a change is made, unless it was only planned."""
    if not view.answer.planned:
        output.success(done)


@card_app.command("edit")
@guarded
def card_edit(
    card: CardArg,
    name: Annotated[str | None, typer.Option("--name", help="Its new name.")] = None,
    desc: Annotated[
        str | None, typer.Option("--desc", "-d", help="Its new description ('-': stdin).")
    ] = None,
    due: Annotated[
        str | None, typer.Option("--due", help="Its new due date; 'none' takes it off.")
    ] = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Change a card's name, description or due date."""
    if due and due.lower() == "none":
        due = "null"  # what Trello takes for no date
    values = {"name": name, "desc": read_text(desc, None), "due": due}
    if all(v is None for v in values.values()):
        raise fail("Nothing to change: pass --name, --desc or --due.")
    _update(card, values, f"Updated {escape(card)}", dry_run, yes)


@card_app.command("move")
@guarded
def card_move(
    card: CardArg,
    to: Annotated[str, typer.Option("--to", "-t", help="The list, by name or id.")],
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Move a card to another list of its board."""
    session = connect_api(dry_run, yes=yes)
    now = session.read("trello/cards/get-card", {"id": ref(card)}).to_json()
    values = {"id": ref(card), "idList": list_named(session, to, now["idBoard"])}
    done = f"Moved {escape(now['name'])} to {escape(to)}"
    show_done(session.run("trello/cards/update-card", values), done)


@card_app.command("archive")
@guarded
def card_archive(card: CardArg, dry_run: DryRunOpt = False, yes: YesOpt = False) -> None:
    """Archive a card."""
    _update(card, {"closed": True}, f"Archived {escape(card)}", dry_run, yes)


@card_app.command("comment")
@guarded
def card_comment(
    card: CardArg,
    text: Annotated[str, typer.Argument(help="The comment ('-' for stdin).")],
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Comment on a card."""
    body = read_text(text, None)
    if not body or not body.strip():
        raise fail("The comment is empty.")
    session = connect_api(dry_run, yes=yes)
    view = session.run("trello/cards/add-new-comment-to-card", {"id": ref(card), "text": body})
    show_done(view, f"Commented on {escape(card)}")


@guarded
def search(
    query: Annotated[str, typer.Argument(help="Words, or Trello operators: @me due:week.")],
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Search your cards.

    [dim]acli-py trello search '@me due:week is:open'[/]
    """
    values = {"query": query, "modelTypes": "cards", "cards_limit": 50}
    found = connect_api().read("trello/search/search-trello", values).to_json()
    view = AnswerView(Answer(found.get("cards") or []))
    show(view, fmt(as_json, chosen=out), CARD_COLUMNS, empty="No cards.")
