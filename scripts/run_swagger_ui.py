from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_BASE_URL = "https://eu.sofarcloud.com/api/openapi"
DEFAULT_SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "sofarcloud"
    / "openapi"
    / "sofarcloud.openapi.yaml"
)


def _swagger_html(spec_path: str, title: str) -> str:
    config = {  # noqa: E501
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
      #custom-req {{ font-family: sans-serif; background: #1b1b1b; color: #e8e8e8; padding: 14px 20px; }}
      #custom-req summary {{ cursor: pointer; font-weight: 600; font-size: 14px; color: #89bf04; user-select: none; }}
      #custom-req .row {{ display: flex; gap: 8px; margin-top: 10px; align-items: flex-start; flex-wrap: wrap; }}
      #custom-req select, #custom-req input, #custom-req textarea {{
        background: #2a2a2a; color: #e8e8e8; border: 1px solid #555; border-radius: 4px;
        padding: 6px 8px; font-size: 13px; font-family: monospace;
      }}
      #custom-req select {{ width: 110px; }}
      #custom-req #cr-path {{ flex: 1; min-width: 220px; }}
      #custom-req textarea {{ width: 100%; min-height: 80px; resize: vertical; }}
      #custom-req button {{
        background: #89bf04; color: #000; border: none; border-radius: 4px;
        padding: 7px 18px; font-weight: 700; cursor: pointer; font-size: 13px; white-space: nowrap;
      }}
      #custom-req button:hover {{ background: #9fd305; }}
      #cr-response {{ margin-top: 10px; }}
      #cr-response pre {{
        background: #111; color: #e8e8e8; padding: 10px; border-radius: 4px;
        overflow-x: auto; font-size: 12px; max-height: 320px; white-space: pre-wrap; word-break: break-all;
      }}
      #cr-status {{ font-size: 12px; margin-bottom: 4px; }}
      #cr-status.ok {{ color: #89bf04; }} #cr-status.err {{ color: #f26861; }}
    </style>
  </head>
  <body>
    <details id="custom-req">
      <summary>&#9654; Custom request</summary>
      <div class="row">
        <select id="cr-method">
          <option>GET</option><option selected>POST</option>
          <option>PUT</option><option>PATCH</option><option>DELETE</option>
        </select>
        <input id="cr-path" type="text" placeholder="/path/to/endpoint  (relative to base URL)" spellcheck="false" />
        <button id="cr-send">Send</button>
      </div>
      <div class="row" style="flex-direction:column;gap:4px">
        <label style="font-size:12px;color:#aaa">Extra headers (one per line, Key: Value)</label>
        <textarea id="cr-headers" placeholder="Content-Type: application/json&#10;Authorization: Bearer ..."></textarea>
      </div>
      <div class="row" style="flex-direction:column;gap:4px">
        <label style="font-size:12px;color:#aaa">Body (JSON)</label>
        <textarea id="cr-body" placeholder='{{"key":"value"}}'></textarea>
      </div>
      <div id="cr-response" hidden>
        <div id="cr-status"></div>
        <pre id="cr-output"></pre>
      </div>
    </details>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-standalone-preset.js"></script>
    <script>
      async function initUI() {{
        const cfg_data = await fetch("/config").then(r => r.json());
        const base = cfg_data.base_url;
        const cfg = Object.assign({json.dumps(config)}, {{
          requestInterceptor: (request) => {{
            let proxyBase;
            try {{ proxyBase = new URL(base); }} catch(e) {{ return request; }}
            let reqUrl;
            try {{ reqUrl = new URL(request.url); }} catch(e) {{ return request; }}
            if (reqUrl.host === proxyBase.host) {{
              request.url = window.location.origin + "/proxy" + reqUrl.pathname.replace(proxyBase.pathname, "") + reqUrl.search;
            }}
            return request;
          }}
        }});
        window.ui = SwaggerUIBundle(cfg);

        document.getElementById("cr-send").addEventListener("click", async () => {{
          const method  = document.getElementById("cr-method").value;
          const path    = document.getElementById("cr-path").value.trim();
          const hdrsRaw = document.getElementById("cr-headers").value.trim();
          const bodyRaw = document.getElementById("cr-body").value.trim();

          if (!path) {{ alert("Enter a path first."); return; }}

          const headers = {{}};
          for (const line of hdrsRaw.split("\\n")) {{
            const sep = line.indexOf(":");
            if (sep > 0) headers[line.slice(0, sep).trim()] = line.slice(sep + 1).trim();
          }}
          if (bodyRaw && !headers["Content-Type"]) headers["Content-Type"] = "application/json";

          const url = "/proxy" + (path.startsWith("/") ? path : "/" + path);
          const opts = {{ method, headers }};
          if (bodyRaw && !["GET","HEAD"].includes(method)) opts.body = bodyRaw;

          const statusEl = document.getElementById("cr-status");
          const outputEl = document.getElementById("cr-output");
          const respDiv  = document.getElementById("cr-response");
          respDiv.hidden = false;
          statusEl.className = "";
          statusEl.textContent = "Sending…";
          outputEl.textContent = "";

          try {{
            const resp = await fetch(url, opts);
            const text = await resp.text();
            statusEl.textContent = `HTTP ${{resp.status}} ${{resp.statusText}}`;
            statusEl.className = resp.ok ? "ok" : "err";
            try {{ outputEl.textContent = JSON.stringify(JSON.parse(text), null, 2); }}
            catch {{ outputEl.textContent = text; }}
          }} catch(e) {{
            statusEl.textContent = "Request failed: " + e.message;
            statusEl.className = "err";
          }}
        }});
      }}
      initUI();
    </script>
  </body>
