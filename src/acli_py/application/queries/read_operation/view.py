from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acli_py.domain import adf
from acli_py.domain.rest.answers import Answer, items

# The fields that say what a thing is, in the order they read best. A list shows those it has.
TELLING = (
    "key",
    "id",
    "accountId",
    "uuid",
    "name",
    "title",
    "displayName",
    "summary",
    "fields.summary",
    "description",
    "email",
    "emailAddress",
    "type",
    "kind",
    "status",
    "fields.status",
    "state",
    "priority",
    "createdAt",
    "created",
    "created_on",
    "updated_on",
    "updatedAt",
)
MOST_COLUMNS = 7
LONGEST_CELL = 80


@dataclass(frozen=True)
class AnswerView:
    """Any answer, ready to show: a list as rows, one thing as fields, text as it is.

    `more` says that the limit left items out.
    """

    answer: Answer
    more: bool = False

    def to_json(self) -> Any:
        """Return the answer's data untouched."""
        return self.answer.data

    @property
    def rows(self) -> list[Any] | None:
        """Return the items of a list, or None when the answer is one thing."""
        return items(self.answer.data)

    def columns(self) -> list[str]:
        """Return the fields worth a column, as dotted paths: the telling ones the rows have."""
        rows = [r for r in self.rows or [] if isinstance(r, Mapping)][:50]
        found = [name for name in TELLING if any(cell(r, name) for r in rows)]
        if "summary" in found and "fields.summary" in found:
            found.remove("fields.summary")
        if not found and rows:
            found = [k for k in rows[0] if any(cell(r, k) for r in rows)]
        return found[:MOST_COLUMNS]

    def details(self) -> list[tuple[str, str]]:
        """Return one thing's fields as label and text, without the empty ones and the links."""
        data = self.answer.data
        if not isinstance(data, Mapping):
            return []
        pairs = [(k, text(v, limit=2000)) for k, v in data.items() if k not in ("_links", "self")]
        return [(k, v) for k, v in pairs if v]


def dig(row: Any, path: str) -> Any:
    """Follow a dotted path (`fields.status.name`) into an item; None when it isn't there."""
    if isinstance(row, Mapping) and path in row:
        return row[path]
    for step in path.split("."):
        if isinstance(row, Mapping):
            row = row.get(step)
        elif isinstance(row, list) and step.isdigit() and int(step) < len(row):
            row = row[int(step)]
        else:
            return None
    return row


def cell(row: Any, path: str) -> str:
    """Return a field of an item as one short line."""
    return " ".join(text(dig(row, path), limit=LONGEST_CELL).split())


def text(value: Any, *, limit: int) -> str:
    """Return any JSON value as text a person can read: things by name, rich text as Markdown."""
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Mapping):
        if adf.is_adf(value):
            shown = adf.to_text(dict(value))
        else:
            named = next(
                (value[k] for k in ("displayName", "display_name", "full_name", "name", "title",
                                    "value", "key", "raw", "id") if value.get(k)), None,
            )  # fmt: skip
            shown = (
                text(named, limit=limit)
                if named
                else ", ".join(f"{k}: {t}" for k, v in value.items() if (t := text(v, limit=limit)))
            )
    elif isinstance(value, list):
        shown = ", ".join(t for v in value if (t := text(v, limit=limit)))
    else:
        shown = str(value)
    return shown if len(shown) <= limit else shown[: limit - 1] + "…"
