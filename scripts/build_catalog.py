"""Rebuild the REST operation catalog from the OpenAPI specs Atlassian publishes.

Every product's operations end up in `src/acli_py/infrastructure/atlassian/catalog/PRODUCT.jsonl`,
one JSON object per line so that a refresh reads well as a diff. `acli-py PRODUCT api …`, the
console and `acli-py find` are all built from these files; nothing is fetched at run time.

    uv run python scripts/build_catalog.py              # download every spec, rewrite the catalog
    uv run python scripts/build_catalog.py --specs DIR  # keep the downloads in DIR, and reuse them

`SOURCES` says where each spec lives and what its paths are relative to. A GET reads and anything
else is a change (asked about, and held back by a dry run), except for the POSTs that only read
(`READING_POSTS`) and the GETs that do change something (`WRITING_GETS`). A POST named `create-…`
goes ahead without asking, except those that may replace something or make many things at once
(`ASKING_CREATES`). `UPLOADS` are the forms a spec only describes in words. Check a new entry with
Atlassian's documentation before adding it to any of them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from acli_py.domain.rest.products import BY_KEY

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "src" / "acli_py" / "infrastructure" / "atlassian" / "catalog"
CLOUD = "https://developer.atlassian.com/cloud"
METHODS = ("get", "post", "put", "patch", "delete")
HELP_LENGTH = 400  # a parameter's help
DESCRIPTION_LENGTH = 900
TEMPLATE_LENGTH = 2500
TEMPLATE_DEPTH = 4
NUMBER = re.compile(r"-?\d+(\.\d+)?")

Json = dict[str, Any]


@dataclass(frozen=True)
class Source:
    """One published spec: the product it belongs to, and the base its paths start from.

    `base` opens with a server the client knows (`{site}`, `{gateway}`, `{bitbucket}`…). With
    `by_summary`, operations are named after their summaries, for specs whose operation ids are
    missing or mechanical.
    """

    product: str
    name: str
    url: str
    base: str
    by_summary: bool = False


SOURCES = (
    Source("jira", "platform", f"{CLOUD}/jira/platform/swagger-v3.v3.json", "{site}"),
    Source("jira", "software", f"{CLOUD}/jira/software/swagger.v3.json", "{site}"),
    Source("jsm", "service-desk", f"{CLOUD}/jira/service-desk/swagger.v3.json", "{site}"),
    Source("ops", "operations", f"{CLOUD}/jira/service-desk-ops/swagger.v3.json",
           "{gateway}/jsm/ops", True),
    Source("assets", "assets", f"{CLOUD}/assets/swagger.v3.json",
           "{gateway}/ex/jira/{cloudId}/jsm/assets/workspace/{workspaceId}/v1"),
    Source("forms", "forms", f"{CLOUD}/forms/swagger.v3.json",
           "{gateway}/jira/forms/cloud/{cloudId}", True),
    Source("automation", "automation", f"{CLOUD}/automation/swagger.v3.json",
           "{gateway}/automation/public/{product}/{cloudid}"),
    Source("confluence", "v2", f"{CLOUD}/confluence/openapi-v2.v3.json", "{site}/wiki/api/v2"),
    Source("confluence", "v1", f"{CLOUD}/confluence/swagger.v3.json", "{site}"),
    Source("bitbucket", "bitbucket", f"{CLOUD}/bitbucket/swagger.v3.json", "{bitbucket}", True),
    Source("trello", "trello", f"{CLOUD}/trello/swagger.v3.json", "{trello}", True),
    Source("compass", "compass", f"{CLOUD}/compass/swagger.v3.json", "{site}/gateway/api"),
    Source("focus", "focus", f"{CLOUD}/focus/swagger.v3.json", "{site}/gateway/api"),
    Source("teams", "teams",
           "https://dac-static.atlassian.com/platform/teams/swagger-public-api-v1.v3.json",
           "{gateway}"),
    Source("statuspage", "statuspage", "https://developer.statuspage.io/", "{statuspage}", True),
    Source("admin", "organization", f"{CLOUD}/admin/organization/swagger.v3.json",
           "{gateway}/admin"),
    Source("admin", "user-management", f"{CLOUD}/admin/user-management/swagger.v3.json",
           "{gateway}", True),
    Source("admin", "api-access", f"{CLOUD}/admin/api-access/swagger.v3.json",
           "{gateway}/admin/api-access/v1"),
    Source("admin", "control", f"{CLOUD}/admin/control/swagger.v3.json", "{gateway}"),
    Source("admin", "dlp", f"{CLOUD}/admin/dlp/swagger.v3.json", "{gateway}/admin/dlp/v1"),
    Source("scim", "user-provisioning", f"{CLOUD}/admin/user-provisioning/swagger.v3.json",
           "{gateway}", True),
)  # fmt: skip

# "product path" of each POST that changes nothing.
READING_POSTS = frozenset(
    f"{product} {path}"
    for product, paths in {
        "jira": """
            /rest/api/3/agents/sessions/search /rest/api/3/app/field/context/configuration/list
            /rest/api/3/changelog/bulkfetch /rest/api/3/comment/list
            /rest/api/3/expression/analyse /rest/api/3/expression/eval
            /rest/api/3/expression/evaluate /rest/api/3/field/{fieldId}/context/mapping
            /rest/api/3/forge/panel/action/bulk/status /rest/api/3/issue/bulkfetch
            /rest/api/3/issue/watching /rest/api/3/issue/{issueIdOrKey}/changelog/list
            /rest/api/3/jql/autocompletedata /rest/api/3/jql/function/computation/search
            /rest/api/3/jql/match /rest/api/3/jql/parse /rest/api/3/jql/pdcleaner
            /rest/api/3/jql/sanitize /rest/api/3/permissions/check
            /rest/api/3/permissions/project /rest/api/3/policies/project/{projectIdOrKey}/validate
            /rest/api/3/priorityscheme/mappings /rest/api/3/search
            /rest/api/3/search/approximate-count /rest/api/3/search/jql
            /rest/api/3/workflow/history/list /rest/api/3/workflows
            /rest/api/3/workflows/create/validation /rest/api/3/workflows/preview
            /rest/api/3/workflows/update/validation /rest/api/3/workflowscheme/read
            /rest/api/3/workflowscheme/update/mappings /rest/api/3/worklog/list
            /rest/atlassian-connect/1/migration/workflow/rule/search
            /rest/internal/api/latest/worklog/bulk""",
        "jsm": """
            /rest/servicedeskapi/request/validate
            /rest/servicedeskapi/servicedesk/{serviceDeskId}/requesttype/permissions/check""",
        "assets": """
            /object/navlist/aql /object/navlist/iql /object/aql /object/aql/totalcount""",
        "automation": """
            /rest/v1/rule/manual/search /rest/v1/template/search /rest/v1/rule/summary""",
        "confluence": """
            /content/convert-ids-to-types /user/access/check-access-by-email
            /users-bulk /wiki/rest/api/content/{id}/permission/check""",
        "bitbucket": """
            /repositories/{workspace}/{repo_slug}/commits
            /repositories/{workspace}/{repo_slug}/commits/{revision}
            /workspaces/{workspace}/codesearch""",
        "compass": "/compass/v1/entitlements",
        "teams": "/public/teams/v1/org/{orgId}/teams/{teamId}/members",
        "admin": """
            /v2/orgs/{orgId}/directories/{directoryId}/users/search
            /v2/orgs/{orgId}/directories/{directoryId}/groups/search
            /v2/orgs/{orgId}/workspaces /v1/orgs/{orgId}/meters/{meterId}/usage/search
            /v1/orgs/{orgId}/meters/{meterId}/limits/search
            /orgs/{orgId}/service-accounts/count /orgs/{orgId}/oauth-clients/count
            /admin/control/v1/orgs/{orgId}/users/auth-policies/bulk-fetch""",
        "scim": "/admin/user-provisioning/v1/org/{orgId}/get-scim-links-for-email",
    }.items()
    for path in paths.split()
)

# "product path" of each GET that does change something.
WRITING_GETS = frozenset(
    (
        "ops /api/{cloudId}/v1/teams/{teamId}/heartbeats/ping",
        "trello /enterprises/{id}/organizations/bulk/{idOrganizations}",
    )
)

# "product path" of each `create-…` POST that may replace what is there, or creates many things.
ASKING_CREATES = frozenset(
    (
        "jira /rest/api/3/issue/bulk",
        "jira /rest/api/3/issue/{issueIdOrKey}/remotelink",
        "jira /rest/api/3/statuses",
        "jira /rest/api/3/workflows/create",
        "confluence /databases/{id}/entries",
        "bitbucket /repositories/{workspace}/{repo_slug}/commit/{commit}/statuses/build",
        "bitbucket /repositories/{workspace}/{repo_slug}/src",
        "trello /boards/{id}/calendarKey/generate",
        "trello /boards/{id}/emailKey/generate",
        "trello /members/{id}/avatar",
        "focus /focus/v1/funds/benefit-item/bulk",
        "focus /focus/v1/funds/cost-item/bulk",
    )
)

# "product path" of each upload whose spec leaves the form out, and its file fields. With none,
# the fields are named by the caller (Bitbucket's are the paths in the repository).
UPLOADS: dict[str, list[Json]] = {
    "bitbucket /repositories/{workspace}/{repo_slug}/downloads": [
        {"name": "files", "type": "file", "required": True}
    ],
    "bitbucket /repositories/{workspace}/{repo_slug}/src": [],
}


# ── reading specs ────────────────────────────────────────────────────────────


def download(source: Source, keep: Path | None) -> Json:
    """Return a spec, from `keep` when it is there already."""
    saved = keep / f"{source.product}-{source.name}.json" if keep else None
    if saved and saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    response = requests.get(source.url, timeout=120)
    response.raise_for_status()
    response.encoding = "utf-8"
    spec = embedded(response.text) if source.product == "statuspage" else response.json()
    if saved:
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(spec), encoding="utf-8")
    return spec


def embedded(page: str) -> Json:
    """Return the spec inside a ReDoc page (Statuspage publishes no separate file)."""
    start = page.index("{", page.index("__redoc_state"))
    return json.JSONDecoder().raw_decode(page[start:])[0]["spec"]["data"]


class Spec:
    """A spec whose `$ref`s are followed."""

    def __init__(self, data: Json) -> None:
        self.data = data

    def follow(self, node: Json) -> Json:
        """Return `node`, or what its `$ref` points at."""
        seen = 0
        while "$ref" in node and seen < 20:
            target: Any = self.data
            for step in node["$ref"].removeprefix("#/").split("/"):
                target = target.get(step.replace("~1", "/").replace("~0", "~"), {})
            node, seen = target, seen + 1
        return node

    def schema(self, node: Json | None) -> Json:
        """Return a schema with its refs followed and its `allOf` parts merged.

        Alternatives (`oneOf`, `anyOf`) are offered together, none of them required.
        """
        found = self.follow(node or {})
        parts = [self.schema(p) for p in found.get("allOf", [])]
        alternatives = [self.schema(p) for p in found.get("oneOf", []) + found.get("anyOf", [])]
        if not parts and not alternatives:
            return found
        merged: Json = {k: v for k, v in found.items() if k not in ("allOf", "oneOf", "anyOf")}
        properties: Json = {}
        required: list[str] = list(found.get("required") or [])
        for part in parts:
            required += part.get("required") or []
        for part in [*parts, *alternatives]:
            properties.update(part.get("properties") or {})
            for key in ("type", "items", "enum", "format", "description"):
                if key in part:
                    merged.setdefault(key, part[key])
        properties.update(found.get("properties") or {})
        if properties:
            merged["properties"] = properties
            merged["type"] = "object"
        if required:
            merged["required"] = required
        return merged


# ── text and names ───────────────────────────────────────────────────────────


def plain(text: str | None, limit: int) -> str:
    """Return a description's Markdown/HTML as short plain text, cut at a sentence."""
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", text or "")
    text = re.sub(r"</?[a-zA-Z][^>\n]*>", "", text)
    text = re.sub(r"\[\s*([^\]]+?)\s*\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*\n\s*", "\n\n", text)
    text = "\n".join(line.strip() for line in text.splitlines()).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind(".\n"), cut.rfind("\n"))
    return cut[: end + 1].strip() if end > limit // 3 else cut.rsplit(" ", 1)[0] + "…"


