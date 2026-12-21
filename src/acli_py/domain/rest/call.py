"""A call: an operation with the values it is sent, checked and ready to go."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from acli_py.domain.rest.operation import Operation, Param

HOLE = re.compile(r"\{(\w+)\}")
SHOWN_QUERY = 200


class CallError(ValueError):
    """The values given don't make a call: one is missing, or is of the wrong type."""


@dataclass(frozen=True)
class Call:
    """One request: an operation, what fills its path, its query, headers, body and files.

    `files` are form fields with the path of the file to send in each; for an operation taking
    raw bytes the field is ''. `form` are the text fields beside them, a list sent field by field.
    """

    operation: Operation
    path: Mapping[str, str] = field(default_factory=dict)
    query: Mapping[str, Any] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any = None
    files: Sequence[tuple[str, str]] = ()
    form: Mapping[str, Any] = field(default_factory=dict)

    def page(self, values: Mapping[str, Any]) -> Call:
        """Return the call for another page: `values` go in the query, or where it takes them."""
        in_query = {p.name for p in self.operation.params if p.where == "query"}
        fields = {f.name for f in self.operation.body.fields} if self.operation.body else set()
        in_body = {k: v for k, v in values.items() if k in fields - in_query}
        rest = {k: v for k, v in values.items() if k not in in_body}
        body = {**(self.body or {}), **in_body} if in_body else self.body
        return replace(self, query={**self.query, **rest}, body=body)

    def asked(self) -> dict[str, Any]:
        """Return the query and body values together, as paging reads them."""
        return {**(self.body if isinstance(self.body, dict) else {}), **self.query}

    def accepts(self) -> frozenset[str]:
        """Return the names of the query parameters and body fields the operation takes."""
        fields = self.operation.body.fields if self.operation.body else ()
        return frozenset(p.name for p in (*self.operation.params, *fields) if p.where != "path")

    def first_page(self) -> int:
        """Return the number the first page goes by: most APIs count from 1, some from 0."""
        return 0 if any(p.name == "page" and p.default == "0" for p in self.operation.params) else 1

    def shown_query(self) -> str:
        """Return the query for questions, as '?groupId=g1&accountId=u1', cut when it is long."""
        pairs = [
            f"{name}={each}"
            for name, value in self.query.items()
            for each in (value if isinstance(value, list) else [value])
        ]
        text = " ".join("&".join(pairs).split())
        text = text[: SHOWN_QUERY - 1] + "…" if len(text) > SHOWN_QUERY else text
        return f"?{text}" if text else ""

    def shown_url(self) -> str:
        """Return the path as far as it is known, for questions and logs: '/issue/DEMO-1'."""
        return HOLE.sub(
            lambda hole: self.path.get(hole[1], hole[0]), self.operation.path or self.operation.url
        )


def fill(url: str, values: Mapping[str, str]) -> str:
    """Return a URL with its holes filled, each value escaped so it stays one path segment."""

    def value(hole: re.Match[str]) -> str:
        if hole[1] not in values:
            raise CallError(f"{hole[1]} is missing")
        given = str(values[hole[1]])
        if given in ("", ".", ".."):
            raise CallError(f"{hole[1]} can't be {given!r}")
        return quote(given, safe=":@,~+")

    return HOLE.sub(value, url)


def convert(param: Param, value: Any) -> Any:
    """Return a value as its parameter's type, from text when it was typed."""
    if param.many and isinstance(value, (list, tuple)):
        return [_one(param, v) for v in value]
    return _one(param, value)


def _one(param: Param, value: Any) -> Any:
    if not isinstance(value, str):
        return value
    kind = param.item_type
    try:
        if kind == "integer":
            return int(value)
        if kind == "number":
            return float(value)
        if kind == "object":
            return json.loads(value)
    except ValueError:
        wanted = {"object": "JSON"}.get(kind, f"an {kind}" if kind == "integer" else f"a {kind}")
        raise CallError(f"{param.name} takes {wanted}, not {value!r}") from None
    if kind == "boolean":
        if value.lower() not in ("true", "false"):
            raise CallError(f"{param.name} takes true or false, not {value!r}")
        return value.lower() == "true"
    return value


