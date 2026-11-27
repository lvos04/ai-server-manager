"""Lokale HTTPS-plugin. De verzoeklijst bewaart alleen methode en pad."""

import json
import ssl
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from fakes.fake_http import Reply
from fakes.fake_truenas import _make_tls

HOST = "plugin.example"


@dataclass
class Plugin:
    url: str
    ca: Path
    peer: str
    antwoord: Callable[[str, str], Reply] = lambda _pad, _auth: Reply(
        200, {"gelukt": True}
    )
    verzoeken: list[tuple[str, str]] = field(default_factory=list)


@contextmanager
def pluginserver(map_: Path) -> Iterator[Plugin]:
    ca, cert, key = _make_tls(map_, dns_name=HOST)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def lees(self) -> None:
            plugin.verzoeken.append((self.command, self.path))
            reply = plugin.antwoord(self.path, self.headers.get("Authorization", ""))
            data = json.dumps(reply.body).encode()
            self.send_response(reply.status)
            for name, value in reply.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = lees

    with ThreadingHTTPServer(("localhost", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        peer, port = server.server_address
        plugin = Plugin(f"https://{HOST}:{port}", ca, str(peer))
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield plugin
        finally:
            server.shutdown()
            thread.join()