</html>
"""


def _proxy_request(target_url: str, method: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes, str]:
    req = urllib.request.Request(target_url, data=body or None, method=method.upper())
    for key, value in headers.items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "application/json")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "application/json")


def _guess_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".yml", ".yaml"}:
        return "application/yaml; charset=utf-8"
    if suffix == ".json":
        return "application/json; charset=utf-8"
    return "text/plain; charset=utf-8"


def _build_handler(root: Path, title: str, base_url: str) -> type[BaseHTTPRequestHandler]:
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

        def _handle_proxy(self, method: str) -> None:
            parsed = urlparse(self.path)
            if not (parsed.path.startswith("/proxy/") or parsed.path == "/proxy"):
                self._send_text(405, "Method Not Allowed", "text/plain; charset=utf-8")
                return
            api_path = parsed.path[len("/proxy"):]
            target_url = base_url.rstrip("/") + api_path
            if parsed.query:
                target_url += f"?{parsed.query}"
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length > 0 else b""
            forward_headers: dict[str, str] = {}
            for header in ("Content-Type", "Authorization", "Accept"):
                value = self.headers.get(header)
                if value:
                    forward_headers[header] = value
            status, resp_body, content_type = _proxy_request(target_url, method, body, forward_headers)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)

            if parsed.path == "/config":
                payload = json.dumps({"base_url": base_url}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

            if parsed.path.startswith("/proxy"):
                self._handle_proxy("GET")
                return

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

        def do_POST(self) -> None:  # noqa: N802
            self._handle_proxy("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._handle_proxy("PUT")

        def do_PATCH(self) -> None:  # noqa: N802
            self._handle_proxy("PATCH")

        def do_DELETE(self) -> None:  # noqa: N802
            self._handle_proxy("DELETE")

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
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Base URL the proxy forwards to (default: {DEFAULT_BASE_URL})",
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

    handler = _build_handler(root=root, title=args.title, base_url=args.base_url)
    server = ThreadingHTTPServer((args.host, args.port), handler)

    spec_arg = args.spec
    print("Swagger UI server started")
    print(f"  URL:      http://{args.host}:{args.port}/?path={spec_arg}")
    print(f"  Proxy ->  {args.base_url}")
    print("Press Ctrl+C to stop")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