def kebab(text: str) -> str:
    """Return 'getIssueById' or 'Get an issue (by id)' as 'get-issue-by-id'."""
    text = re.sub(r"\bID(s?)\b", r"Id\1", text)
    for given, wanted in (
        ("OAuth", "Oauth"),
        ("APIs", "Apis"),
        ("Attatch", "Attach"),
        ("'", ""),
        ("’", ""),
    ):
        text = text.replace(given, wanted)
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1-\2", text)
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def summary_name(summary: str) -> str:
    """Return a summary as a name, without its articles."""
    words = kebab(re.sub(r"\(.*?\)", "", summary) or summary).split("-")
    return "-".join(w for w in words if w not in ("a", "an", "the")) or kebab(summary)


def group_name(source: Source, path: str, tags: list[str]) -> str:
    """Return the command group an operation goes under: its first tag, else its resource."""
    if tags:
        tag = tags[0].replace("Public API", "").replace("rest-controller", "")
        return kebab(re.sub(r"\(.*?\)", "", tag)).replace("pullrequest", "pull-request")
    steps = [s for s in path.split("/") if s and not s.startswith("{")]
    if source.product == "jsm":
        steps = steps[2:]  # /rest/servicedeskapi/…
    return kebab(steps[0]) if steps else "general"


def operation_name(source: Source, method: str, path: str, node: Json) -> str:
    """Return an operation's name within its group."""
    given = re.sub(r"^(APIs_|\w+Resource\.)", "", node.get("operationId") or "")
    given = re.sub(r"_(get|post|put|delete)$", "", given)
    summary = (node.get("summary") or "").strip()
    if summary and (source.by_summary or not given):
        return summary_name(summary)
    if given:
        return kebab(given)
    last = [s for s in path.split("/") if s and not s.startswith("{")][-1]
    return kebab(f"{method} {last}")


