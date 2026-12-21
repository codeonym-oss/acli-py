"""Confluence's everyday commands: pages, blog posts, spaces, comments, labels and search."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.markdown import Markdown
from rich.markup import escape

from acli_py.application.queries.read_operation.view import dig
from acli_py.domain import adf
from acli_py.presentation import output
from acli_py.presentation.cli.common import (
    AllOpt,
    DryRunOpt,
    JsonOpt,
    LimitOpt,
    OutputOpt,
    WebOpt,
    YesOpt,
    edit_text,
    fail,
    fmt,
    guarded,
    open_url,
    read_text,
)
from acli_py.presentation.cli.products.session import ApiSession, connect_api, show, show_done

page_app = typer.Typer(help="Read, write and organise pages.", no_args_is_help=True)
blog_app = typer.Typer(help="Read and write blog posts.", no_args_is_help=True)
space_app = typer.Typer(help="Find spaces.", no_args_is_help=True)
comment_app = typer.Typer(help="Read and add page comments.", no_args_is_help=True)
label_app = typer.Typer(help="Label pages.", no_args_is_help=True)
attachment_app = typer.Typer(help="Files on a page.", no_args_is_help=True)

PageArg = Annotated[
    str, typer.Argument(help="Page id, its URL, or its exact title (with --space).")
]
SpaceOpt = Annotated[
    str | None,
    typer.Option("--space", "-s", help="Space key (default: `acli-py config set space`)."),
]
BodyOpt = Annotated[
    str | None, typer.Option("--body", "-b", help="The text, in Markdown ('-' for stdin).")
]
BodyFileOpt = Annotated[
    Path | None, typer.Option("--body-file", "-f", help="Read the text from a Markdown file.")
]
StorageOpt = Annotated[
    bool,
    typer.Option("--storage", help="The text is Confluence storage format (XHTML), not Markdown."),
]
PAGE_COLUMNS = ("id", "title", "status", "spaceId", "Version=version.number",
                "Updated=version.createdAt")  # fmt: skip


def space_id(session: ApiSession, key: str) -> str:
    """Return the id of the space with this key."""
    if key.isdigit():
        return key
    found = session.read("confluence/space/get-spaces", {"keys": [key]}).rows or []
    if not found:
        raise fail(f"No space with key {escape(key)!r} (or you can't see it).")
    return str(found[0]["id"])


def page_id(session: ApiSession, page: str, space: str | None) -> str:
    """Return the id of the page an id, a URL or a title names."""
    if page.isdigit():
        return page
    if "://" in page:
        if match := re.search(r"/pages/(?:edit-v2/)?(\d+)|[?&]pageId=(\d+)", page):
            return match[1] or match[2]
        raise fail("That URL has no page id in it.")
    key = session.setting("space", space, "--space KEY")
    values = {"id": space_id(session, key), "title": page}
    found = session.read("confluence/page/get-pages-in-space", values).rows or []
    if len(found) != 1:
        raise fail(f"{len(found)} pages are called {escape(page)!r} in {escape(key)}.")
    return str(found[0]["id"])


def body_of(text: str, storage: bool) -> dict[str, str]:
    """Return text as the body the API takes: storage format as it is, Markdown as ADF."""
    if storage:
        return {"representation": "storage", "value": text}
    return {"representation": "atlas_doc_format", "value": json.dumps(adf.to_adf(text))}


def markdown_of(content: Any) -> str:
    """Return a page's, post's or comment's body as Markdown."""
    value = dig(content, "body.atlas_doc_format.value")
    return adf.to_text(json.loads(value)) if value else ""


def storage_of(session: ApiSession, page: str) -> str:
    """Return a page's text in Confluence's own storage format."""
    values = {"id": page, "body-format": "storage"}
    return str(
        dig(session.read("confluence/page/get-page-by-id", values).to_json(), "body.storage.value")
        or ""
    )


def web_url(session: ApiSession, content: dict[str, Any]) -> str:
    """Return the page's address in the browser."""
    base = dig(content, "_links.base") or f"{session.atlassian.url}/wiki"
    return f"{base}{dig(content, '_links.webui') or ''}"


def _view(session: ApiSession, content: dict[str, Any], as_json: bool, markdown: bool) -> None:
    text = markdown_of(content)
    if as_json:
        output.print_json({**content, "markdown": text})
        return
    if markdown:
        output.lines([text])
        return
    rows = [
        ("Id", content.get("id")),
        ("Status", content.get("status")),
        ("Space", content.get("spaceId")),
        ("Version", str(dig(content, "version.number") or "")),
        ("Updated", dig(content, "version.createdAt")),
        ("Link", escape(web_url(session, content))),
    ]
    output.console.print(output.details(escape(str(content.get("title") or "")), rows))
    if text:
        output.console.print(Markdown(text))


