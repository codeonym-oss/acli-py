"""Assets' everyday commands: finding objects, and what they can be."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.markup import escape

from acli_py.application.queries.read_operation.view import dig
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    fmt,
    guarded,
)
from acli_py.presentation.cli.products.session import connect_api, show

object_app = typer.Typer(help="Assets objects.", no_args_is_help=True)
schema_app = typer.Typer(help="Object schemas and their types.", no_args_is_help=True)


@object_app.command("search")
@guarded
def object_search(
    aql: Annotated[str, typer.Argument(help="AQL, e.g. 'objectType = Laptop'.")],
    limit: LimitOpt = 25,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Find objects with AQL.

    [dim]acli-py assets object search 'objectType = Laptop AND Owner = "Bob"' --json[/]
    """
    view = connect_api().read(
        "assets/object/objects-by-aql", fields={"qlQuery": aql}, limit=limit, all_pages=all_pages
    )
    columns = ("Key=objectKey", "Name=label", "Type=objectType.name", "id", "Updated=updated")
    show(view, fmt(as_json, chosen=out), columns, empty="No objects.")


@object_app.command("view")
@guarded
def object_view(
    number: Annotated[str, typer.Argument(help="Object id.")], as_json: JsonOpt = False
) -> None:
    """Show an object and its attributes."""
    data = connect_api().read("assets/object/object-find", {"id": number}).to_json()
    if as_json:
        output.print_json(data)
        return
    rows = [("Type", escape(str(dig(data, "objectType.name") or "")))]
    for attribute in data.get("attributes") or []:
        name = dig(attribute, "objectTypeAttribute.name") or attribute.get("objectTypeAttributeId")
        values = [str(v.get("displayValue") or v.get("value") or "")
                  for v in attribute.get("objectAttributeValues") or []]  # fmt: skip
        rows.append((escape(str(name)), escape(", ".join(filter(None, values)))))
    title = f"{data.get('objectKey')} {data.get('label')}"
    output.console.print(output.details(escape(title), rows))


@schema_app.command("list")
@guarded
def schema_list(as_json: JsonOpt = False, out: OutputOpt = None) -> None:
    """List object schemas."""
    view = connect_api().read(
        "assets/objectschema/schema-list", {"includeCounts": True}, all_pages=True
    )
    columns = ("id", "Key=objectSchemaKey", "Name=name", "Objects=objectCount",
               "Types=objectTypeCount")  # fmt: skip
    show(view, fmt(as_json, chosen=out), columns)


@schema_app.command("types")
@guarded
def schema_types(
    schema: Annotated[str, typer.Argument(help="Schema id.")],
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List a schema's object types."""
    name = "assets/objectschema/schema-find-all-object-types-flat"
    view = connect_api().read(name, {"id": schema, "includeObjectCounts": True})
    show(view, fmt(as_json, chosen=out), ("id", "Name=name", "Objects=objectCount"))
