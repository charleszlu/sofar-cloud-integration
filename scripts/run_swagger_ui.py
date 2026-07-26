from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "sofarcloud"
    / "openapi"
    / "sofarcloud.openapi.yaml"
)


def _swagger_html(spec_path: str, title: str) -> str:
    config = {
        "dom_id": "#swagger-ui",
        "url": f"/openapi?path={spec_path}",
        "deepLinking": True,
        "layout": "BaseLayout",
        "persistAuthorization": True,
        "displayRequestDuration": True,
    }

    return f"""<!doctype html>
<html lang=\"en\">
  <head>
    <meta charset=\"utf-8\" />
    <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
    <title>{title}</title>
    <link
      rel=\"stylesheet\"
      href=\"https://unpkg.com/swagger-ui-dist@5/swagger-ui.css\"
    />
    <style>
      html {{ box-sizing: border-box; overflow-y: scroll; }}
      *, *:before, *:after {{ box-sizing: inherit; }}
      body {{ margin: 0; background: #fafafa; }}
    </style>
  </head>
  <body>
    <div id=\"swagger-ui\"></div>
    <script src=\"https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js\"></script>
    <script src=\"https://unpkg.com/swagger-ui-dist@5/swagger-ui-standalone-preset.js\"></script>
    <script>
      window.ui = SwaggerUIBundle({json.dumps(config)});
    </script>
  </body>
</html>
"""


def _guess_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".yml", ".yaml"}:
        return "application/yaml; charset=utf-8"
    if suffix == ".json":
        return "application/json; charset=utf-8"
    return "text/plain; charset=utf-8"


def _build_handler(root: Path, title: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send_text(self, code: int, content: str, content_type: str = "text/html; charset=utf-8") -> None:
            payload = content.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send_file(self, code: int, path: Path) -> None:
            data = path.read_bytes()
            self.send_response(code)
            self.send_header("Content-Type", _guess_content_type(path))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _resolve_spec_path(self) -> Path:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            requested = query.get("path", [""])[0].strip()
            if not requested:
                return DEFAULT_SPEC_PATH

            candidate = Path(requested)
            if not candidate.is_absolute():
                candidate = (root / candidate).resolve()
            else:
                candidate = candidate.resolve()

            try:
                candidate.relative_to(root)
            except ValueError:
                raise FileNotFoundError("Spec path must be inside the workspace")

            return candidate

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)

            if parsed.path == "/":
                query = parse_qs(parsed.query)
                requested = query.get("path", [str(DEFAULT_SPEC_PATH.relative_to(root))])[0]
                self._send_text(200, _swagger_html(requested, title))
                return

            if parsed.path == "/openapi":
                try:
                    spec_path = self._resolve_spec_path()
                except FileNotFoundError as err:
                    self._send_text(404, str(err), "text/plain; charset=utf-8")
                    return

                if not spec_path.exists() or not spec_path.is_file():
                    self._send_text(404, f"Spec file not found: {spec_path}", "text/plain; charset=utf-8")
                    return

                self._send_file(200, spec_path)
                return

            self._send_text(404, "Not Found", "text/plain; charset=utf-8")

        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"[swagger-ui] {self.address_string()} - {fmt % args}")

    return Handler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run local Swagger UI for SofarCloud OpenAPI spec")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Host to bind (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port to bind (default: {DEFAULT_PORT})")
    parser.add_argument(
        "--title",
        default="SofarCloud OpenAPI - Local Swagger UI",
        help="Page title for Swagger UI",
    )
    parser.add_argument(
        "--spec",
        default=str(DEFAULT_SPEC_PATH),
        help=(
            "Path to OpenAPI file. Absolute paths are accepted; relative paths are resolved from the repo root."
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]

    handler = _build_handler(root=root, title=args.title)
    server = ThreadingHTTPServer((args.host, args.port), handler)

    spec_arg = args.spec
    print("Swagger UI server started")
    print(f"  URL: http://{args.host}:{args.port}/?path={spec_arg}")
    print("Press Ctrl+C to stop")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
