"""Every product but Jira, end to end: the commands, what they send, and with whose key."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

import pytest
import typer.main

from acli_py.bootstrap import Config, operations
from acli_py.domain.rest.products import BY_KEY
from acli_py.presentation.cli import products
from acli_py.presentation.cli.products.operations import build
from tests.conftest import run_cli
from tests.fake_atlassian import pages


def ok(*args: str, input: str | None = None) -> str:
    result, out = run_cli(*args, input=input)
    assert result.exit_code == 0, out
    return out


def refused(*args: str) -> str:
    """Run a command that fails before changing anything."""
    result, out = run_cli(*args)
    assert result.exit_code in (1, 2), out
    assert "Traceback" not in out
    return out


def basic(user: str, token: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()


V2 = "site/wiki/api/v2"
DOC = {"type": "doc", "version": 1, "content": [
    {"type": "paragraph", "content": [{"type": "text", "text": "Hello"}]}]}  # fmt: skip
PAGE = {
    "id": "12", "title": "Notes", "status": "current", "spaceId": "7", "version": {"number": 4},
    "body": {"atlas_doc_format": {"value": json.dumps(DOC)}},
    "_links": {"webui": "/spaces/DOCS/pages/12"},
}  # fmt: skip
REPO = "bitbucket/repositories/acme/api"


# ── who signs what ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("command", "server", "signed"),
    [
        (["api", "GET", "myself"], "site", basic("ann@example.com", "site-token")),
        (["confluence", "api", "space", "get-spaces"], "site",
         basic("ann@example.com", "site-token")),
        (["ops", "api", "schedules", "list-schedules"], "gateway",
         basic("ann@example.com", "site-token")),
        (["api", "GET", "user", "-P", "bitbucket"], "bitbucket",
         basic("ann@example.com", "bitbucket-token")),
        (["api", "GET", "members/me", "-P", "trello"], "trello",
         'OAuth oauth_consumer_key="trello-key", oauth_token="trello-token"'),
        (["api", "GET", "pages", "-P", "statuspage"], "statuspage", "OAuth statuspage-token"),
        (["admin", "org", "list"], "gateway", "Bearer admin-token"),
    ],
)  # fmt: skip
def test_each_server_gets_its_own_key(atlassian, command, server, signed):
    run_cli(*command)  # nothing is laid out: only what was sent matters
    last = atlassian.requests[-1]
    assert (last.server, last.headers["Authorization"]) == (server, signed)


def test_a_product_with_its_own_key_says_how_to_log_in(atlassian, monkeypatch):
    monkeypatch.delenv("ACLI_PY_BITBUCKET_TOKEN")
    out = refused("bitbucket", "repo", "list", "-w", "acme")
    assert "auth login --product bitbucket" in out
    assert atlassian.requests == []


# ── generated commands ───────────────────────────────────────────────────────


def test_every_operation_builds_as_a_command():
    for operation in operations().everything():
        command = build(operation)
        assert command.name == operation.name
        names = [name for p in command.params for name in p.opts]
        assert len(names) == len(set(names)), operation.id


def test_a_generated_command_sends_what_it_is_given(atlassian):
    atlassian.answers[f"POST {V2}/pages"] = {"id": "1", "title": "T"}
    out = ok(
        "confluence", "api", "page", "create-page", "--space-id", "7", "--title", "T",
        "--field", "body.value=<p>Hi</p>", "--private", "--json",
    )  # fmt: skip
    assert json.loads(out)["id"] == "1"
    (sent,) = atlassian.writes()
    assert sent.query == {"private": ["true"]}
    assert sent.body == {"spaceId": "7", "title": "T", "body": {"value": "<p>Hi</p>"}}


def test_a_change_is_refused_without_a_terminal_and_a_dry_run_sends_nothing(atlassian):
    command = ("confluence", "api", "page", "delete-page", "12")
    refused(*command)
    assert "DELETE" in ok(*command, "--dry-run")
    assert "DELETE" in ok("--dry-run", *command)
    assert atlassian.writes() == []
    atlassian.answers[f"DELETE {V2}/pages/12"] = 204
    ok(*command, "--yes")
    assert "/wiki/api/v2/pages/12" in ok("log")


def test_a_get_that_writes_is_held_back_too(atlassian):
    writing = next(o for o in operations().of("ops") if o.method == "GET" and not o.reads)
    arguments = ["x" for p in writing.path_params if p.name != "cloudId"]
    needed = [a for p in writing.params if p.where == "query" and p.required
              for a in (f"--{p.name}", "x")]  # fmt: skip
    ok("ops", "api", writing.group, writing.name, *arguments, *needed, "--dry-run")
    assert [r.path for r in atlassian.requests] == ["/_edge/tenant_info"]


def test_limit_and_all_follow_the_pages(atlassian):
    link = {"next": "/wiki/api/v2/spaces?cursor=b"}
    first = {"results": [{"id": "1", "key": "A"}, {"id": "2", "key": "B"}], "_links": link}
    last = {"results": [{"id": "3", "key": "C"}], "_links": {}}
    command = ("confluence", "api", "space", "get-spaces")
    atlassian.answers[f"GET {V2}/spaces"] = pages(first, last)
    assert [s["id"] for s in json.loads(ok(*command, "--all", "--json"))] == ["1", "2", "3"]
    assert atlassian.requests[-1].query["cursor"] == ["b"]
    atlassian.answers[f"GET {V2}/spaces"] = first
    assert ok(*command, "--limit", "1", "--output", "keys").splitlines()[0] == "A"
    assert "There may be more" in ok(*command)


def test_the_answer_is_saved_shown_or_refused_as_a_file(atlassian, tmp_path):
    atlassian.answers["GET gateway/jira/forms/cloud/cloud-1/issue/D-1/form/f/format/pdf"] = b"%PDF"
    command = ("forms", "api", "forms-on-issue", "get-form-pdf", "D-1", "f")
    ok(*command, "--out-file", str(tmp_path / "form.pdf"))
    assert (tmp_path / "form.pdf").read_bytes() == b"%PDF"


def test_the_schema_needs_no_login():
    shape = json.loads(ok("trello", "api", "cards", "create-new-card", "--schema"))
    assert shape["method"] == "POST"
    assert "idList" in [p["name"] for p in shape["parameters"] if p.get("required")]


def test_failures_say_what_the_api_said(atlassian):
    assert "answer 404" in refused("confluence", "page", "view", "404")
    atlassian.answers[f"GET {V2}/pages/5"] = 403
    assert "answer 403" in refused("confluence", "page", "view", "5")


# ── any endpoint, GraphQL, find ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        ["issues", "create-issues", "--data", '{"issueUpdates": []}'],
        ["issue-remote-links", "create-or-update-remote-issue-link", "A-1", "--data", "{}"],
    ],
)
def test_creating_many_or_replacing_asks(atlassian, command):
    assert "Refusing without --yes" in refused("jira", "api", *command)
    assert not atlassian.writes()


def test_a_question_names_what_the_query_picks(atlassian):
    out = refused("jira", "api", "groups", "remove-user-from-group",
                  "--group-id", "g1", "--account-id", "u1")  # fmt: skip
    assert "groupId=g1&accountId=u1" in out


def test_a_field_is_cleared_with_null(atlassian):
    atlassian.answers["PUT site/rest/api/3/issue/A-1"] = 204
    ok("jira", "api", "issues", "edit-issue", "A-1", "--field", "fields.duedate:=null", "--yes")
    assert atlassian.writes()[-1].body == {"fields": {"duedate": None}}


def test_pages_that_count_from_zero(atlassian):
    path = "GET trello/boards/b/actions"
    atlassian.answers[path] = pages([{"id": "1"}], [{"id": "2"}], [])
    out = ok("trello", "api", "boards", "get-actions-of-board", "b", "--all", "--json")
    assert [each["id"] for each in json.loads(out)] == ["1", "2"]
    assert [r.query.get("page") for r in atlassian.requests] == [None, ["1"], ["2"]]


def test_an_api_that_ignores_the_page_ends_the_loop(atlassian):
    atlassian.answers["GET trello/boards/b/actions"] = [{"id": "1"}]
    out = ok("trello", "api", "boards", "get-actions-of-board", "b", "--all", "--json")
    assert len(json.loads(out)) == 1
    assert len(atlassian.requests) == 2


def test_a_list_without_pages_is_asked_for_whole_or_said_to_be_cut(atlassian):
    atlassian.answers["GET trello/boards/b/labels"] = [{"id": str(n)} for n in range(50)]
    labels = ("trello", "api", "boards", "get-labels-on-board", "b")
    ok(*labels, "--limit", "500")
    assert atlassian.requests[-1].query["limit"] == ["500"]
    assert "There may be more" in ok(*labels, "--all")


def test_offset_and_after_pages(atlassian):
    path = "site/rest/api/3/auditing/record"
    atlassian.answers[f"GET {path}"] = pages(
        {"offset": 0, "total": 3, "records": [{"id": 1}, {"id": 2}]},
        {"offset": 2, "total": 3, "records": [{"id": 3}]},
    )
    out = ok("jira", "api", "audit-records", "get-audit-records", "--all", "--output", "keys")
    assert out.split()[-3:] == ["1", "2", "3"]  # after a word on its being deprecated
    ok("config", "set", "org-id", "o")
    atlassian.answers["POST gateway/public/teams/v1/org/o/teams/t/members"] = pages(
        {"results": [{"accountId": "a"}], "pageInfo": {"hasNextPage": True, "endCursor": "x"}},
        {"results": [{"accountId": "b"}], "pageInfo": {"hasNextPage": False, "endCursor": "y"}},
    )
    out = ok("teams", "api", "teams-members", "fetch-members", "t", "--all", "--json")
    assert [each["accountId"] for each in json.loads(out)] == ["a", "b"]
    assert atlassian.requests[-1].body == {"after": "x"}


def test_a_query_in_the_path_is_sent_as_written(atlassian):
    atlassian.answers["GET site/rest/api/3/search/jql"] = {"issues": []}
    ok("api", "GET", "search/jql?jql=project%20%3D%20A&fields=summary")
    assert atlassian.requests[-1].query == {"jql": ["project = A"], "fields": ["summary"]}


def test_a_required_parameter_with_a_default_can_be_left_out(atlassian):
    path = "GET site/rest/servicedeskapi/request/H-1/attachment"
    atlassian.answers[path] = {"values": [], "isLastPage": True}
    ok("jsm", "api", "request", "get-attachments-for-request", "H-1")
    assert atlassian.requests[-1].query == {"start": ["0"], "limit": ["50"]}


def test_options_that_the_specs_get_wrong(atlassian):
    atlassian.answers |= {
        "GET gateway/automation/public/confluence/cloud-1/rest/v1/rule/summary": {"data": []},
        "POST trello/lists": {"id": "l"},
        "PUT site/rest/api/3/user/columns": {},
        "PUT trello/enterprises/e/enterpriseJoinRequest/bulk": {},
    }
    ok("automation", "api", "rule-management", "list-rule-summaries", "--product", "confluence")
    ok("trello", "api", "lists", "create-new-list",
       "--name", "x", "--id-board", "b", "--pos", "top")  # fmt: skip
    assert atlassian.writes()[-1].query["pos"] == ["top"]
    ok("jira", "api", "users", "set-user-columns",
       "--body-columns", "summary", "--body-columns", "status", "--yes")  # fmt: skip
    assert atlassian.writes()[-1].raw == b"columns=summary&columns=status"


def test_uploads(atlassian, tmp_path):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(f"in {name}")
    a, b = str(tmp_path / "a.txt"), str(tmp_path / "b.txt")
    atlassian.answers |= {f"POST {REPO}/downloads": 204, f"POST {REPO}/src": 204}
    repo = ("--workspace", "acme", "--repo-slug", "api", "--yes")
    ok("bitbucket", "api", "downloads", "upload-download-artifact",
       "--file", a, "--file", b, *repo)  # fmt: skip
    sent = atlassian.writes()[-1].raw
    assert sent.count(b'name="files"') == 2
    assert b"in a.txt" in sent
    commit = ("bitbucket", "api", "source", "create-commit-by-uploading-file")
    ok(*commit, "--file", f"docs/a.md={a}", "--file", b, *repo)
    sent = atlassian.writes()[-1].raw
    assert b'name="docs/a.md"' in sent
    assert b'name="b.txt"' in sent


def test_raw_api_reaches_any_product(atlassian):
    atlassian.answers["POST trello/cards"] = {"id": "c"}
    refused("api", "POST", "cards", "-P", "trello", "-q", "name=x")
    ok("api", "POST", "cards", "-P", "trello", "-q", "name=x", "--yes")
    assert atlassian.writes()[-1].query == {"name": ["x"]}
    assert "path alone" in refused("api", "GET", "https://evil.example/x")
    assert all(r.server != "evil.example" for r in atlassian.requests)


def test_graphql(atlassian, tmp_path):
    atlassian.answers["POST site/gateway/api/graphql"] = {"data": {"me": 1}}
    assert json.loads(ok("graphql", "{ me }", "--var", "n:=1"))["data"] == {"me": 1}
    assert atlassian.requests[-1].body == {"query": "{ me }", "variables": {"n": 1}}
    refused("graphql", "mutation { x }")
    assert len(atlassian.writes()) == 1
    document = tmp_path / "q.graphql"
    document.write_text("{ goals }")
    atlassian.answers["POST site/gateway/api/graphql"] = {"errors": [{"message": "no goals"}]}
    assert "no goals" in refused("graphql", f"@{document}", "--operation", "A")
    assert "empty" in refused("graphql", " ")


def test_find(atlassian):
    found = json.loads(ok("find", "merge", "pull", "request", "--json"))
    assert found[0]["command"] == "acli-py bitbucket pr merge"
    assert "acli-py confluence page create" in ok("find", "create page", "-P", "confluence")
    assert "Try fewer" in ok("find", "zzqx")
    assert atlassian.requests == []


# ── Confluence ───────────────────────────────────────────────────────────────


@pytest.fixture
def confluence(atlassian):
    atlassian.answers |= {
        f"GET {V2}/spaces": {"results": [{"id": "7", "key": "DOCS", "name": "Docs"}]},
        f"GET {V2}/spaces/7": {"id": "7", "key": "DOCS"},
        f"GET {V2}/pages": {"results": [PAGE]},
        f"GET {V2}/pages/12": PAGE,
        f"GET {V2}/spaces/7/pages": {"results": [PAGE]},
        f"GET {V2}/pages/12/direct-children": {"results": [{"id": "13", "title": "Sub"}]},
        f"POST {V2}/pages": PAGE,
        f"PUT {V2}/pages/12": PAGE,
        f"DELETE {V2}/pages/12": 204,
    }
    return atlassian


def test_pages_are_read_as_markdown(confluence):
    assert "Notes" in ok("confluence", "page", "list", "-s", "DOCS", "-t", "Notes")
    assert confluence.requests[-1].query["space-id"] == ["7"]
    assert ok("confluence", "page", "view", "12", "--markdown") == "Hello\n"
    assert json.loads(ok("confluence", "page", "view", "12", "--json"))["markdown"] == "Hello"
    assert "Hello" in ok("confluence", "page", "view", "Notes", "-s", "DOCS")
    url = "https://x.atlassian.net/wiki/spaces/DOCS/pages/12/Notes"
    assert "Hello" in ok("confluence", "page", "view", url)
    assert "13" in ok("confluence", "page", "children", "12")


def test_a_page_is_created_from_markdown(confluence):
    ok("confluence", "page", "create", "-s", "DOCS", "-t", "New", "--body", "-", "--parent", "12",
       input="# Title")  # fmt: skip
    sent = confluence.writes()[-1].body
    assert (sent["spaceId"], sent["parentId"], sent["status"]) == ("7", "12", "current")
    document = json.loads(sent["body"]["value"])
    assert document["content"][0]["type"] == "heading"


def test_appending_keeps_what_is_there(confluence):
    ok("confluence", "page", "edit", "12", "--append", "--body", "More", "-m", "why", "--yes")
    sent = confluence.writes()[-1].body
    assert sent["version"] == {"number": 5, "message": "why"}
    assert sent["title"] == "Notes"
    assert json.loads(sent["body"]["value"])["content"][0] == DOC["content"][0]
    assert len(json.loads(sent["body"]["value"])["content"]) == 2


def test_the_editor_starts_from_what_it_will_send(confluence, monkeypatch):
    opened = []

    def editor(text, suffix, config):
        opened.append((text, suffix))
        return "More"

    monkeypatch.setattr("acli_py.presentation.cli.products.confluence.edit_text", editor)
    ok("confluence", "page", "edit", "12", "--append", "--editor", "--yes")
    assert len(json.loads(confluence.writes()[-1].body["body"]["value"])["content"]) == 2
    confluence.answers[f"GET {V2}/pages/12"] = {**PAGE, "body": {"storage": {"value": "<p>x</p>"}}}
    ok("confluence", "page", "edit", "12", "--storage", "--editor", "--yes")
    assert confluence.writes()[-1].body["body"] == {"representation": "storage", "value": "More"}
    assert opened == [("", ".md"), ("<p>x</p>", ".xml")]
    refused("confluence", "page", "edit", "12", "--storage", "--append", "--body", "x")


def test_a_page_is_renamed_without_touching_its_text(confluence):
    ok("confluence", "page", "edit", "12", "--title", "New", "--yes")
    sent = confluence.writes()[-1].body
    assert (sent["title"], json.loads(sent["body"]["value"])) == ("New", DOC)
    ok("confluence", "page", "edit", "12", "--storage", "--body", "<p>x</p>", "--yes")
    assert confluence.writes()[-1].body["body"]["representation"] == "storage"
    assert "Nothing to change" in refused("confluence", "page", "edit", "12")
    assert "can't go" in refused("confluence", "page", "edit", "12", "--append", "--storage",
                                 "--body", "x")  # fmt: skip


def test_deleting_a_page_asks(confluence):
    refused("confluence", "page", "delete", "12")
    assert confluence.writes() == []
    assert "Trashed" in ok("confluence", "page", "delete", "12", "--yes")


def test_searching_words_or_cql(confluence):
    hit = {"content": {"id": "12", "type": "page"}, "title": "Notes"}
    confluence.answers["GET site/wiki/rest/api/search"] = {"results": [hit]}
    ok("confluence", "search", 'the "plan"', "-s", "DOCS", "-t", "page")
    assert confluence.requests[-1].query["cql"] == [
        'text ~ "the \\"plan\\"" AND space = "DOCS" AND type = "page"'
    ]
    ok("confluence", "search", "label = a OR label = b order by created", "-s", "DOCS")
    assert confluence.requests[-1].query["cql"] == [
        '(label = a OR label = b ) AND space = "DOCS" order by created'
    ]
    assert ok("confluence", "search", "plan", "--output", "keys") == "12\n"


def test_around_a_page(confluence, tmp_path, monkeypatch):
    comment = {"id": "99", "version": {}, "body": PAGE["body"]}
    old = "site/wiki/rest/api/content/12"
    confluence.answers |= {
        f"GET {V2}/pages/12/footer-comments": {"results": [comment]},
        f"POST {V2}/footer-comments": {"id": "100"},
        f"GET {V2}/pages/12/labels": {"results": [{"id": "1", "name": "runbook"}]},
        f"POST {old}/label": {"results": []},
        f"DELETE {old}/label": 204,
        f"GET {V2}/pages/12/attachments": {"results": [{"id": "att1", "title": "../a.txt"}]},
        f"PUT {old}/child/attachment": {"results": []},
        f"GET {old}/child/attachment/att1/download": b"data",
    }
    assert "Hello" in ok("confluence", "comment", "list", "12")
    ok("confluence", "comment", "add", "12", "--body", "Nice")
    assert confluence.writes()[-1].body["pageId"] == "12"
    ok("confluence", "comment", "add", "12", "--body", "Yes", "--reply-to", "99")
    assert confluence.writes()[-1].body["parentCommentId"] == "99"
    assert "empty" in refused("confluence", "comment", "add", "12", "--body", " ")
    assert "runbook" in ok("confluence", "label", "list", "12")
    ok("confluence", "label", "add", "12", "a", "b", "--yes")
    assert [x["name"] for x in confluence.writes()[-1].body] == ["a", "b"]
    ok("confluence", "label", "remove", "12", "a/b", "--yes")
    assert confluence.writes()[-1].query == {"name": ["a/b"]}
    assert "att1" in ok("confluence", "attachment", "list", "12")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "up.txt").write_text("up")
    ok("confluence", "attachment", "upload", "12", "up.txt", "--yes")
    assert b'filename="up.txt"' in confluence.writes()[-1].raw
    ok("confluence", "attachment", "download", "12", "att1")
    assert (tmp_path / "a.txt").read_bytes() == b"data"  # never outside the folder
    assert "there already" in refused("confluence", "attachment", "download", "12", "att1")


def test_spaces_and_blog_posts(confluence):
    confluence.answers |= {
        f"GET {V2}/blogposts": {"results": [PAGE]},
        f"GET {V2}/blogposts/12": PAGE,
        f"POST {V2}/blogposts": PAGE,
    }
    assert "DOCS" in ok("confluence", "space", "list")
    assert "DOCS" in ok("confluence", "space", "view", "DOCS")
    assert "Notes" in ok("confluence", "blog", "list", "-s", "DOCS")
    assert ok("confluence", "blog", "view", "12", "-m") == "Hello\n"
    ok("config", "set", "space", "DOCS")
    assert "Published" in ok("confluence", "blog", "create", "-t", "News", "--body", "x")
    confluence.answers[f"GET {V2}/spaces"] = {"results": []}
    assert "No space" in refused("confluence", "page", "list", "-s", "NOPE")


# ── Bitbucket ────────────────────────────────────────────────────────────────


def test_repositories(atlassian):
    row = {"full_name": "acme/api", "links": {"html": {"href": "https://b"}}}
    atlassian.answers |= {
        "GET bitbucket/repositories/acme": {"values": [row]},
        f"GET {REPO}": row,
        "POST bitbucket/repositories/acme/new": {"full_name": "acme/new"},
        f"GET {REPO}/refs/branches": {"values": [{"name": "main"}]},
    }
    assert "acme/api" in ok("bitbucket", "repo", "list", "-w", "acme")
    assert "Pass --repo" in refused("bitbucket", "repo", "view")
    ok("config", "set", "workspace", "acme")
    ok("config", "set", "repo", "api")
    assert "acme/api" in ok("bitbucket", "repo", "view")
    ok("bitbucket", "repo", "create", "new", "-p", "CORE")
    sent = atlassian.writes()[-1].body
    assert (sent["is_private"], sent["project"]) == (True, {"key": "CORE"})
    assert "main" in ok("bitbucket", "branch", "list")


def test_pull_requests(atlassian):
    pull = {"id": 3, "title": "Fix", "state": "OPEN", "summary": {"raw": "Why"},
            "source": {"branch": {"name": "fix"}}}  # fmt: skip
    base = f"{REPO}/pullrequests"
    atlassian.answers |= {
        f"GET {base}": {"values": [pull]},
        f"GET {base}/3": pull,
        f"GET {base}/3/diff": "diff --git a b",
        f"POST {base}": pull,
        **{f"POST {base}/3/{what}": {} for what in ("approve", "merge", "decline", "comments")},
    }
    repo = ("-R", "acme/api")
    assert "Fix" in ok("bitbucket", "pr", "list", *repo, "-s", "open", "-s", "merged")
    assert atlassian.requests[-1].query["state"] == ["OPEN", "MERGED"]
    assert "Why" in ok("bitbucket", "pr", "view", "3", *repo)
    assert ok("bitbucket", "pr", "diff", "3", *repo) == "diff --git a b\n"
    ok("bitbucket", "pr", "create", *repo, "-t", "Fix", "-s", "fix", "-r", "{u-1}", "-r", "acc")
    sent = atlassian.writes()[-1].body
    assert sent["source"] == {"branch": {"name": "fix"}}
    assert sent["reviewers"] == [{"uuid": "{u-1}"}, {"account_id": "acc"}]
    assert "destination" not in sent
    ok("bitbucket", "pr", "merge", "3", *repo, "--strategy", "squash", "--yes")
    assert atlassian.writes()[-1].body == {"merge_strategy": "squash"}
    ok("bitbucket", "pr", "approve", "3", *repo, "--yes")
    ok("bitbucket", "pr", "decline", "3", *repo, "--yes")
    ok("bitbucket", "pr", "comment", "3", *repo, "--body", "Nice", "--yes")
    assert atlassian.writes()[-1].body == {"content": {"raw": "Nice"}}


def test_pipelines(atlassian):
    build_ = {"build_number": 5, "state": {"name": "COMPLETED"}}
    atlassian.answers |= {
        f"GET {REPO}/pipelines": {"values": [build_]},
        f"GET {REPO}/pipelines/5": build_,
        f"GET {REPO}/pipelines/5/steps": {"values": [{"name": "Test"}]},
        f"POST {REPO}/pipelines": build_,
        f"POST {REPO}/pipelines/5/stopPipeline": 204,
    }
    repo = ("-R", "acme/api")
    assert "COMPLETED" in ok("bitbucket", "pipeline", "list", *repo)
    assert "Test" in ok("bitbucket", "pipeline", "view", "5", *repo)
    command = ("bitbucket", "pipeline", "run", *repo, "-b", "main", "-c", "deploy")
    assert "KEY=VALUE" in refused(*command, "--var", "x")
    ok(*command, "--var", "ENV=dev", "--yes")
    sent = atlassian.writes()[-1].body
    assert sent["target"]["selector"] == {"type": "custom", "pattern": "deploy"}
    assert sent["variables"] == [{"key": "ENV", "value": "dev"}]
    ok("bitbucket", "pipeline", "stop", "5", *repo, "--yes")


# ── Trello ───────────────────────────────────────────────────────────────────


def test_trello(atlassian):
    board = "5f0000000000000000000001"
    card = {"id": "c1", "shortLink": "abc", "name": "Fix", "idBoard": board, "desc": "Why",
            "list": {"name": "Doing"}, "shortUrl": "https://trello.com/c/abc"}  # fmt: skip
    lists = [{"id": "l1", "name": "Doing", "cards": [card]}, {"id": "l2", "name": "Done"}]
    atlassian.answers |= {
        "GET trello/members/me/boards": [{"id": board, "name": "Work"}],
        "GET trello/boards/b1": {"id": board},
        "GET trello/boards/b1/lists": lists,
        f"GET trello/boards/{board}/lists": lists,
        "GET trello/boards/b1/cards": [card],
        "GET trello/lists/l1/cards": [card],
        "GET trello/cards/abc": card,
        "POST trello/cards": card,
        "PUT trello/cards/abc": card,
        "POST trello/cards/abc/actions/comments": {},
        "POST trello/lists": {"id": "l3"},
        "GET trello/search": {"cards": [card]},
    }
    assert "Work" in ok("trello", "board", "list")
    ok("config", "set", "trello-board", "b1")
    assert "Fix" in ok("trello", "board", "view", "https://trello.com/b/b1/work")
    assert "Done" in ok("trello", "list", "list")
    ok("trello", "list", "create", "Later")
    assert atlassian.writes()[-1].query["idBoard"] == [board]
    assert "abc" in ok("trello", "card", "list")
    assert "abc" in ok("trello", "card", "list", "-l", "doing")
    assert "Why" in ok("trello", "card", "view", "https://trello.com/c/abc/1-fix")
    ok("trello", "card", "create", "New", "-l", "Doing", "--due", "2027-01-15")
    assert atlassian.writes()[-1].query["idList"] == ["l1"]
    assert "The board has: Doing, Done" in refused("trello", "card", "create", "N", "-l", "Nope")
    ok("trello", "card", "move", "abc", "--to", "Done", "--yes")
    assert atlassian.writes()[-1].query["idList"] == ["l2"]
    ok("trello", "card", "edit", "abc", "--due", "none", "--yes")
    assert atlassian.writes()[-1].query == {"due": ["null"]}
    assert "Nothing to change" in refused("trello", "card", "edit", "abc")
    ok("trello", "card", "archive", "abc", "--yes")
    assert atlassian.writes()[-1].query == {"closed": ["true"]}
    ok("trello", "card", "comment", "abc", "Hi", "--yes")
    assert "Fix" in ok("trello", "search", "@me")


# ── service management, operations, assets ───────────────────────────────────


def test_service_desks(atlassian):
    base = "site/rest/servicedeskapi"
    request = {"issueKey": "H-1", "requestFieldValues": [{"label": "Summary", "value": "Laptop"}]}
    atlassian.answers |= {
        f"GET {base}/servicedesk": {"values": [{"id": "1", "projectKey": "H"}], "isLastPage": True},
        f"GET {base}/servicedesk/1/requesttype": {"values": [{"id": "10", "name": "Hardware"}]},
        f"GET {base}/servicedesk/1/queue": {"values": [{"id": "7", "name": "All", "issueCount": 2}]},
        f"GET {base}/servicedesk/1/queue/7/issue": {"values": [{"id": "1", "key": "H-1"}]},
        f"GET {base}/request": {"values": [request]},
        f"GET {base}/request/H-1": request,
        f"GET {base}/request/H-1/sla": {"values": [{"name": "First response"}]},
        f"POST {base}/request": {"issueKey": "H-2"},
        f"POST {base}/request/H-1/comment": {},
    }  # fmt: skip
    assert "H" in ok("jsm", "desk", "list")
    ok("config", "set", "service-desk", "h")  # a project key is as good as the id
    assert "Hardware" in ok("jsm", "desk", "types")
    assert "All" in ok("jsm", "queue", "list")
    assert ok("jsm", "queue", "issues", "7", "--output", "keys") == "H-1\n"
    assert ok("jsm", "request", "list", "--status", "all", "--output", "keys") == "H-1\n"
    assert atlassian.requests[-1].query["serviceDeskId"] == ["1"]
    assert "No service desk" in refused("jsm", "request", "list", "--desk", "NOPE")
    assert "takes open" in refused("jsm", "request", "list", "--status", "x")
    out = ok("jsm", "request", "view", "H-1")
    assert "Laptop" in out
    assert "First response" in out
    ok("jsm", "request", "create", "-t", "10", "-s", "Mouse", "-F", "size:=3", "--for", "bob")
    sent = atlassian.writes()[-1].body
    assert sent["requestFieldValues"] == {"summary": "Mouse", "size": 3}
    assert sent["raiseOnBehalfOf"] == "bob"
    ok("jsm", "request", "comment", "H-1", "-b", "Ask", "--internal", "--yes")
    assert atlassian.writes()[-1].body == {"body": "Ask", "public": False}


def test_alerts_and_on_call(atlassian):
    base = "gateway/jsm/ops/api/cloud-1/v1"
    atlassian.answers |= {
        f"GET {base}/alerts": {"values": [{"id": "a", "message": "Disk"}], "count": 1},
        f"GET {base}/alerts/a": {"id": "a", "message": "Disk"},
        f"POST {base}/alerts": {"result": "ok"},
        **{f"POST {base}/alerts/a/{what}": {} for what in ("acknowledge", "close", "notes")},
        f"GET {base}/schedules": {"values": [{"id": "s", "name": "Primary"}]},
        f"GET {base}/schedules/s/on-calls": {"onCallParticipants": [{"id": "bob"}]},
        f"GET {base}/schedules/s/next-on-calls": {"nextOnCallParticipants": [{"id": "eve"}]},
    }
    assert "Disk" in ok("ops", "alert", "list")
    assert atlassian.requests[-1].query["query"] == ["status: open"]
    assert "Disk" in ok("ops", "alert", "view", "a")
    ok("ops", "alert", "create", "Disk full", "-p", "P2", "--tag", "db")
    assert atlassian.writes()[-1].body == {"message": "Disk full", "priority": "P2", "tags": ["db"]}
    ok("ops", "alert", "ack", "a", "--yes")
    ok("ops", "alert", "note", "a", "On it", "--yes")
    ok("ops", "alert", "close", "a", "--yes")
    assert "Primary" in ok("ops", "schedule", "list")
    assert "bob" in ok("ops", "schedule", "on-call", "s", "--json")
    assert "eve" in ok("ops", "schedule", "on-call", "s", "--next", "--json")


def test_assets_finds_its_workspace(atlassian):
    base = "gateway/ex/jira/cloud-1/jsm/assets/workspace/w1/v1"
    found = {"id": "9", "objectKey": "LT-9", "label": "Laptop", "attributes": [
        {"objectTypeAttribute": {"name": "Owner"}, "objectAttributeValues": [{"value": "Bob"}]}]}  # fmt: skip
    atlassian.answers |= {
        "GET site/rest/servicedeskapi/assets/workspace": {"values": [{"workspaceId": "w1"}]},
        f"POST {base}/object/aql": {"values": [found], "startAt": 0, "total": 1},
        f"GET {base}/object/9": found,
        f"GET {base}/objectschema/list": {"values": [{"id": "1", "name": "IT"}]},
        f"GET {base}/objectschema/1/objecttypes/flat": [{"id": "2", "name": "Laptop"}],
    }
    assert "LT-9" in ok("assets", "object", "search", "objectType = Laptop")
    assert atlassian.requests[-1].body == {"qlQuery": "objectType = Laptop"}
    assert "Bob" in ok("assets", "object", "view", "9")
    assert "IT" in ok("assets", "schema", "list")
    assert atlassian.requests[-1].query["includeCounts"] == ["true"]
    assert "Laptop" in ok("assets", "schema", "types", "1")
    assert atlassian.requests[-1].query["includeObjectCounts"] == ["true"]


# ── Statuspage and administration ────────────────────────────────────────────


def test_statuspage(atlassian):
    base = "statuspage/pages/p1"
    atlassian.answers |= {
        "GET statuspage/pages": [{"id": "p1", "name": "Acme"}],
        f"GET {base}/incidents": [{"id": "i1", "name": "Down"}],
        f"GET {base}/incidents/unresolved": [],
        f"POST {base}/incidents": {"id": "i2"},
        f"PATCH {base}/incidents/i1": {"id": "i1"},
        f"GET {base}/components": [{"id": "c1", "name": "API"}],
        f"PATCH {base}/components/c1": {"id": "c1"},
    }
    assert "Acme" in ok("statuspage", "page", "list")
    assert "config set statuspage-id" in refused("statuspage", "incident", "list")
    ok("config", "set", "statuspage-id", "p1")
    assert "Down" in ok("statuspage", "incident", "list")
    assert "No incidents" in ok("statuspage", "incident", "list", "--unresolved")
    ok("statuspage", "incident", "create", "Down", "-b", "Looking", "-c", "c1=major_outage")
    sent = atlassian.writes()[-1].body["incident"]
    assert (sent["status"], sent["components"]) == ("investigating", {"c1": "major_outage"})
    ok("statuspage", "incident", "update", "i1", "-s", "resolved", "--yes")
    assert atlassian.writes()[-1].body == {"incident": {"status": "resolved"}}
    assert "Nothing to say" in refused("statuspage", "incident", "update", "i1")
    assert "ID=STATUS" in refused("statuspage", "incident", "update", "i1", "-c", "x")
    assert "API" in ok("statuspage", "component", "list")
    ok("statuspage", "component", "set", "c1", "operational", "--yes")
    assert atlassian.writes()[-1].body == {"component": {"status": "operational"}}


def test_administration(atlassian):
    base = "gateway/admin/v2/orgs/o1/directories"
    atlassian.answers |= {
        "GET gateway/admin/v1/orgs": {"data": [{"id": "o1", "attributes": {"name": "Acme"}}]},
        f"POST {base}/-/users/search": {"data": [{"accountId": "u1", "name": "Bob"}]},
        f"POST {base}/-/groups/search": {"data": [{"id": "g1", "name": "admins"}]},
        f"POST {base}/d1/users/u1/suspend": 204,
        f"POST {base}/d1/users/u1/restore": 204,
        f"POST {base}/d1/groups/g1/memberships": {},
        f"DELETE {base}/d1/groups/g1/memberships/u1": 204,
        "GET gateway/admin/v1/orgs/o1/events": {"data": [{"id": "e1"}]},
    }
    assert "Acme" in ok("admin", "org", "list")
    ok("config", "set", "org-id", "o1")
    assert "Bob" in ok("admin", "user", "list", "bob")
    assert atlassian.requests[-1].body == {"searchTerm": "bob", "limit": 50}
    assert "admins" in ok("admin", "group", "list")
    assert "Bob" in ok("admin", "group", "members", "g1")
    assert atlassian.requests[-1].body["groupIds"] == ["g1"]
    refused("admin", "user", "suspend", "u1", "--directory", "d1")
    ok("admin", "user", "suspend", "u1", "--directory", "d1", "--yes")
    ok("admin", "user", "restore", "u1", "--directory", "d1", "--yes")
    ok("admin", "group", "add", "g1", "u1", "--directory", "d1", "--yes")
    assert atlassian.writes()[-1].body == {"accountId": "u1"}
    ok("admin", "group", "remove", "g1", "u1", "--directory", "d1", "--yes")
    assert "e1" in ok("admin", "events")


# ── logging in to a product ──────────────────────────────────────────────────


@pytest.fixture
def signed_out(atlassian, monkeypatch):
    for key in BY_KEY:
        monkeypatch.delenv(f"ACLI_PY_{key.upper()}_TOKEN", raising=False)
        monkeypatch.delenv(f"ACLI_PY_{key.upper()}_USER", raising=False)
    return atlassian


def test_logging_in_to_products_with_their_own_key(signed_out):
    signed_out.answers |= {
        "GET bitbucket/user": {"display_name": "Ann"},
        "GET trello/members/me": {"id": "m"},
        "GET gateway/admin/v1/orgs": {"data": [{"id": "o1"}]},
    }
    login = ("auth", "login", "--product")
    ok(*login, "bitbucket", "-e", "ann@example.com", "--token-stdin", input="bb\n")
    ok(*login, "trello", "--key", "k", "--token-stdin", input="tt")
    assert 'oauth_token="tt"' in signed_out.requests[-1].headers["Authorization"]
    ok(*login, "admin", "--token-stdin", input="aa")
    ok(*login, "scim", "--token-stdin", input="ss")
    assert Config.load().defaults["org-id"] == "o1"
    out = ok("auth", "status")
    assert "Bitbucket" in out
    assert "bb" not in out.replace("Abb", "")
    ok("api", "GET", "user", "-P", "bitbucket")
    assert signed_out.requests[-1].headers["Authorization"] == basic("ann@example.com", "bb")
    ok("auth", "logout", "--product", "trello")
    assert "Not logged in" in refused("auth", "logout", "--product", "trello")
    ok("auth", "logout", "--all")
    assert Config.load().keys == {}


def test_status_knows_an_account_from_the_environment(atlassian):
    atlassian.answers |= {
        "GET site/rest/api/3/myself": {"accountId": "a", "displayName": "Ann"},
        "GET bitbucket/user": {},
        "GET trello/members/me": {},
        "GET statuspage/pages": [],
        "GET gateway/admin/v1/orgs": {"data": []},
    }
    out = ok("auth", "status", "--check")
    assert "ann@example.com" in out
    assert "is valid (Ann)" in out
    assert "SCIM) has nothing to check a key with" in out


def test_a_rejected_key_is_not_saved(signed_out):
    signed_out.answers["GET bitbucket/user"] = 401
    result, _ = run_cli("auth", "login", "--product", "bitbucket", "-e", "a@b.c",
                        "--token-stdin", input="bad")  # fmt: skip
    assert result.exit_code == 1
    assert Config.load().keys == {}
    assert "site's login" in refused("auth", "login", "--product", "confluence")
    assert "--product trello" in refused("auth", "login", "--key", "x")


# ── every write can be previewed ─────────────────────────────────────────────


def test_no_everyday_command_uses_what_atlassian_is_removing():
    used = {
        name
        for file in Path(products.__file__).parent.glob("*.py")
        for name in re.findall(r'"([a-z]+/[a-z0-9-]+/[a-z0-9-]+)"', file.read_text("utf-8"))
    }
    assert len(used) > 50
    assert not [name for name in used if operations().find(name).deprecated]


def test_every_everyday_command_that_writes_has_a_dry_run():
    from acli_py.presentation.cli import app

    root: Any = typer.main.get_command(app)

    def leaves(command, path):
        for name, sub in command.commands.items():
            if hasattr(sub, "commands"):
                if name != "api":
                    yield from leaves(sub, [*path, name])
            else:
                yield [*path, name], sub

    for key in BY_KEY:
        for path, command in leaves(root.commands[key], [key]):
            options = {name for p in command.params for name in p.opts}
            if "--yes" in options:
                assert "--dry-run" in options, path
