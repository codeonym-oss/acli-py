"""The guides `acli-py guide` prints: Markdown files here, one per topic.

They are written for reading in a terminal and for AI agents' context alike: short, with
commands that run as they are. `skill` is a ready-made agent skill file.
"""

from __future__ import annotations

from importlib.resources import files

from acli_py.domain.rest.products import PRODUCTS

GENERAL = {
    "start": "What acli-py is, logging in, and finding the right command",
    "agents": "Rules for AI agents and scripts: JSON, exit codes, safety",
    "api": "Calling any REST operation: parameters, bodies, files, paging",
    "skill": "An agent skill file: save it where your agent reads skills",
}


def topics() -> dict[str, str]:
    """Return every topic and what it is about."""
    return {**GENERAL, **{p.key: f"{p.title}: {p.about}" for p in PRODUCTS}}


def read(topic: str) -> str:
    """Return a guide's Markdown; raises `ValueError` naming the topics."""
    name = topic.strip().lower()
    if name not in topics():
        raise ValueError(f"no guide called {topic!r}: choose one of {', '.join(topics())}")
    text = (files("acli_py.presentation.guides") / f"{name}.md").read_text(encoding="utf-8")
    return text.rstrip()
