"""Local test controller and HTTP endpoints. Only one acquisition at a time."""
import json
import re
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from lslbench import summary
from lslbench.lessons import LESSONS, lesson
from lslbench.bench import execute
from lslbench.settings import BASE, read_config, validate


def run_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6]


class Controller:
    def __init__(self, cfg, directory):
        self.cfg = cfg
        self.directory = directory
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.state = {"phase": "idle"}
        self.worker = None
        self.closing = False

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def reports(self):
        items = []
        for f in sorted(self.directory.glob("*/index.json"), reverse=True):
            if re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{6}", f.parent.name):
                try:
                    items.append(dict(json.loads(f.read_text(encoding="utf-8")), id=f.parent.name))
                except (ValueError, OSError, TypeError):
                    continue
        return items

    def start(self, cfg):
        cfg = validate(cfg)
        with self.lock:
            if self.closing or self.worker and self.worker.is_alive():
                raise ValueError("Wait for the previous test to finish.")
            self.cancel.clear()
            key = run_id()
            self.cfg = cfg
            self.state = dict(phase="running", id=key, progress=0, message="Preparing acquisition")
            self.worker = threading.Thread(target=self._run, args=(cfg, key))
            self.worker.start()
            return self.snapshot()

    def stop(self):
        with self.lock:
            if self.state["phase"] == "running":
                self.state.update(phase="stopping", message="Closing connections")
                self.cancel.set()
            return self.snapshot()

    def close(self):
        with self.lock:
            self.closing = True
            self.stop()
        if self.worker:
            self.worker.join()

    def _run(self, cfg, key):
        def progress(i, total, fraction, message):
            with self.lock:
                if self.state["phase"] == "running":
                    self.state.update(progress=(i - 1 + fraction) / total,
                                      message=f"Trial {i}/{total} · {message}")

        try:
            result = execute(cfg, self.directory / key, self.cancel, progress)
            with self.lock:
                self.state.update(phase="done", status=result["decision"], progress=1,
                                  closed=all(c.get("cleanup") == "clean"
                                             for c in result["cases"] + result["retests"]))
        except Exception as exc:
            with self.lock:
                self.state.update(phase="error", message=str(exc))


ASSETS = {"index.html": "text/html", "bench.css": "text/css", "app.js": "text/javascript",
          "senders.js": "text/javascript",
          "inter.woff2": "font/woff2", "icon.svg": "image/svg+xml"}
DOWNLOADS = {"summary.html": "text/html", "report.html": "text/html", "metrics.json": "application/json",
             "metrics.csv": "text/csv", "config.json": "application/json"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def reply(self, body, mime="application/json", status=200, name=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        return self.headers.get("Host", "") in {
            f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        target = urlsplit(self.path)
        path = target.path
        ctrl = self.server.ctrl
        asset = path[1:] if path != "/" else "index.html"
        if asset == "index.html":
            web = BASE / "web"
            page = (web / asset).read_text(encoding="utf-8")
            timing = (web / "timing.html").read_text(encoding="utf-8")
            return self.reply(page.replace("<!--TIMING-->", timing).encode(), "text/html")
        if path == "/api/defaults":
            return self.reply(read_config())
        if asset in ASSETS:
            return self.reply((BASE / "web" / asset).read_bytes(), ASSETS[asset])
        if path == "/api/lessons":
            return self.reply({key: dict(title=title, description=description, config=lesson(key))
                               for key, (title, description) in LESSONS.items()})
        if path == "/api/config":
            return self.reply(ctrl.cfg)
        if path == "/api/state":
            return self.reply(ctrl.snapshot())
        if path == "/api/reports":
            return self.reply(ctrl.reports())
        if path == "/summary.html":
            query = parse_qs(target.query)
            ids = list(dict.fromkeys(query.get("id", [])))
            known = {item["id"] for item in ctrl.reports()}
            if not ids or not all(key in known for key in ids):
                return self.send_error(400, "Select one or more completed reports.")
            try:
                runs = [summary.load_run(ctrl.directory / key) for key in ids]
                content = summary.standalone(runs)
            except (KeyError, OSError, ValueError, TypeError):
                return self.send_error(400, "Could not read the selected results.")
            name = "LSL-summary.html" if "download" in query else None
            return self.reply(content.encode(), "text/html", name=name)
        if path == "/api/discover":
            try:
                from lslbench.reception import discover
                return self.reply(discover())
            except Exception as exc:
                return self.reply({"error": str(exc)}, status=400)
        match = re.fullmatch(r"/runs/(\d{8}-\d{6}-[a-f0-9]{6})/([a-z.]+)", path)
        if match and match[2] in DOWNLOADS:
            file = ctrl.directory / match[1] / match[2]
            if file.is_file():
                name = match[1] + "-" + file.name if target.query == "download" else None
                return self.reply(file.read_bytes(), DOWNLOADS[file.name], name=name)
        self.send_error(404)

    def do_POST(self):
        # A non-simple header plus strict Host checks prevent cross-site starts/stops.
        if not self.allowed() or self.headers.get("X-Bench") != "1":
            return self.send_error(403)
        ctrl = self.server.ctrl
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 131072:
                raise ValueError("Configuration file too large.")
            payload = json.loads(self.rfile.read(size) or b"{}")
            if self.path == "/api/run":
                return self.reply(ctrl.start(payload))
            if self.path == "/api/validate":
                return self.reply(validate(payload))
            if self.path == "/api/stop":
                return self.reply(ctrl.stop())
            if self.path == "/api/exit":
                ctrl.close()
                self.reply({"ok": True})
                return self.server.shutdown()
            self.send_error(404)
        except (ValueError, TypeError, RecursionError) as exc:
            self.reply({"error": str(exc)}, status=400)


def serve(cfg, directory, port, browser):
    import pylsl  # Validate the runtime library before showing the ready state.
    ctrl = Controller(cfg, directory)
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.ctrl = ctrl
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"LSL Bench | liblsl {pylsl.library_version()} | {url}\nResults in {directory}", flush=True)
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            pass
        finally:
            ctrl.close()