def unique(taken: dict[tuple[str, str], tuple[str, str]], entry: Json, source: Source) -> str:
    """Return the entry's name, told apart from an earlier one in its group.

    `taken` maps each name used so far to its source and method: what differs is what is added.
    """
    group, name = entry["group"], entry["name"]
    if (group, name) not in taken:
        return name
    other_source, other_method = taken[group, name]
    steps = [s for s in entry["url"].split("/") if s]
    static = [kebab(s) for s in steps if not s.startswith("{")]
    version = next((s for s in reversed(steps) if re.fullmatch(r"v\d+", s)), "")
    endings = [
        source.name if source.name != other_source else "",
        entry["method"].lower() if entry["method"] != other_method else "",
        "" if name.endswith(static[-1]) else static[-1],
        f"by-{kebab(steps[-1])}" if steps[-1].startswith("{") else "",
        version,
        "-".join(static[-2:]),
        *map(str, range(2, 20)),
    ]
    return next(f"{name}-{e}" for e in endings if e and (group, f"{name}-{e}") not in taken)


# ── compiling an operation ───────────────────────────────────────────────────


def type_of(spec: Spec, schema: Json) -> str:
    """Return a schema's type as the CLI knows it: string, integer, number, boolean, object, [t]."""
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if schema.get("format") == "binary":
        return "file"
    if kind == "array":
        inner = type_of(spec, spec.schema(schema.get("items")))
        return f"[{inner}]"
    if kind in ("string", "integer", "number", "boolean"):
        return str(kind)
    return "object" if kind == "object" or schema.get("properties") else "string"


