"""Run the Reprint web app on the local machine."""

import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from urllib.parse import unquote
from uuid import uuid4
import webbrowser
import presets


STATIC = Path(__file__).resolve().parent / "static"
TEMPLATES = STATIC.parent / "site" / "templates"
TEMPLATE_FILES = {
    f"/templates/{name}": TEMPLATES / name
    for name in ("direct-anim-16mm_v3.pdf", "direct-anim-35mm-4perf_v3.pdf")
}
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/preview.js": ("preview.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def _windows_picker(kind):
    # Use only fixed PowerShell statements. The selected path travels back as UTF-8.
    if kind == "video":
        setup = """$dialog = [System.Windows.Forms.OpenFileDialog]::new()
$dialog.Title = 'Choose a video for Reprint'"""
        field = "FileName"
    else:
        setup = """$dialog = [System.Windows.Forms.FolderBrowserDialog]::new()
$dialog.Description = 'Choose an output folder for Reprint'"""
        field = "SelectedPath"
    script = f"""$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$owner = [System.Windows.Forms.Form]::new()
$owner.TopMost = $true
{setup}
if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {{
    [Console]::Write($dialog.{field})
}}"""
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows"),
                      "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-STA", "-Command", script],
        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def pick_path(kind):
    if kind not in ("video", "folder"):
        raise ValueError("Choose a video or an output folder.")
    if sys.platform == "win32":
        result = _windows_picker(kind)
    elif sys.platform == "darwin":
        result = _mac_picker(kind)
    else:
        raise ValueError("The file picker is available on macOS and Windows. Paste the path instead.")
    if result.returncode:
        raise ValueError("Could not open the file picker. Paste the path instead.")
    return result.stdout.removesuffix("\n")


def _mac_picker(kind):
    # Only the two fixed dialogs below can run. Paths never enter the script.
    choice = ('choose file with prompt "Choose a video for Reprint"' if kind == "video"
              else 'choose folder with prompt "Choose an output folder for Reprint"')
    script = f'''activate
try
    return POSIX path of ({choice})
on error number -128
    return ""
end try'''
    return subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True)


def _windows_reserved(name):
    # Block drive-relative paths, alternate streams, device names and Win32 aliases.
    stem = name.split(".", 1)[0].rstrip(" ").upper()
    return (name.endswith((".", " ")) or any(c in '<>:"|?*' for c in name)
            or stem in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
            or re.fullmatch(r"(COM|LPT)[1-9¹²³]", stem))


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, format, *args):
        if sys.stderr is not None:  # Windowed PyInstaller builds have no console.
            super().log_message(format, *args)

    def log_request(self, code="-", size="-"):
        # Frequent status polls shouldn't flood the terminal.
        if code != 200:
            super().log_request(code, size)

    def send_body(self, status, mime, body):
        self.send_response(status)
        if mime.startswith("text/") or mime == "application/json":
            mime += "; charset=utf-8"
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", (
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ))
        self.end_headers()
        self.wfile.write(body)

    def reply(self, status, data):
        self.send_body(status, "application/json", json.dumps(data).encode())

    def body_length(self, mime):
        if self.headers.get_content_type() != mime:
            raise ValueError(f"Expected {mime}.")
        if "Transfer-Encoding" in self.headers or len(self.headers.get_all("Content-Length", [])) != 1:
            raise ValueError("Expected a single Content-Length.")
        return int(self.headers["Content-Length"])

    def read_data(self):
        length = self.body_length("application/json")
        if not 0 < length <= 64 * 1024:
            raise ValueError("Expected a JSON request of at most 64 KiB.")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def handle_route(self):
        # Loopback binding alone doesn't prevent requests from a foreign website.
        host = self.headers.get("Host")
        port = self.server.server_port
        if (self.headers.get_all("Host") != [host]
                or host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                or self.headers.get_all("Origin", []) not in ([], [f"http://{host}"])):
            return self.reply(403, {"error": "Use the local Reprint address."})

        route = self.path.partition("?")[0]
        if self.command == "GET" and route in ASSETS:
            name, mime = ASSETS[route]
            return self.send_body(200, mime, (STATIC / name).read_bytes())
        if self.command == "GET" and route in TEMPLATE_FILES:
            return self.send_body(200, "application/pdf", TEMPLATE_FILES[route].read_bytes())
        if self.headers.get("X-Reprint") != "1":
            return self.reply(403, {"error": "Expected a request from Reprint."})
        action = self.server.routes.get((self.command, route))
        try:
            if self.command == "POST" and route == "/api/drop":
                length = self.body_length("application/octet-stream")
                name = unquote(self.headers.get("X-Filename", ""), errors="strict")
                data = self.server.receive_video(name, length, self.rfile)
            elif action:
                data = action(self.read_data()) if self.command == "POST" else action()
            else:
                return self.reply(404, {"error": "Unknown endpoint."})
        except (ValueError, OSError, RecursionError) as error:
            return self.reply(400, {"error": str(error)})
        except RuntimeError as error:
            return self.reply(409, {"error": str(error)})
        try:
            self.reply(200, data or {})
        except OSError:
            # A browser can cancel during inspection, after sending the entire file.
            if route == "/api/drop":
                self.server.discard(data)

    do_GET = do_POST = handle_route


