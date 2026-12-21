"""The HTTP transport every client uses, with retries and a dry-run mode.

In dry-run mode every read still goes out, so commands can resolve their targets and show real
names, but no write leaves the machine: each one is recorded as a `PlannedRequest`, handed to
`on_plan`, and answered with nothing. This is the one place that decides, so no command and no
product can skip it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from acli_py.application.dry_run import PlannedRequest
from acli_py.application.errors import NotFound, SignInError, SiteError

if TYPE_CHECKING:
    from collections.abc import Callable

    from requests.auth import AuthBase

TIMEOUT = 30
USER_AGENT = "acli-py"


class HttpError(SiteError):
    """A request failed."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class AuthError(HttpError, SignInError):
    """The credentials were rejected."""


class NotFoundError(HttpError, NotFound):
    """The resource does not exist, or the account cannot see it."""


class _Retry(Retry):
    """Retry 5xx only for idempotent methods, but 429 for every method.

    A 429 means Jira refused the request without acting on it, so even a POST is safe to
    resend. A 502 after a POST may hide an issue that was created, so it is not retried.
    """

    def is_retry(self, method: str, status_code: int, has_retry_after: bool = False) -> bool:
        if status_code == 429:
            return bool(self.total)
        return super().is_retry(method, status_code, has_retry_after)


class HttpClient:
    """Requests to one server, signed one way, with retries and an optional dry run."""

    def __init__(
        self,
        base_url: str,
        auth: AuthBase,
        *,
        name: str = "Jira",
        sign_in: str = "acli-py auth login",
        dry_run: bool = False,
        on_response: Callable[[requests.Response], None] | None = None,
        on_plan: Callable[[PlannedRequest], None] | None = None,
        retries: int = 5,
    ) -> None:
        self.base_url = base_url
        self.name = name
        self.sign_in = sign_in
        self.dry_run = dry_run
        self.planned: list[PlannedRequest] = []
        self.on_plan = on_plan
        self.session = requests.Session()
        self.session.auth = auth
        self.session.headers.update({"Accept": "application/json", "User-Agent": USER_AGENT})
        retry = _Retry(
            total=retries,
            backoff_factor=1,
            status_forcelist=(500, 502, 503, 504),
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        if on_response:
            self.session.hooks["response"].append(lambda resp, *args, **kwargs: on_response(resp))

    def close(self) -> None:
        """Close the HTTP session."""
        self.session.close()

    def send(
        self,
        method: str,
        path: str,
        *,
        writes: bool,
        params: dict[str, Any] | None = None,
        body: Any = None,
        content: bytes | None = None,
        form: dict[str, str] | None = None,
        files: dict[str, Any] | list[tuple[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
        stream: bool = False,
    ) -> requests.Response | None:
        """Send a request and return the response, or None for a write a dry run only plans.

        Raises `AuthError`, `NotFoundError` or `HttpError` when it is refused.
        """
        params = {k: v for k, v in (params or {}).items() if v is not None}
        if self.dry_run and writes:
            self._plan(method, path, params, form if body is None and form else body, files)
            return None
        try:
            resp = self.session.request(
                method,
                f"{self.base_url}{path}",
                params=params,
                json=body,
                data=content if content is not None else form,
                files=files,
                headers=headers,
                timeout=TIMEOUT,
                stream=stream,
            )
        except requests.RequestException as error:
            raise HttpError(f"could not reach {self.base_url}: {error}") from error
        if resp.status_code == 401:
            raise AuthError(
                f"{self.name} rejected the credentials (401). "
                f"Run `{self.sign_in}` again with a fresh API token.",
                401,
            )
        if resp.status_code == 404:
            raise NotFoundError(f"not found: {error_text(resp)}", 404)
        if not resp.ok:
            raise HttpError(
                f"{method} {path} failed with {resp.status_code}: {error_text(resp)}",
                resp.status_code,
            )
        return resp

    def _plan(
        self,
        method: str,
        path: str,
        params: dict[str, Any],
        body: Any,
        files: dict[str, Any] | list[tuple[str, Any]] | None,
    ) -> None:
        named = files.values() if isinstance(files, dict) else [f for _, f in files or ()]
        names = [str(getattr(f[1], "name", f[0])) for f in named]
        # Jira's paths read best alone; another server's need its name.
        shown = path if self.name == "Jira" else f"{urlsplit(self.base_url).netloc}{path}"
        planned = PlannedRequest(method.upper(), shown, params, body, [Path(n).name for n in names])
        self.planned.append(planned)
        if self.on_plan:
            self.on_plan(planned)


def error_text(resp: requests.Response) -> str:
    """Return what a refusal says, in whichever way the product says it."""
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300] or resp.reason
    if not isinstance(data, dict):
        return json.dumps(data)[:300]
    messages = [str(m) for m in data.get("errorMessages") or []]
    errors = data.get("errors") or data.get("error") or {}
    if isinstance(errors, dict):
        for name, value in errors.items():
            if name in ("message", "detail"):
                messages.append(str(value))
            elif isinstance(value, (str, list)) and value:
                said = value if isinstance(value, str) else "; ".join(map(str, value))
                messages.append(f"{name}: {said}")
    elif isinstance(errors, list):
        messages.extend(
            str(each.get("detail") or each.get("title") or each.get("message") or each)
            if isinstance(each, dict)
            else str(each)
            for each in errors
        )
    else:
        messages.append(str(errors))
    if not messages:
        messages += [str(data[k]) for k in ("message", "errorMessage", "detail") if data.get(k)]
    return "; ".join(messages) or resp.reason
