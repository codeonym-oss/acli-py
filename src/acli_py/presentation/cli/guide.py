"""`acli-py guide`: how to work with acli-py, for people and AI agents."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.markdown import Markdown

from acli_py.presentation import guides, output
from acli_py.presentation.cli.common import JsonOpt, guarded


@guarded
def guide(
    topic: Annotated[
        str | None, typer.Argument(help="start, agents, api, skill, or a product.")
    ] = None,
    topics: Annotated[bool, typer.Option("--list", help="List the topics.")] = False,
    as_json: JsonOpt = False,
) -> None:
    """Print a guide: how to log in, find commands, and use each product.

    Rendered on a terminal, plain Markdown when piped. AI agents: read `agents` first, then the
    guide of the product at hand.

    [dim]acli-py guide agents
    acli-py guide confluence
    acli-py guide skill > ~/.claude/skills/acli-py/SKILL.md[/]
    """
    if topics or as_json:
        rows = [{"topic": name, "about": about} for name, about in guides.topics().items()]
        columns = [output.col("Topic", "topic", style="cyan"), output.col("About", "about")]
        output.emit(rows, columns, output.pick_format(as_json))
        return
    text = guides.read(topic or "start")
    if output.console.is_terminal and topic != "skill":
        output.console.print(Markdown(text))
    else:
        output.lines([text])
