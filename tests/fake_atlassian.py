"""A stand-in for every server but Jira's: answers what a test lays out, and keeps what it got.

One HTTP server plays them all, each under its own prefix (`/site`, `/gateway`, `/bitbucket`,
`/trello`, `/statuspage`), so a request sent to the wrong one, or signed with another's key, shows.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit


@dataclass
class Request:
    """One request, as the server got it."""

    method: str
    server: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    raw: bytes

    @property
    def body(self) -> Any:
        """Return its JSON body."""
        return json.loads(self.raw) if self.raw else None


@dataclass
class FakeAtlassian:
    """The laid-out answers, by 'METHOD server/path'; a list answers one call after the other."""

    url: str = ""
    answers: dict[str, Any] = field(default_factory=dict)
    requests: list[Request] = field(default_factory=list)

    def reset(self) -> None:
        """Forget everything but the cloud id every site has."""
        self.requests.clear()
        self.answers = {"GET site/_edge/tenant_info": {"cloudId": "cloud-1"}}

    def writes(self) -> list[Request]:
        """Return the requests that change something."""
        return [r for r in self.requests if r.method != "GET"]


def start() -> tuple[ThreadingHTTPServer, FakeAtlassian]:
    """Start the server on a free port."""
    fake = FakeAtlassian()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def answer(self) -> None:
            url = urlsplit(self.path)
            server, _, path = url.path.lstrip("/").partition("/")
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            fake.requests.append(
                Request(self.command, server, f"/{path}", parse_qs(url.query),
                        dict(self.headers), raw)
            )  # fmt: skip
            found = fake.answers.get(f"{self.command} {server}/{path}", 404)
            if isinstance(found, list) and found and isinstance(found[0], tuple):
                found = found.pop(0)[0] if len(found) > 1 else found[0][0]
            status, kind = 200, "application/json"
            if isinstance(found, int):
                status, content = found, json.dumps({"message": f"answer {found}"}).encode()
                content = b"" if found == 204 else content
            elif isinstance(found, bytes):
                kind, content = "application/pdf", found
            elif isinstance(found, str):
                kind, content = "text/plain", found.encode()
            else:
                content = json.dumps(found).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        setattr(Handler, f"do_{method}", Handler.answer)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    ).start()
    return server, fake


def pages(*answers: Any) -> list[tuple[Any]]:
    """Lay out answers given one after the other; the last one stays."""
    return [(a,) for a in answers]
