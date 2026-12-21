"""One operation of a REST API: what it is called, what it takes, whether it changes anything."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


@dataclass(frozen=True)
class Param:
    """A parameter of an operation, or a field of its body.

    `type` is string, integer, number, boolean, object or file; `[string]` is a list of them.
    `where` is path, query, header or body. A `joined` list is sent as one comma-separated value.
    """

    name: str
    type: str = "string"
    where: str = "query"
    required: bool = False
    choices: tuple[str, ...] = ()
    default: str = ""
    help: str = ""
    joined: bool = False

    @property
    def many(self) -> bool:
        """Return whether it takes several values."""
        return self.type.startswith("[")

    @property
    def item_type(self) -> str:
        """Return the type of one value."""
        return self.type.strip("[]")

    @classmethod
    def from_json(cls, data: dict[str, Any], where: str = "query") -> Param:
        """Build from the catalog's form."""
        return cls(
            data["name"],
            data.get("type", "string"),
            data.get("in", where),
            data.get("required", False),
            tuple(data.get("choices", ())),
            data.get("default", ""),
            data.get("help", ""),
            data.get("joined", False),
        )

    def to_json(self) -> dict[str, Any]:
        """Return it for `--schema`, without what is not set."""
        shown = {
            "name": self.name,
            "type": self.type,
            "in": self.where,
            "required": self.required,
            "choices": list(self.choices),
            "default": self.default,
            "help": self.help,
        }
        return {k: v for k, v in shown.items() if v not in ("", [], False)}


@dataclass(frozen=True)
class Body:
    """What an operation is sent: its content type, its top-level fields, and its whole shape."""

    type: str
    required: bool = False
    fields: tuple[Param, ...] = ()
    is_list: bool = False
    template: Any = field(default=None, compare=False)

    @property
    def is_json(self) -> bool:
        """Return whether it is JSON."""
        return "json" in self.type

    @property
    def is_form(self) -> bool:
        """Return whether it is a form with files."""
        return self.type.startswith("multipart/")

    @property
    def files(self) -> tuple[Param, ...]:
        """Return the fields that are files."""
        return tuple(f for f in self.fields if f.item_type == "file")


@dataclass(frozen=True)
class Operation:
    """One REST operation, run as `acli-py PRODUCT api GROUP NAME`."""

    product: str
    group: str
    name: str
    method: str
    url: str
    summary: str = ""
    description: str = field(default="", compare=False)
    params: tuple[Param, ...] = ()
    body: Body | None = None
    reads: bool = False
    deprecated: bool = False
    experimental: bool = False

    @property
    def id(self) -> str:
        """Return what names it across products: 'confluence/page/create-page'."""
        return f"{self.product}/{self.group}/{self.name}"

    @property
    def command(self) -> str:
        """Return the command line that runs it, without its arguments."""
        return f"acli-py {self.product} api {self.group} {self.name}"

    @property
    def path(self) -> str:
        """Return its URL without the server: '/rest/api/3/issue/{issueIdOrKey}'."""
        return self.url.partition("}")[2]

    @property
    def path_params(self) -> tuple[Param, ...]:
        """Return the parameters in its path."""
        return tuple(p for p in self.params if p.where == "path")

    @property
    def destructive(self) -> bool:
        """Return whether what it does can't be undone."""
        return self.method == "DELETE" and not self.reads

    @property
    def adds(self) -> bool:
        """Return whether it only creates something, changing nothing that is there."""
        return self.method == "POST" and self.name.startswith("create-")

    @classmethod
    def from_json(cls, product: str, data: dict[str, Any]) -> Operation:
        """Build from a line of the catalog."""
        body = data.get("body")
        return cls(
            product=product,
            group=data["group"],
            name=data["name"],
            method=data["method"],
            url=data["url"],
            summary=data.get("summary", ""),
            description=data.get("description", ""),
            params=tuple(Param.from_json(p) for p in data.get("params", ())),
            body=Body(
                body["type"],
                body.get("required", False),
                tuple(Param.from_json(f, "body") for f in body.get("fields", ())),
                body.get("list", False),
                body.get("template"),
            )
            if body
            else None,
            reads=data.get("reads", data["method"] in SAFE_METHODS),
            deprecated=data.get("deprecated", False),
            experimental=data.get("experimental", False),
        )

    def to_json(self) -> dict[str, Any]:
        """Return everything about it, for `--schema` and agents."""
        shown: dict[str, Any] = {
            "command": self.command,
            "method": self.method,
            "path": self.path,
            "summary": self.summary,
            "description": self.description,
            "changesData": not self.reads,
            "deprecated": self.deprecated,
            "experimental": self.experimental,
            "parameters": [p.to_json() for p in self.params],
        }
        if self.body:
            shown["body"] = {
                "contentType": self.body.type,
                "required": self.body.required,
                "fields": [f.to_json() for f in self.body.fields],
                "shape": self.body.template,
            }
        return shown