class ReprintServer(ThreadingHTTPServer):
    def __init__(self, port, jobs):
        super().__init__(("127.0.0.1", port), Handler)
        self.manager = jobs.JobManager()
        self.inspect_video = jobs.inspect_video
        self.thumbnails = jobs.thumbnails
        self.preview_slots = BoundedSemaphore(2)
        self.preview_readers = Counter()
        self.source_lock = Lock()
        self.closing = False
        self.drop_dir = self.drop_id = self.drop_path = None
        self.routes = {
            ("GET", "/api/config"): jobs.config,
            ("GET", "/api/status"): self.manager.status,
            ("POST", "/api/inspect"): self.inspect_video,
            ("POST", "/api/preview"): self.preview,
            ("GET", "/api/presets"): presets.load,
            ("POST", "/api/presets"): presets.change,
            ("POST", "/api/start"): self.start,
            ("POST", "/api/discard"): self.discard,
            ("POST", "/api/cancel"): lambda data: self.manager.cancel(data.get("job_id")),
            ("POST", "/api/reveal"): lambda data: self.manager.reveal(data.get("job_id")),
            ("POST", "/api/pick"): lambda data: {"path": pick_path(data.get("kind"))},
        }

    def exporting(self):
        return self.manager.status()["phase"] not in ("idle", "done", "error", "cancelled")

    def receive_video(self, name, length, stream):
        if (not name.strip() or name in (".", "..") or "/" in name or "\\" in name
                or any(ord(c) < 32 for c in name) or sys.platform == "win32" and _windows_reserved(name)):
            raise ValueError("Drop a single video with a valid filename.")
        if length <= 0:
            raise ValueError("The dropped file is empty.")
        # Serialize replacement with start, including requests from other tabs.
        if not self.source_lock.acquire(timeout=1):
            raise RuntimeError("Another video is loading.")
        try:
            if self.closing or self.exporting():
                raise RuntimeError("Wait for the current export to finish.")
            folder = TemporaryDirectory(prefix="reprint-drop-")
            path = Path(folder.name) / name
            try:
                if shutil.disk_usage(folder.name).free < length + 1024**3:
                    raise ValueError("Not enough temporary disk space. Paste the video path instead.")
                with path.open("xb") as target:
                    while length:
                        chunk = stream.read(min(length, 1024**2))
                        if not chunk or self.closing:
                            raise ValueError("The video transfer was interrupted.")
                        target.write(chunk)
                        length -= len(chunk)
                info = self.inspect_video({"path": str(path)})
            except Exception:
                folder.cleanup()
                raise
            self.clear_drop()
            self.drop_dir, self.drop_path, self.drop_id = folder, path, uuid4().hex
            return {**info, "path": name, "drop_id": self.drop_id}
        finally:
            self.source_lock.release()

    def clear_drop(self):
        if self.drop_dir:
            if self.drop_dir not in self.preview_readers:
                self.drop_dir.cleanup()
            self.drop_dir = self.drop_path = self.drop_id = None

    def discard(self, data):
        with self.source_lock:
            if self.drop_id and data.get("drop_id") == self.drop_id and not self.exporting():
                self.clear_drop()

    def resolve_source(self, data):
        if self.closing:
            raise RuntimeError("Reprint is stopping.")
        if "drop_id" in data:
            if not self.drop_id or data["drop_id"] != self.drop_id:
                raise ValueError("This video is no longer available. Drop it again.")
            data["path"] = str(self.drop_path)

    def preview(self, data):
        if not self.preview_slots.acquire(timeout=5):
            raise RuntimeError("Preview busy. Try again.")
        folder = None
        try:
            with self.source_lock:
                self.resolve_source(data)
                if "drop_id" in data:
                    # Windows cannot unlink a video while FFmpeg is reading it.
                    folder = self.drop_dir
                    self.preview_readers[folder] += 1
            return self.thumbnails(data)
        finally:
            self.preview_slots.release()
            if folder:
                with self.source_lock:
                    self.preview_readers[folder] -= 1
                    if not self.preview_readers[folder]:
                        del self.preview_readers[folder]
                        if self.drop_dir is not folder:
                            folder.cleanup()

    def start(self, data):
        with self.source_lock:
            self.resolve_source(data)
            return self.manager.start(data)

    def server_close(self):
        super().server_close()
        if hasattr(self, "manager"):
            self.closing = True
            with self.source_lock:
                self.manager.shutdown()
                self.clear_drop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="local TCP port (default 8765)")
    parser.add_argument("--no-open", action="store_true", help="do not open a browser")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")

    import jobs

    try:
        server = ReprintServer(args.port, jobs)
    except OSError as error:
        parser.error(f"Could not listen on port {args.port}. {error}. Try --port 0 for a free port.")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Reprint is running at {url}  Press Ctrl+C to stop.", flush=True)
        try:
            if not args.no_open:
                webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
