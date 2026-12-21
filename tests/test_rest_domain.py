"""REST operations as data: building a call, reading an answer, following pages, searching."""

from __future__ import annotations

import pytest

from acli_py.bootstrap import operations
from acli_py.domain.rest.answers import items, next_page
from acli_py.domain.rest.call import CallError, assignments, build_call, fill
from acli_py.domain.rest.operation import Body, Operation, Param
from acli_py.domain.rest.products import PRODUCTS, product
from acli_py.domain.rest.search import search
from acli_py.infrastructure.jira.client import READ_ONLY_POSTS

EDIT = Operation(
    "jira", "thing", "update-thing", "PUT", "{site}/things/{id}",
    params=(
        Param("id", where="path", required=True),
        Param("ids", "[integer]", joined=True),
        Param("tag", "[string]"),
        Param("deep", "boolean"),
        Param("X-Force", "boolean", "header"),
    ),
    body=Body("application/json", fields=(Param("size", "integer", "body"),)),
)  # fmt: skip


# ── building a call ──────────────────────────────────────────────────────────


def test_values_go_where_their_parameters_say():
    call = build_call(
        EDIT, {"id": "a/b", "ids": ["1", "2"], "tag": ["x", "y"], "deep": True, "X-Force": "true"},
        fields={"size": "3", "body.value": "hi"},
    )  # fmt: skip
    assert call.path == {"id": "a/b"}
    assert call.query == {"ids": "1,2", "tag": ["x", "y"], "deep": "true"}
    assert call.headers == {"X-Force": "true"}
    assert call.body == {"size": 3, "body": {"value": "hi"}}


def test_a_path_value_cannot_reach_another_path():
    assert fill("/things/{id}", {"id": "../admin?x=1#y"}) == "/things/..%2Fadmin%3Fx%3D1%23y"


@pytest.mark.parametrize("value", ["..", "."])
def test_a_path_value_cannot_climb(value):
    with pytest.raises(CallError):
        fill("/things/{id}/x", {"id": value})


@pytest.mark.parametrize(
    ("values", "fields", "message"),
    [
        ({}, {}, "needs id"),
        ({"id": "1", "nope": "x"}, {}, "no parameter nope"),
        ({"id": "1", "ids": ["x"]}, {}, "takes an integer"),
        ({"id": "1", "deep": "maybe"}, {}, "true or false"),
        ({"id": "1"}, {"size": 1, "size.x": 2}, "nothing can go inside"),
        ({"id": "1"}, {"a..b": 2}, "not a field name"),
    ],
)
def test_what_is_wrong_is_said_before_anything_is_sent(values, fields, message):
    with pytest.raises(CallError, match=message):
        build_call(EDIT, values, fields=fields)


def test_fields_do_not_go_into_a_list():
    with pytest.raises(CallError, match="JSON object"):
        build_call(EDIT, {"id": "1"}, fields={"size": 1}, body=[1])


def test_assignments():
    assert assignments(["a=1", "b:=1", "c.d=x=y"]) == [("a", "1"), ("b", 1), ("c.d", "x=y")]
    for wrong in ("a", "=x", "a:={"):
        with pytest.raises(CallError):
            assignments([wrong])


# ── answers and their pages ──────────────────────────────────────────────────


def test_items_are_found_wherever_the_api_keeps_them():
    assert items([1]) == [1]
    assert items({"values": [1], "isLast": True}) == [1]
    assert items({"startAt": 0, "worklogs": [2]}) == [2]
    assert items({"id": "1", "tags": ["x"]}) is None  # one thing that has a list
    assert items("text") is None


@pytest.mark.parametrize(
    ("data", "query", "accepts", "following"),
    [
        ({"nextPageToken": "t", "issues": [1]}, {}, {"nextPageToken"}, {"nextPageToken": "t"}),
        ({"nextPageToken": "t", "isLast": True}, {}, {"nextPageToken"}, None),
        ({"results": [1], "_links": {"next": "/x?cursor=c&limit=2"}}, {"limit": 2}, {"cursor"},
         {"cursor": "c"}),
        ({"data": [1], "links": {"next": "bare"}}, {}, {"cursor"}, {"cursor": "bare"}),
        ({"values": [1], "next": "https://evil.example/?page=2"}, {}, set(), {"page": "2"}),
        ({"values": [1], "startAt": 0, "total": 3}, {}, {"startAt"}, {"startAt": 1}),
        ({"values": [1], "startAt": 2, "total": 3}, {}, {"startAt"}, None),
        ({"Resources": [1], "startIndex": 1, "totalResults": 2}, {}, {"startIndex"},
         {"startIndex": 2}),
        ([1, 2], {"maxResults": 2}, {"startAt", "maxResults"}, {"startAt": 2}),
        ([1], {"maxResults": 2}, {"startAt", "maxResults"}, None),
        ([1, 2], {"limit": 2}, {"page", "limit"}, {"page": 2}),
        ([], {}, {"page", "per_page"}, None),
        ({"id": 1}, {}, {"startAt"}, None),
        ("text", {}, set(), None),
    ],
)  # fmt: skip
def test_the_next_page(data, query, accepts, following):
    assert next_page(data, query, frozenset(accepts)) == following


def test_a_total_without_a_start_still_moves_on():
    data = {"values": [1] * 50, "total": 170}
    assert next_page(data, {"startAt": 50}, frozenset({"startAt"})) == {"startAt": 100}


# ── the catalog ──────────────────────────────────────────────────────────────


def test_the_catalog_covers_every_product():
    catalog = operations()
    for of in PRODUCTS:
        assert catalog.of(of.key), of.key
        if of.check:
            assert catalog.find(f"{of.key}/{of.check}").reads
    names = [o.id for o in catalog.everything()]
    assert len(names) == len(set(names))
    assert len(names) > 2000


def test_operations_that_write_through_a_get_are_known_to_write():
    writes = [o for o in operations().everything() if o.method == "GET" and not o.reads]
    assert {o.product for o in writes} == {"ops", "trello"}


def test_jiras_own_client_agrees_on_what_reads():
    posts = {o.path for o in operations().of("jira") if o.method == "POST" and o.reads}
    assert set(READ_ONLY_POSTS) <= posts


def test_only_creating_one_thing_goes_ahead():
    adding = [o for o in operations().everything() if o.adds]
    assert adding
    for each in adding:
        assert each.method == "POST"
        assert not each.reads
        assert "bulk" not in f"{each.name} {each.path} {each.summary}".lower(), each.id
        assert "or-update" not in each.name, each.id


def test_no_delete_is_taken_for_a_read():
    assert not [o.id for o in operations().everything() if o.method == "DELETE" and o.reads]


def test_an_unknown_operation_is_named():
    with pytest.raises(LookupError, match="page/nope"):
        operations().find("confluence/page/nope")
    with pytest.raises(ValueError, match="choose one of"):
        product("myspace")


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("create page", "confluence/page/create-page"),
        ("merge pull request", "bitbucket/pull-requests/merge-pull-request"),
        ("acknowledge alert", "ops/alerts/acknowledge-alert"),
        ("delete card", "trello/cards/delete-card"),
    ],
)
def test_search_ranks_the_plain_answer_first(text, first):
    assert search(operations().everything(), text)[0].id == first
    assert search(operations().everything(), "zzqx") == []
