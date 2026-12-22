from __future__ import annotations

import argparse
import base64
import hmac
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import urlsplit

from .models import get_chart_spec_schema, parse_quick_dsl
from .renderer import render_chart
from .themes import list_themes


def create_handler(api_key: str = "") -> type[BaseHTTPRequestHandler]:
    """Create HTTP handler class optionally protected by an API key."""

    class ChartAPIHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _check_auth(self) -> bool:
            if not api_key:
                return True
            auth = self.headers.get("Authorization", "")
            x_key = self.headers.get("X-API-Key", "")
            expected_bearer = f"Bearer {api_key}"
            if hmac.compare_digest(auth, expected_bearer) or hmac.compare_digest(x_key, api_key):
                return True
            self._send_json(401, {"error": "Unauthorized"})
            return False

        def do_GET(self) -> None:
            if not self._check_auth():
                return
            route = urlsplit(self.path).path
            if route == "/health":
                self._send_json(200, {"status": "ok", "version": "2.0.1"})
            elif route == "/themes":
                self._send_json(200, {"themes": list_themes()})
            elif route == "/schema":
                self._send_json(200, get_chart_spec_schema())
            else:
                self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            if not self._check_auth():
                return
            route = urlsplit(self.path).path
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length header"})
                return
            if length < 0 or length > 10_000_000:
                self._send_json(400, {"error": "Invalid or oversized Content-Length"})
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8")) if raw else {}
                fmt = str(payload.get("format", "png")).strip().lower()
                if fmt not in ("png", "svg"):
                    self._send_json(400, {"error": f"Unsupported format '{fmt}'. Must be 'png' or 'svg'."})
                    return
                scale = int(payload.get("scale", 2))
                transparent = bool(payload.get("transparent", False))
                as_b64 = bool(payload.get("base64", False))

                if route == "/render":
                    data = render_chart(payload, output_format=fmt, scale=scale, transparent=transparent)
                elif route == "/quick":
                    spec = parse_quick_dsl(
                        str(payload.get("dsl", "")),
                        title=str(payload.get("title", "")),
                        kind=str(payload.get("kind", "flowchart")),
                        theme=str(payload.get("theme", "blueprint")),
                        layout=str(payload.get("layout", "left-right")),
                        arrow_style=str(payload.get("arrow_style", payload.get("arrows", "curved"))),
                    )
                    data = render_chart(spec, output_format=fmt, scale=scale, transparent=transparent)
                else:
                    self._send_json(404, {"error": "Not found"})
                    return

                if as_b64:
                    self._send_json(
                        200,
                        {"format": fmt, "data_base64": base64.b64encode(data).decode("ascii")},
                    )
                else:
                    ctype = "image/svg+xml" if fmt == "svg" else "image/png"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

    return ChartAPIHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-chart-api", description="ai-chart-toolkit REST API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--api-key", default="")
    ns = parser.parse_args(argv)

    server = HTTPServer((ns.host, ns.port), create_handler(ns.api_key))
    print(f"ai-chart-api v2.0.1 listening on http://{ns.host}:{ns.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
