"""Start the local control center with python -m modules.control_center.server."""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread

from KITT_Simulator.array_geometry import MIC_POSITIONS
from .controls import Controls
from .devices import discover
from .track import PositionTrack, recording_track


PORT = 5555
HERE = Path(__file__).resolve().parent
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/calibration.json": ("calibration.json", "application/json"),
    "/motion.js": ("motion.js", "text/javascript; charset=utf-8"),
    "/console.js": ("console.js", "text/javascript; charset=utf-8"),
    "/console.css": ("console.css", "text/css; charset=utf-8"),
    "/field.js": ("field.js", "text/javascript; charset=utf-8"),
}


class ControlCenterServer(ThreadingHTTPServer):
    allow_reuse_address = False


class ControlCenterHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        host = self.headers.get("Host", "")
        # Chrome can open the same dashboard using either localhost or 127.0.0.1.
        local = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        # print(host, local)
        if (host not in local or self.headers.get("Origin") != f"http://{host}"
                or self.headers.get_content_type() != "application/json"):
            self.send_error(403)
            return
        if self.path != "/api/control":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            # print(self.path, length)
            if not 0 < length <= 32000:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length))
            # print(self.path, type(data).__name__)
            if self.server.status["live"] and data.get("action") == "connect":
                raise ValueError("The live localization session already controls the beacon.")
            result = self.server.controls.command(data)
            code = 200
        except Exception as error:
            result = {"error": str(error)}
            code = 400
            # print(self.path, code)
        # Content-Length counts bytes. Encode the JSON first so a non-ASCII device name
        # has the right response length.
        body = json.dumps(result).encode()
        # print(code, len(body))
        # print(self.path, code, len(body))
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/status":
            body = json.dumps(self.server.status).encode("utf-8")
            content_type = "application/json"
        elif self.path == "/calibration.json":
            body = json.dumps(self.server.layouts).encode()
            content_type = "application/json"
        elif self.path == "/api/devices":
            body = json.dumps(discover()).encode()
            content_type = "application/json"
        elif self.path == "/api/track":
            body = json.dumps(self.server.track.snapshot()).encode()
            content_type = "application/json"
        elif self.path == "/api/replay":
            body = json.dumps(self.server.replay).encode()
            # print(len(self.server.replay), len(body))
            content_type = "application/json"
        elif self.path in FILES:
            filename, content_type = FILES[self.path]
            body = (HERE / filename).read_bytes()
            # print(filename, content_type, len(body))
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
        if self.path not in ("/api/status", "/api/track", "/api/control"):
            super().log_message(format, *args)


def main():
    parser = argparse.ArgumentParser(description="Preview the KITT control center.")
    parser.add_argument("--port", type=int, choices=[PORT], default=PORT,
                        help="Fixed local control center port")
    parser.add_argument("--live", action="store_true", help="Connect the car beacon and microphone array")
    parser.add_argument("--mic-layout", choices=["preset", "fitted"], default="preset")
    args = parser.parse_args()
    # print(args.port, args.live, args.mic_layout)
    # utf-8-sig also handles a calibration file saved with a byte-order mark at the
    # start.
    layouts = json.loads((HERE / "calibration.json").read_text(encoding="utf-8-sig"))
    # Preview the preset layout on its own.
    # preview = layouts['preset']
    # print(len(preview), preview[0])
    try:
        listener = ControlCenterServer(("127.0.0.1", PORT), ControlCenterHandler)
        # print(listener.server_address, PORT)
    except OSError as error:
        parser.exit(1, f"Cannot open port {PORT}: {error}. Check http://127.0.0.1:{PORT}/\n")
    with listener as server:
        server.track = PositionTrack()
        layouts["preset"] = MIC_POSITIONS.tolist()
        server.layouts = layouts

        # All dashboard requests share this controller so two tabs cannot each claim the car.
        server.controls = Controls(server.track)
        server.replay = recording_track()
        # print(args.mic_layout, len(server.replay))
        server.status = {
            "live": args.live,
            "mic_layout": args.mic_layout,
            "field_size_cm": 460,
            "position_cm": {"x": 196.5, "y": 191.5},
            "connection": "Offline",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        print(f"KITT control center at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            if args.live:
                from ..manager.manager import Manager
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    Manager(mic_positions=layouts[args.mic_layout], source_height=27).run(
                        on_position=server.track.append
                    )
                finally:
                    server.shutdown()
                    worker.join()
            else:
                server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with server.controls.lock:
                server.controls.disconnect()


if __name__ == "__main__":
    main()
