"""Finding operations by words, as `acli-py find` does."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from acli_py.domain.rest.operation import Operation

SAME = {
    "remove": "delete",
    "destroy": "delete",
    "edit": "update",
    "change": "update",
    "modify": "update",
    "new": "create",
    "make": "create",
    "list": "get",
    "show": "get",
    "view": "get",
    "fetch": "get",
    "read": "get",
    "ticket": "issue",
    "pr": "pull request",
    "wiki": "confluence",
    "ack": "acknowledge",
}
IGNORED = {"a", "an", "the", "of", "in", "on", "to", "for", "with", "all", "my", "and", "by"}


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def words(text: str) -> list[str]:
    """Return the words that matter in a text, singular, with synonyms made one."""
    found: list[str] = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        parts = str(SAME.get(_stem(word), word)).split()
        found.extend(_stem(part) for part in parts if part not in IGNORED)
    return found


def score(operation: Operation, wanted: list[str]) -> float:
    """Return how well an operation answers the words; 0 when one is nowhere in it."""
    name = words(f"{operation.name} {operation.summary}")
    around = words(f"{operation.product} {operation.group} {operation.path}")
    text = operation.description.lower()
    total = 0.0
    for word in wanted:
        if word in name:
            total += 10
        elif word in around:
            total += 6
        elif any(w.startswith(word) for w in name):
            total += 4
        elif word in text:
            total += 1
        else:
            return 0.0
    # Among equals, the plainest name first, and nothing on its way out.
    total -= 0.4 * len(set(words(operation.name)) - set(wanted))
    if operation.deprecated:
        total -= 5
    return max(total, 0.1)


def search(operations: Iterable[Operation], query: str) -> list[Operation]:
    """Return the operations that match every word of `query`, best first."""
    wanted = words(query)
    if not wanted:
        return []
    scored = [(score(o, wanted), o) for o in operations]
    found = [(s, o) for s, o in scored if s > 0]
    found.sort(key=lambda pair: (-pair[0], pair[1].id))
    return [o for _, o in found]