# ── pages ────────────────────────────────────────────────────────────────────


@page_app.command("list")
@guarded
def page_list(
    space: SpaceOpt = None,
    title: Annotated[
        str | None, typer.Option("--title", "-t", help="Only pages with this exact title.")
    ] = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List pages, the latest changed first; in one space with --space.

    [dim]acli-py confluence page list --space DOCS
    acli-py confluence page list -s DOCS --all --output keys[/]
    """
    session = connect_api()
    key = space or session.config.defaults.get("space")
    values: dict[str, Any] = {"title": title, "sort": "-modified-date"}
    if key:
        values["space-id"] = [space_id(session, key)]
    view = session.read("confluence/page/get-pages", values, limit=limit, all_pages=all_pages)
    show(view, fmt(as_json, chosen=out), PAGE_COLUMNS)


@page_app.command("view")
@guarded
def page_view(
    page: PageArg,
    space: SpaceOpt = None,
    markdown: Annotated[
        bool, typer.Option("--markdown", "-m", help="Print only the text, as Markdown.")
    ] = False,
    web: WebOpt = False,
    as_json: JsonOpt = False,
) -> None:
    """Show a page: its text as Markdown, and where it lives.

    --json adds the text as `markdown` beside the API's own fields.

    [dim]acli-py confluence page view 12345
    acli-py confluence page view "Release notes" --space DOCS --markdown > notes.md[/]
    """
    session = connect_api()
    values = {"id": page_id(session, page, space), "body-format": "atlas_doc_format"}
    content = session.read("confluence/page/get-page-by-id", values).to_json()
    if web:
        open_url(web_url(session, content))
        return
    _view(session, content, as_json, markdown)


@page_app.command("create")
@guarded
def page_create(
    title: Annotated[str, typer.Option("--title", "-t", help="The page's title.")],
    space: SpaceOpt = None,
    body: BodyOpt = None,
    body_file: BodyFileOpt = None,
    parent: Annotated[
        str | None, typer.Option("--parent", help="Id or URL of the page to put it under.")
    ] = None,
    draft: Annotated[bool, typer.Option("--draft", help="Save it as a draft.")] = False,
    storage: StorageOpt = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
    as_json: JsonOpt = False,
) -> None:
    """Create a page from Markdown.

    [dim]acli-py confluence page create -s DOCS -t "Release 1.2" -f notes.md
    git log --oneline | acli-py confluence page create -s DOCS -t Changes --body -[/]
    """
    session = connect_api(dry_run, yes=yes)
    key = session.setting("space", space, "--space KEY")
    fields = {
        "spaceId": space_id(session, key),
        "title": title,
        "status": "draft" if draft else "current",
        "parentId": page_id(session, parent, key) if parent else None,
        "body": body_of(read_text(body, body_file) or "", storage),
    }
    view = session.run("confluence/page/create-page", fields=fields)
    _made(session, view.to_json(), "Created", as_json)


def _made(session: ApiSession, content: Any, done: str, as_json: bool) -> None:
    if not isinstance(content, dict):
        return  # a dry run: its plan is printed already
    if as_json:
        output.print_json(content)
        return
    title, number = escape(str(content.get("title"))), content.get("id")
    output.success(f"{done} [bold]{title}[/] ({number}): {escape(web_url(session, content))}")


@page_app.command("edit")
@guarded
def page_edit(
    page: PageArg,
    space: SpaceOpt = None,
    title: Annotated[str | None, typer.Option("--title", "-t", help="Its new title.")] = None,
    body: BodyOpt = None,
    body_file: BodyFileOpt = None,
    append: Annotated[
        bool, typer.Option("--append", help="Add the text at the end instead of replacing.")
    ] = False,
    editor: Annotated[
        bool, typer.Option("--editor", "-e", help="Edit the text in $EDITOR.")
    ] = False,
    parent: Annotated[
        str | None, typer.Option("--parent", help="Move it under this page (id or URL).")
    ] = None,
    message: Annotated[
        str | None, typer.Option("--message", "-m", help="What changed, for the page's history.")
    ] = None,
    storage: StorageOpt = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
    as_json: JsonOpt = False,
) -> None:
    """Change a page's text, title or place; the version is taken care of.

    --append keeps what is there untouched, macros and all; with --editor, you write what is
    added. Otherwise --editor and a new --body replace the whole text: a page holding macros or
    layouts that Markdown can't say loses them, unless you edit its own format with --storage.

    [dim]acli-py confluence page edit 12345 --body-file notes.md -m "New release"
    acli-py confluence page edit 12345 --append --body "- one more thing"
    acli-py confluence page edit "Old name" -s DOCS --title "New name"[/]
    """
    if append and storage:
        raise fail("--append adds Markdown: it can't go with --storage.")
    session = connect_api(dry_run, yes=yes)
    number = page_id(session, page, space)
    values = {"id": number, "body-format": "atlas_doc_format"}
    now = session.read("confluence/page/get-page-by-id", values).to_json()
    text = read_text(body, body_file)
    if editor:
        if text is None and not append:
            text = storage_of(session, number) if storage else markdown_of(now)
        text = edit_text(text or "", ".xml" if storage else ".md", session.config)
    if text is None and title is None and parent is None:
        raise fail("Nothing to change: pass --title, --body, --body-file, --editor or --parent.")
    # What isn't being replaced goes back exactly as it came.
    kept = dig(now, "body.atlas_doc_format.value") or json.dumps(adf.to_adf(""))
    new_body = {"representation": "atlas_doc_format", "value": kept}
    if text is not None and append:
        document = json.loads(kept)
        document["content"] = [*document.get("content", []), *adf.to_adf(text)["content"]]
        new_body["value"] = json.dumps(document)
    elif text is not None:
        new_body = body_of(text, storage)
    fields = {
        "id": number,
        "status": now.get("status") or "current",
        "title": title or now.get("title"),
        "parentId": page_id(session, parent, space) if parent else None,
        "body": new_body,
        "version": {
            "number": int(dig(now, "version.number") or 0) + 1,
            **({"message": message} if message else {}),
        },
    }
    view = session.run("confluence/page/update-page", {"id": number}, fields=fields)
    _made(session, view.to_json(), "Updated", as_json)


@page_app.command("delete")
@guarded
def page_delete(
    page: PageArg,
    space: SpaceOpt = None,
    purge: Annotated[
        bool, typer.Option("--purge", help="Delete a trashed page for good (space admins).")
    ] = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Move a page to the trash (or, with --purge, out of it for good)."""
    session = connect_api(dry_run, yes=yes)
    number = page_id(session, page, space)
    view = session.run("confluence/page/delete-page", {"id": number, "purge": purge or None})
    show(view, done=f"{'Purged' if purge else 'Trashed'} page {number}")


@page_app.command("children")
@guarded
def page_children(
    page: PageArg,
    space: SpaceOpt = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List what is right under a page: pages, folders, whiteboards…."""
    session = connect_api()
    values = {"id": page_id(session, page, space)}
    view = session.read(
        "confluence/children/get-page-direct-children", values, limit=limit, all_pages=all_pages
    )
    show(view, fmt(as_json, chosen=out), ("id", "title", "type", "status"))


# ── blog posts ───────────────────────────────────────────────────────────────


@blog_app.command("list")
@guarded
def blog_list(
    space: SpaceOpt = None,
    limit: LimitOpt = 30,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List blog posts, newest first."""
    session = connect_api()
    key = space or session.config.defaults.get("space")
    values: dict[str, Any] = {"sort": "-created-date"}
    if key:
        values["space-id"] = [space_id(session, key)]
    name = "confluence/blog-post/get-blog-posts"
    show(session.read(name, values, limit=limit, all_pages=all_pages),
         fmt(as_json, chosen=out), PAGE_COLUMNS)  # fmt: skip


@blog_app.command("view")
@guarded
def blog_view(
    post: Annotated[str, typer.Argument(help="Blog post id.")],
    markdown: Annotated[
        bool, typer.Option("--markdown", "-m", help="Print only the text, as Markdown.")
    ] = False,
    as_json: JsonOpt = False,
) -> None:
    """Show a blog post."""
    session = connect_api()
    values = {"id": post, "body-format": "atlas_doc_format"}
    content = session.read("confluence/blog-post/get-blog-post-by-id", values).to_json()
    _view(session, content, as_json, markdown)


@blog_app.command("create")
@guarded
def blog_create(
    title: Annotated[str, typer.Option("--title", "-t", help="The post's title.")],
    space: SpaceOpt = None,
    body: BodyOpt = None,
    body_file: BodyFileOpt = None,
    draft: Annotated[bool, typer.Option("--draft", help="Save it as a draft.")] = False,
    storage: StorageOpt = False,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
    as_json: JsonOpt = False,
) -> None:
    """Publish a blog post from Markdown."""
    session = connect_api(dry_run, yes=yes)
    fields = {
        "spaceId": space_id(session, session.setting("space", space, "--space KEY")),
        "title": title,
        "status": "draft" if draft else "current",
        "body": body_of(read_text(body, body_file) or "", storage),
    }
    view = session.run("confluence/blog-post/create-blog-post", fields=fields)
    _made(session, view.to_json(), "Published" if not draft else "Drafted", as_json)


# ── spaces and search ────────────────────────────────────────────────────────


@space_app.command("list")
@guarded
def space_list(
    kind: Annotated[
        str | None, typer.Option("--type", "-t", help="global, personal, knowledge_base…")
    ] = None,
    limit: LimitOpt = 50,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """List the spaces you can see."""
    view = connect_api().read(
        "confluence/space/get-spaces", {"type": kind, "status": "current", "sort": "name"},
        limit=limit, all_pages=all_pages,
    )  # fmt: skip
    show(view, fmt(as_json, chosen=out), ("key", "name", "type", "id"))


@space_app.command("view")
@guarded
def space_view(
    key: Annotated[str, typer.Argument(help="Space key or id.")], as_json: JsonOpt = False
) -> None:
    """Show a space."""
    session = connect_api()
    values = {"id": space_id(session, key), "description-format": "plain"}
    show(session.read("confluence/space/get-space-by-id", values), fmt(as_json))


@guarded
def search(
    query: Annotated[str, typer.Argument(help="Words to look for, or a CQL query.")],
    space: SpaceOpt = None,
    kind: Annotated[
        str | None, typer.Option("--type", "-t", help="page, blogpost, comment, attachment…")
    ] = None,
    limit: LimitOpt = 25,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
    out: OutputOpt = None,
) -> None:
    """Search Confluence for words, or with CQL.

    Anything with a CQL operator in it (`type = page AND title ~ "plan"`) runs as it is.

    [dim]acli-py confluence search "release plan" --space DOCS
    acli-py confluence search 'label = runbook AND lastmodified > now("-7d")' --json[/]
    """
    is_cql = re.search(r"\w+\s*(=|!=|~|!~|>|<)|\b(not )?in\s*\(", query, re.IGNORECASE)
    parts = [query if is_cql else f"text ~ {quoted(query)}"]
    if space:
        parts.append(f"space = {quoted(space)}")
    if kind:
        parts.append(f"type = {quoted(kind)}")
    if len(parts) > 1 and is_cql:
        # Conditions go before an ORDER BY, not after it.
        found = re.search(r"\border\s+by\b.*$", query, re.IGNORECASE)
        order = found[0] if found else ""
        parts[0] = f"({query[: found.start()] if found else query})"
        cql = " AND ".join(parts) + (f" {order}" if order else "")
    else:
        cql = " AND ".join(parts)
    view = connect_api().read(
        "confluence/search/search-by-cql", {"cql": cql}, limit=limit, all_pages=all_pages
    )
    columns = ("Id=content.id", "Title=title", "Type=content.type",
               "Space=resultGlobalContainer.title", "Updated=friendlyLastModified")  # fmt: skip
    chosen = fmt(as_json, chosen=out)
    if chosen is output.Format.keys:
        output.lines(str(i) for r in view.rows or [] if (i := dig(r, "content.id")))
        return
    show(view, chosen, columns)


def quoted(text: str) -> str:
    """Return text as a CQL string."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ── comments, labels, attachments ────────────────────────────────────────────


@comment_app.command("list")
@guarded
def comment_list(
    page: PageArg,
    space: SpaceOpt = None,
    limit: LimitOpt = 25,
    all_pages: AllOpt = False,
    as_json: JsonOpt = False,
) -> None:
    """Show a page's comments."""
    session = connect_api()
    values = {"id": page_id(session, page, space), "body-format": "atlas_doc_format"}
    view = session.read("confluence/comment/get-page-footer-comments", values,
                        limit=limit, all_pages=all_pages)  # fmt: skip
    found = [{**c, "markdown": markdown_of(c)} for c in view.rows or []]
    if as_json:
        output.print_json(found)
        return
    for comment in found:
        about = f"{comment.get('id')} · {dig(comment, 'version.createdAt') or ''}"
        output.console.print(f"[bold cyan]{escape(about)}[/]")
        output.console.print(Markdown(comment["markdown"]))
    if not found:
        output.info("No comments.")


@comment_app.command("add")
@guarded
def comment_add(
    page: PageArg,
    body: BodyOpt = None,
    body_file: BodyFileOpt = None,
    reply_to: Annotated[
        str | None, typer.Option("--reply-to", help="Answer this comment id.")
    ] = None,
    space: SpaceOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Comment on a page, in Markdown."""
    text = read_text(body, body_file)
    if not text or not text.strip():
        raise fail("The comment is empty: pass --body or --body-file.")
    session = connect_api(dry_run, yes=yes)
    target = (
        {"parentCommentId": reply_to} if reply_to else {"pageId": page_id(session, page, space)}
    )
    view = session.run(
        "confluence/comment/create-footer-comment", fields={**target, "body": body_of(text, False)}
    )
    if isinstance(view.to_json(), dict):
        output.success(f"Commented ({view.to_json().get('id')})")


@label_app.command("list")
@guarded
def label_list(page: PageArg, space: SpaceOpt = None, as_json: JsonOpt = False) -> None:
    """List a page's labels."""
    session = connect_api()
    values = {"id": page_id(session, page, space)}
    view = session.read("confluence/label/get-page-labels", values, all_pages=True)
    show(view, fmt(as_json), ("name", "prefix", "id"), empty="No labels.")


@label_app.command("add")
@guarded
def label_add(
    page: PageArg,
    labels: Annotated[list[str], typer.Argument(help="Labels to add.")],
    space: SpaceOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Label a page."""
    session = connect_api(dry_run, yes=yes)
    number = page_id(session, page, space)
    made = [{"prefix": "global", "name": name} for name in labels]
    view = session.run("confluence/content-labels/add-labels-to-content", {"id": number}, body=made)
    show_done(view, f"Labelled {number}: {escape(', '.join(labels))}")


@label_app.command("remove")
@guarded
def label_remove(
    page: PageArg,
    label: Annotated[str, typer.Argument(help="The label to take off.")],
    space: SpaceOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Take a label off a page."""
    session = connect_api(dry_run, yes=yes)
    number = page_id(session, page, space)
    # The query form also takes labels with a slash in them.
    name = "confluence/content-labels/remove-label-from-content-using-query-parameter"
    show(session.run(name, {"id": number, "name": label}), done=f"Took {escape(label)} off")


@attachment_app.command("list")
@guarded
def attachment_list(
    page: PageArg, space: SpaceOpt = None, as_json: JsonOpt = False, out: OutputOpt = None
) -> None:
    """List the files on a page."""
    session = connect_api()
    values = {"id": page_id(session, page, space)}
    view = session.read("confluence/attachment/get-page-attachments", values, all_pages=True)
    columns = ("id", "title", "mediaType", "fileSize", "Version=version.number")
    show(view, fmt(as_json, chosen=out), columns, empty="No attachments.")


@attachment_app.command("upload")
@guarded
def attachment_upload(
    page: PageArg,
    files: Annotated[
        list[Path], typer.Argument(help="Files to send.", exists=True, dir_okay=False)
    ],
    comment: Annotated[str | None, typer.Option("--comment", help="A note on them.")] = None,
    space: SpaceOpt = None,
    dry_run: DryRunOpt = False,
    yes: YesOpt = False,
) -> None:
    """Put files on a page; one with the same name gets a new version."""
    session = connect_api(dry_run, yes=yes)
    number = page_id(session, page, space)
    for file in files:
        view = session.run(
            "confluence/content-attachments/create-or-update-attachments", {"id": number},
            fields={"minorEdit": "true", "comment": comment}, files=[("file", str(file))],
        )  # fmt: skip
        show_done(view, f"Uploaded {escape(file.name)}")


@attachment_app.command("download")
@guarded
def attachment_download(
    page: PageArg,
    attachment: Annotated[str, typer.Argument(help="Attachment id (att123) or file name.")],
    to: Annotated[
        Path | None, typer.Option("--to", "-o", help="Where to save it (default: its name).")
    ] = None,
    space: SpaceOpt = None,
) -> None:
    """Save a file from a page."""
    session = connect_api()
    number = page_id(session, page, space)
    view = session.read(
        "confluence/attachment/get-page-attachments", {"id": number}, all_pages=True
    )
    match = [a for a in view.rows or [] if attachment in (a.get("id"), a.get("title"))]
    if not match:
        raise fail(f"No attachment {escape(attachment)!r} on page {number}.")
    # The name comes from the site: only its last part says where to write.
    target = to or Path(Path(str(match[0]["title"])).name)
    if to is None and target.exists():
        raise fail(f"{escape(str(target))} is there already: pass --to.")
    values = {"id": number, "attachmentId": match[0]["id"]}
    show(session.read("confluence/content-attachments/download-attachment", values, save_to=target))