def field(spec: Spec, name: str, node: Json, *, required: bool, text: str | None) -> Json:
    """Return a parameter or body field as the catalog keeps it, leaving out what is default."""
    schema = spec.schema(node)
    kind = type_of(spec, schema)
    inner = spec.schema(schema.get("items")) if kind.startswith("[") else schema
    entry: Json = {"name": name, "type": kind}
    if required:
        entry["required"] = True
    if choices := [str(c) for c in inner.get("enum") or [] if c is not None]:
        entry["choices"] = choices
        if kind in ("integer", "number") and not all(NUMBER.fullmatch(c) for c in choices):
            entry["type"] = "string"  # "top", "bottom" or a number
    default = schema.get("default")
    if default not in (None, "", [], {}) and not isinstance(default, (dict, list)):
        entry["default"] = str(default).lower() if isinstance(default, bool) else str(default)
    if words := plain(text or schema.get("description"), HELP_LENGTH):
        entry["help"] = words
    return entry


def template(spec: Spec, node: Json, depth: int, seen: tuple[int, ...] = ()) -> Any:
    """Return a body's shape: each field's type, or the values it can take."""
    schema = spec.schema(node)
    properties = schema.get("properties") or {}
    kind = type_of(spec, schema)
    if properties:
        if depth == 0 or id(properties) in seen:
            return "object"
        inside = (*seen, id(properties))
        return {
            name: template(spec, child, depth - 1, inside)
            for name, child in properties.items()
            if not spec.follow(child).get("readOnly")
        }
    if kind.startswith("["):
        return [template(spec, schema.get("items") or {}, depth, seen)]
    if choices := schema.get("enum"):
        shown = "|".join(str(c) for c in choices[:12] if c is not None)
        return shown + ("|…" if len(choices) > 12 else "")
    return kind