def sent(value: Any) -> Any:
    """Return a value as a query or header carries it: true, not True."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return value


def set_at(target: dict[str, Any], name: str, value: Any) -> None:
    """Set a field of a body by its dotted name: `body.value` is `{"body": {"value": …}}`."""
    *parents, last = name.split(".")
    for step in parents:
        inner = target.setdefault(step, {})
        if not isinstance(inner, dict):
            raise CallError(f"{name}: {step} is a value already, so nothing can go inside it")
        target = inner
    if not last or "" in parents:
        raise CallError(f"{name!r} is not a field name")
    target[last] = value


def assignments(pairs: Sequence[str]) -> list[tuple[str, Any]]:
    """Return `name=text` and `name:=JSON` pairs as names and values."""
    found: list[tuple[str, Any]] = []
    for pair in pairs:
        name, equals, value = pair.partition("=")
        if not equals or not name.strip(":"):
            raise CallError(f"{pair!r} is not NAME=VALUE (or NAME:=JSON)")
        if name.endswith(":"):
            try:
                found.append((name[:-1], json.loads(value)))
            except ValueError as error:
                raise CallError(f"{name[:-1]}: not valid JSON: {error}") from None
        else:
            found.append((name, value))
    return found


def build_call(
    operation: Operation,
    values: Mapping[str, Any],
    *,
    fields: Mapping[str, Any] | None = None,
    body: Any = None,
    files: Sequence[tuple[str, str]] = (),
    supplied: Sequence[str] = (),
) -> Call:
    """Return the call, checked: `values` are its parameters by name, None meaning not given.

    The body is `body` with `fields` (dotted names) set in it, None being JSON's null. A required
    parameter with a default is sent as that when it isn't given. `supplied` are the parameters
    someone else fills in later (the cloud id), so their absence is fine.
    """
    if unknown := set(values) - {p.name for p in operation.params}:
        raise CallError(f"{operation.id} has no parameter {', '.join(sorted(unknown))}")
    path: dict[str, str] = {}
    query: dict[str, Any] = {}
    headers: dict[str, str] = {}
    missing: list[str] = []
    for param in operation.params:
        value = values.get(param.name)
        if value is None and param.required and param.default:
            value = param.default
        if value is None or value in ((), []):
            if param.required and param.name not in supplied:
                missing.append(param.name)
            continue
        value = convert(param, value)
        if param.where == "path":
            path[param.name] = str(sent(value))
        elif param.where == "header":
            headers[param.name] = str(sent(value))
        elif param.many or isinstance(value, (list, tuple)):
            each = value if isinstance(value, list) else [value]
            query[param.name] = (
                ",".join(str(sent(v)) for v in each) if param.joined else [sent(v) for v in each]
            )
        else:
            query[param.name] = sent(value)
    if missing:
        raise CallError(f"{operation.id} needs {', '.join(missing)}")
    fields = fields or {}
    if operation.body and operation.body.is_form:
        given = {**(body or {}), **fields}
        form = {
            k: [str(sent(each)) for each in v] if isinstance(v, (list, tuple)) else str(sent(v))
            for k, v in given.items()
            if v is not None  # a form can't say null
        }
        sending = {name for name, _ in files}
        if need := [f.name for f in operation.body.files if f.required and f.name not in sending]:
            raise CallError(f"{operation.id} needs a file: --file {need[0]}=PATH")
        return Call(operation, path, query, headers, files=tuple(files), form=form)
    if fields:
        if body is not None and not isinstance(body, dict):
            raise CallError("fields can only be set in a body that is a JSON object")
        body = json.loads(json.dumps(body)) if body else {}
        known = {f.name: f for f in operation.body.fields} if operation.body else {}
        for name, value in fields.items():
            set_at(body, name, convert(known[name], value) if name in known else value)
    if operation.body and operation.body.required and body is None and not files:
        names = ", ".join(f.name for f in operation.body.fields if f.required)
        raise CallError(
            f"{operation.id} needs a body" + (f" with {names}" if names else "") + ": see --schema"
        )
    return Call(operation, path, query, headers, body, tuple(files))
