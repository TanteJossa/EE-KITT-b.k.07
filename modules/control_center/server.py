"""Start the local control center with python -m modules.control_center.server."""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/calibration.json": ("calibration.json", "application/json"),
    "/field.js": ("field.js", "text/javascript; charset=utf-8"),
}


class ControlCenterHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/status":
            body = json.dumps(self.server.status).encode("utf-8")
            content_type = "application/json"
        elif self.path in FILES:
            filename, content_type = FILES[self.path]
            body = (HERE / filename).read_bytes()
        else:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        if self.path != "/api/status":
            super().log_message(format, *args)


def main():
    parser = argparse.ArgumentParser(description="Preview the KITT control center.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), ControlCenterHandler) as server:
        server.status = {
            "field_size_cm": 460,
            "position_cm": {"x": 196.5, "y": 191.5},
            "connection": "Offline",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        print(f"KITT control center at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