def body(spec: Spec, node: Json | None) -> Json | None:
    """Return an operation's request body: its content type, fields, and shape."""
    if not node:
        return None
    node = spec.follow(node)
    content: Json = node.get("content") or {}
    if not content:
        return None
    kinds = ("application/json", "multipart/form-data")
    kind = next((k for k in kinds if k in content), next(iter(content)))
    entry: Json = {"type": "*/*" if kind == "*/*" else kind}
    if node.get("required"):
        entry["required"] = True
    schema = spec.schema(content[kind].get("schema"))
    required = set(schema.get("required") or [])
    fields = [
        field(spec, name, child, required=name in required, text=None)
        for name, child in (schema.get("properties") or {}).items()
        if not spec.follow(child).get("readOnly")
    ]
    if kind == "multipart/form-data":
        # A form without fields in the spec, or a part typed as an object of Java's, is the file.
        fields = [{**f, "type": "file"} if "object" in f["type"] else f for f in fields]
        fields = fields or [{"name": "file", "type": "file", "required": True}]
        if any(f["name"] == "file" for f in fields):  # Confluence types the text parts so too
            fields = [f if f["name"] == "file" else {**f, "type": "string"} for f in fields]
    if fields:
        entry["fields"] = fields
    if "json" in kind:
        for depth in range(TEMPLATE_DEPTH, 0, -1):
            shape = template(spec, schema, depth)
            if len(json.dumps(shape)) <= TEMPLATE_LENGTH:
                if isinstance(shape, (dict, list)) and shape:
                    entry["template"] = shape
                break
    return entry


