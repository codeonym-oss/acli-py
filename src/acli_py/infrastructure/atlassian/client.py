"""`Atlassian`: the `RestApi` port, one client for every product.

Each product's requests go to its own server, signed its own way: the site account's token only
ever travels to the site and Atlassian's API gateway, and each product's key only to its server.
"""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from requests.auth import AuthBase, HTTPBasicAuth

from acli_py.domain.rest.answers import Answer
from acli_py.domain.rest.call import HOLE, Call, CallError, fill
from acli_py.domain.rest.products import Product, SignIn, product
from acli_py.infrastructure.http import HttpClient, HttpError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import requests

    from acli_py.application.dry_run import PlannedRequest

# The servers a catalog URL can start from; `{site}` is the account's own.
SERVERS = {
    "gateway": "https://api.atlassian.com",
    "bitbucket": "https://api.bitbucket.org/2.0",
    "trello": "https://api.trello.com/1",
    "statuspage": "https://api.statuspage.io/v1",
}


@dataclass(frozen=True)
class Credential:
    """Who signs a product's requests: the site (for site accounts), a user or key, a token."""

    user: str
    token: str
    site: str = ""


class HeaderAuth(AuthBase):
    """Signs requests with one Authorization header."""

    def __init__(self, value: str) -> None:
        self.value = value

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        """Add the header."""
        request.headers["Authorization"] = self.value
        return request


def signature(sign_in: SignIn, who: Credential) -> AuthBase:
    """Return how requests are signed."""
    if sign_in is SignIn.trello:
        return HeaderAuth(f'OAuth oauth_consumer_key="{who.user}", oauth_token="{who.token}"')
    if sign_in is SignIn.bearer:
        return HeaderAuth(f"Bearer {who.token}")
    if sign_in is SignIn.statuspage:
        return HeaderAuth(f"OAuth {who.token}")
    return HTTPBasicAuth(who.user, who.token)


