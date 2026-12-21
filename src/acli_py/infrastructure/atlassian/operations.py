"""`CatalogFiles`: the operations in `catalog/*.jsonl`, built by `scripts/build_catalog.py`."""

from __future__ import annotations

import json
import re
from functools import cache
from importlib.resources import files

from acli_py.domain.rest.operation import Operation
from acli_py.domain.rest.products import PRODUCTS


@cache
def load(product: str) -> tuple[Operation, ...]:
    """Return a product's operations, read once."""
    path = files("acli_py.infrastructure.atlassian") / "catalog" / f"{product}.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    return tuple(Operation.from_json(product, json.loads(line)) for line in lines)


class CatalogFiles:
    """The `Operations` port, over the files shipped with the package."""

    def of(self, product: str) -> tuple[Operation, ...]:
        """Return a product's operations."""
        return load(product)

    def everything(self) -> tuple[Operation, ...]:
        """Return every product's operations."""
        return tuple(o for p in PRODUCTS for o in load(p.key))

    def find(self, wanted: str) -> Operation:
        """Return the operation called `product/group/name`."""
        product = wanted.partition("/")[0]
        if any(p.key == product for p in PRODUCTS):
            for operation in load(product):
                if operation.id == wanted:
                    return operation
        raise LookupError(f"no operation called {wanted!r}")

    def match(self, product: str, method: str, url: str) -> Operation | None:
        """Return the operation a method and URL stand for; a literal path beats a hole."""
        found = [
            o
            for o in load(product)
            if o.method == method.upper() and re.fullmatch(_pattern(o.url), url)
        ]
        return min(found, key=lambda o: len(o.path_params), default=None)


def _pattern(url: str) -> str:
    server, brace, path = url.partition("}")
    parts = re.split(r"\{\w+\}", path)
    return re.escape(server + brace) + "[^/]+".join(re.escape(p) for p in parts)