def compile_operation(spec: Spec, source: Source, method: str, path: str, item: Json) -> Json:
    """Return one operation as the catalog keeps it."""
    node = item[method]
    summary = " ".join((node.get("summary") or "").split()).rstrip(".")
    summary = re.sub(r"^Currently being removed\.? ?", "", summary)
    entry: Json = {
        "group": group_name(source, path, node.get("tags") or []),
        "name": operation_name(source, method, path, node),
        "method": method.upper(),
        "url": source.base + path.replace("${", "{"),  # one of Trello's is written ${id}
        "summary": summary or str(node.get("operationId") or f"{method.upper()} {path}"),
    }
    text = plain(node.get("description"), DESCRIPTION_LENGTH)
    if text and text.rstrip(".") != entry["summary"]:
        entry["description"] = text
    if node.get("deprecated") or "Currently being removed" in (node.get("summary") or ""):
        entry["deprecated"] = True
    if node.get("x-experimental") or node.get("x-atlassian-experimental"):
        entry["experimental"] = True
    if method == "post" and f"{source.product} {path}" in READING_POSTS:
        entry["reads"] = True
    if method == "get" and f"{source.product} {path}" in WRITING_GETS:
        entry["reads"] = False
    creates = method == "post" and entry["name"].startswith("create-") and "reads" not in entry
    if creates and f"{source.product} {path}" not in ASKING_CREATES:
        entry["adds"] = True
    found: dict[tuple[str, str], Json] = {}
    uploads: list[Json] = []
    for raw in [*item.get("parameters", []), *node.get("parameters", [])]:
        param = spec.follow(raw)
        name, where = param.get("name", ""), param.get("in", "")
        if where not in ("path", "query", "header") or not name:
            continue
        if where == "header" and name.lower() in ("authorization", "accept", "content-type"):
            continue
        made = field(
            spec, name, param.get("schema") or {}, text=param.get("description"),
            required=where == "path" or bool(param.get("required")),
        )  # fmt: skip
        if where == "query" and made["type"] == "file":
            uploads.append(made)  # Trello lists its uploads as query parameters
            continue
        if where != "query":
            made["in"] = where
        if made["type"].startswith("[") and param.get("explode") is False:
            made["joined"] = True
        found[where, name] = made
    # What the base leaves open is asked for too, when a setting can answer (Automation's product).
    settings = BY_KEY[source.product].settings
    holes = [n for n in re.findall(r"\{(\w+)\}", source.base) if n in settings]
    holes += re.findall(r"\{(\w+)\}", path)
    for name in holes:
        if ("path", name) not in found:
            found["path", name] = {"name": name, "type": "string", "required": True, "in": "path"}
    order = {name: n for n, name in enumerate(holes)}
    in_path = sorted((p for (w, _), p in found.items() if w == "path"),
                     key=lambda p: order.get(p["name"], 99))  # fmt: skip
    params = [p for p in in_path if p["name"] in order]
    params += [p for (w, _), p in found.items() if w != "path"]
    if params:
        entry["params"] = params
    sent = body(spec, node.get("requestBody"))
    uploads += UPLOADS.get(f"{source.product} {path}", []) if method == "post" else []
    if sent is None and (uploads or (method == "post" and f"{source.product} {path}" in UPLOADS)):
        sent = {"type": "multipart/form-data", **({"fields": uploads} if uploads else {})}
    if sent:
        entry["body"] = sent
    return entry


def compile_catalog(specs: dict[Source, Json]) -> dict[str, list[Json]]:
    """Return every product's operations, sorted by group, then name."""
    products: dict[str, list[Json]] = {}
    names: dict[str, dict[tuple[str, str], tuple[str, str]]] = {}
    for source in SOURCES:
        spec = Spec(specs[source])
        taken = names.setdefault(source.product, {})
        for path, item in spec.data["paths"].items():
            for method in METHODS:
                if method not in item:
                    continue
                entry = compile_operation(spec, source, method, path, item)
                wanted, entry["name"] = entry["name"], unique(taken, entry, source)
                if wanted != entry["name"]:
                    print(f"  {source.product} {entry['group']}: {wanted} → {entry['name']}")
                taken[entry["group"], entry["name"]] = (source.name, entry["method"])
                products.setdefault(source.product, []).append(entry)
    for entries in products.values():
        entries.sort(key=lambda e: (e["group"], e["name"]))
    return products


def main(argv: list[str]) -> int:
    """Rebuild the catalog files."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--specs", type=Path, help="keep the downloaded specs here, and reuse them")
    options = parser.parse_args(argv)
    with ThreadPoolExecutor(8) as pool:
        found = pool.map(lambda source: download(source, options.specs), SOURCES)
        specs = dict(zip(SOURCES, found, strict=True))
    products = compile_catalog(specs)
    known = {f"{s.product} {path}" for s in SOURCES for path in specs[s]["paths"]}
    if gone := sorted((READING_POSTS | WRITING_GETS | ASKING_CREATES | set(UPLOADS)) - known):
        print("The lists above name paths no spec has any more:", *gone, sep="\n  ")
        return 1
    CATALOG.mkdir(parents=True, exist_ok=True)
    for product, entries in products.items():
        lines = (json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in entries)
        target = CATALOG / f"{product}.jsonl"
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        groups = len({e["group"] for e in entries})
        size = target.stat().st_size // 1024
        print(f"{product}: {len(entries)} operations in {groups} groups ({size} KiB)")
    print(f"total: {sum(map(len, products.values()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
