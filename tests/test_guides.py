"""The guides: every topic is there, and every command in them is one that exists."""

from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING, Any

import pytest
import typer.main

from acli_py.domain.rest.products import BY_KEY
from acli_py.presentation import guides
from acli_py.presentation.cli import app
from acli_py.presentation.cli.products.group import EVERYDAY
from tests.conftest import run_cli

if TYPE_CHECKING:
    from pathlib import Path

ROOT: Any = typer.main.get_command(app)


def ok(*args: str) -> str:
    """Run a command that must succeed, and return what it printed."""
    result, out = run_cli(*args)
    assert result.exit_code == 0, out
    return out


def commands_in(text: str) -> list[str]:
    """Return the command lines of a guide's code blocks, whole ones only."""
    found, open_line = [], ""
    for line in text.splitlines():
        if not line.startswith("    "):
            continue
        open_line += re.sub(r"\s{2,}#.*", "", line.strip()) + " "
        if open_line.endswith("\\ "):
            open_line = open_line[:-2]
        elif open_line.count("'") % 2 == 0:
            found.append(open_line)
            open_line = ""
    parts = [p for line in found for p in re.split(r"\s\|\s", line)]
    return [p.strip() for p in parts if p.startswith("acli-py ")]


def mentions_in(text: str) -> list[str]:
    """Return the commands a guide names in its sentences, with or without their arguments."""
    found = re.findall(r"`(acli-py [^`]+)`", text)
    return [m.replace("\n", " ") for m in found if "…" not in m and "|" not in m]


def existing(line: str, folder: Path) -> str:
    """Make the files a command line reads, so that its options accept them."""
    for name in re.findall(r"[\w-]+\.(?:md|png|json|xml|graphql)", line):
        (folder / name).touch()
    return line


def check(line: str, *, whole: bool = True) -> None:
    """Parse a command line all the way down, running nothing."""
    # Redirections go; `'… > …'` inside quotes stays.
    args = shlex.split(re.sub(r"\s[<>]\s*[\w~/.-]+$", "", line))[1:]
    if "PRODUCT" in args:
        return
    command: Any = ROOT
    context: Any = None
    while hasattr(command, "commands"):
        context = command.make_context(
            command.name, list(args), parent=context, resilient_parsing=True
        )
        args = [*context._protected_args, *context.args]
        if not args:
            return
        if args[0].startswith("@"):  # a saved alias
            return
        assert args[0] in command.commands, f"{line}: no command {args[0]!r}"
        command, args = command.commands[args[0]], args[1:]
    leaves = {"--help", "--schema", "--guide", "--list", "--syntax"} & set(args)
    command.make_context(
        command.name, list(args), parent=context, resilient_parsing=bool(leaves) or not whole
    )


@pytest.mark.parametrize("topic", guides.topics())
def test_every_command_in_a_guide_exists(topic: str, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    text = guides.read(topic)
    assert commands_in(text) or mentions_in(text)
    for line in commands_in(text):
        check(existing(line, tmp_path))
    for line in mentions_in(text):
        check(line, whole=False)


@pytest.mark.parametrize("key", EVERYDAY)
def test_a_products_guide_shows_every_everyday_command(key: str) -> None:
    shown = [line.split() for line in commands_in(guides.read(key))]
    for name in everyday(ROOT.commands[key]):
        words = ["acli-py", key, *name.split()]
        assert any(line[: len(words)] == words for line in shown), " ".join(words)


def everyday(command: Any, path: str = "") -> list[str]:
    """Return the hand-written commands under a product's group."""
    found = []
    for name, sub in command.commands.items():
        if name in ("api", "tui", "shell"):
            continue
        found += everyday(sub, f"{path}{name} ") if hasattr(sub, "commands") else [path + name]
    return found


def test_the_guide_command_prints_plain_markdown_when_piped() -> None:
    assert ok("guide", "agents").startswith("# acli-py for AI agents")
    assert ok("guide").startswith("# acli-py\n")
    assert ok("guide", "skill").startswith("---\nname: acli-py\n")


def test_the_topics_are_listed() -> None:
    assert '"topic": "confluence"' in ok("guide", "--json")


@pytest.mark.parametrize("key", BY_KEY)
def test_every_product_prints_its_own_guide(key: str) -> None:
    assert ok(key, "--guide").strip() == guides.read(key).strip()


def test_an_unknown_topic_names_the_known_ones() -> None:
    result, out = run_cli("guide", "nope")
    assert result.exit_code == 1
    assert "confluence" in out