class Atlassian:
    """Sends calls to any product, opening a connection to each server when it is first needed.

    `credential` returns who signs a product's requests, raising `SignInError` when nobody is
    logged in to it; `settings` are the user's defaults, filling what a path leaves open. `url`
    is the site's ('' when only products with their own keys are used).
    """

    def __init__(
        self,
        credential: Callable[[Product], Credential],
        settings: Mapping[str, str],
        *,
        url: str = "",
        dry_run: bool = False,
        on_response: Callable[[Any], Any] | None = None,
        on_plan: Callable[[PlannedRequest], Any] | None = None,
        retries: int = 5,
    ) -> None:
        self.credential = credential
        self.settings = settings
        self.url = url
        self.dry_run = dry_run
        self.on_response = on_response
        self.on_plan = on_plan
        self.retries = retries
        self.planned: list[PlannedRequest] = []
        self._clients: dict[tuple[str, str], HttpClient] = {}
        self._found: dict[str, str] = {}

    # ── the site a bus works on (`CurrentSite`) ──────────────────────────────

    account_id = ""
    display_name = ""
    me = ""

    def browse(self, key: str) -> str:
        """Return a page on the site."""
        return f"{self.url}/browse/{key}"

    def quiet(self) -> None:
        """Stop printing plans and --debug lines (a full-screen UI shows them itself)."""
        self.on_plan = None
        self.on_response = None
        for client in self._clients.values():
            client.session.hooks["response"] = []

    def close(self) -> None:
        """Close every connection."""
        for client in self._clients.values():
            client.close()

    # ── connections ──────────────────────────────────────────────────────────

    def _client(self, of: Product, server: str) -> HttpClient:
        signer = of.key if of.own_key else "site"
        if (signer, server) not in self._clients:
            who = self.credential(of)
            login = "acli-py auth login" + (f" --product {of.key}" if of.own_key else "")
            self._clients[signer, server] = HttpClient(
                who.site if server == "site" else SERVERS[server],
                signature(of.sign_in, who),
                name=of.title,
                sign_in=login,
                dry_run=self.dry_run,
                on_response=self.on_response,
                on_plan=self._planned,
                retries=self.retries,
            )
        return self._clients[signer, server]

    def _planned(self, planned: PlannedRequest) -> None:
        self.planned.append(planned)
        if self.on_plan:
            self.on_plan(planned)

    # ── calls ────────────────────────────────────────────────────────────────

    def complete(self, call: Call) -> Call:
        """Return the call with its path filled from the settings and the site."""
        of = product(call.operation.product)
        path = dict(call.path)
        for name in HOLE.findall(call.operation.path or call.operation.url):
            if name in path:
                continue
            setting = of.settings.get(name)
            if setting and (value := self.settings.get(setting) or of.fallbacks.get(name)):
                path[name] = value
            elif name in ("cloudId", "cloudid"):
                path[name] = self._cloud_id(of)
            elif name == "workspaceId" and name in of.found:
                path[name] = self._assets_workspace(of)
            elif setting:
                raise CallError(
                    f"{name} is missing: pass --{setting_option(name)}, "
                    f"or set a default with `acli-py config set {setting} VALUE`"
                )
            else:
                raise CallError(f"{name} is missing")
        return replace(call, path=path)

    def _cloud_id(self, of: Product) -> str:
        if "cloud" not in self._found:
            answer = self._client(of, "site").send("GET", "/_edge/tenant_info", writes=False)
            self._found["cloud"] = str(_json(answer).get("cloudId") or "")
        if not self._found["cloud"]:
            raise HttpError("the site did not say what its cloud id is")
        return self._found["cloud"]

    def _assets_workspace(self, of: Product) -> str:
        if "assets" not in self._found:
            answer = self._client(of, "site").send(
                "GET", "/rest/servicedeskapi/assets/workspace", writes=False
            )
            values = _json(answer).get("values") or [{}]
            self._found["assets"] = str(values[0].get("workspaceId") or "")
        if not self._found["assets"]:
            raise HttpError("this site has no Assets workspace")
        return self._found["assets"]

    def send(self, call: Call, save_to: Path | None = None) -> Answer:
        """Send the call and return its answer; the files it names are opened and streamed."""
        operation = call.operation
        of = product(operation.product)
        server, _, path = operation.url.removeprefix("{").partition("}")
        client = self._client(of, server)
        options: dict[str, Any] = {
            "writes": not operation.reads,
            "params": dict(call.query),
            # JSON where there is a choice; some operations only have a PDF, a diff, an image.
            "headers": {"Accept": "application/json, */*;q=0.5", **call.headers},
            "stream": save_to is not None,
        }
        opened = {name: Path(at).open("rb") for name, at in call.files.items()}  # noqa: SIM115
        try:
            if "" in opened:  # the file is the whole body
                kind = mimetypes.guess_type(call.files[""])[0] or "application/octet-stream"
                options["content"] = b"" if self.dry_run else opened[""].read()
                options["headers"]["Content-Type"] = kind
                options["headers"]["X-Atlassian-Token"] = "no-check"
            elif opened or (operation.body and operation.body.is_form):
                options["files"] = {n: (Path(f.name).name, f) for n, f in opened.items()} or None
                options["form"] = dict(call.form)
                options["headers"]["X-Atlassian-Token"] = "no-check"
            elif call.body is not None:
                options["body"] = call.body
                if operation.body and operation.body.type not in ("application/json", "*/*"):
                    options["headers"]["Content-Type"] = operation.body.type
            response = client.send(operation.method, fill(path, call.path), **options)
        finally:
            for handle in opened.values():
                handle.close()
        if response is None:
            return Answer(planned=True)
        if save_to is not None:
            with response, save_to.open("wb") as target:
                for chunk in response.iter_content(chunk_size=65536):
                    target.write(chunk)
            return Answer(saved_to=str(save_to))
        return _answer(response)


def setting_option(name: str) -> str:
    """Return a path parameter as the option that gives it: orgId → org-id."""
    return "".join(f"-{c.lower()}" if c.isupper() else c for c in name).replace("_", "-")


def _json(response: requests.Response | None) -> dict[str, Any]:
    try:
        data = response.json() if response is not None else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _answer(response: requests.Response) -> Answer:
    """Return a response as JSON when it is, else as text, else as bytes."""
    if not response.content:
        return Answer()
    kind = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if "json" in kind or not kind:
        try:
            return Answer(response.json())
        except ValueError:
            pass
    if kind.startswith("text/") or "json" in kind or "xml" in kind or not kind:
        return Answer(response.text)
    return Answer(content=response.content, type=kind)
