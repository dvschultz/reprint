"""Start Reprint's local server and control it from the Windows notification area."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
from threading import Event, Thread
import traceback


@contextmanager
def running_server():
    # Load the application after setting up smoke logging on windowless builds.
    from app import ReprintServer
    import jobs

    with ReprintServer(0, jobs) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def activation_event(name=r"Local\com.derrickschultz.reprint.Open"):
    """A second Start menu launch wakes the existing app in this Windows session."""
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    api.CreateEventW.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.WaitForSingleObject.restype = wintypes.DWORD
    api.SetEvent.argtypes = api.CloseHandle.argtypes = [wintypes.HANDLE]

    # The first launch starts signalled. A successful wait resets the event.
    event = api.CreateEventW(None, False, True, name)
    if not event:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            if not api.SetEvent(event):
                raise ctypes.WinError(ctypes.get_last_error())
            yield None
        else:
            def wait():
                result = api.WaitForSingleObject(event, 250)
                if result == 0xFFFFFFFF:
                    raise ctypes.WinError(ctypes.get_last_error())
                return result == 0  # WAIT_OBJECT_0
            yield wait
    finally:
        api.CloseHandle(event)


def alert(text, *, confirm=False):
    # Bring the prompt forward with "No" selected for destructive actions.
    flags = 0x10000 | (0x134 if confirm else 0x10)
    return ctypes.windll.user32.MessageBoxW(None, text, "Reprint", flags) == 6


def allow_quit(server):
    # Serialize the decision with /api/start, including requests from other tabs.
    if not server.source_lock.acquire(blocking=False):
        alert("A video is loading. Try quitting again when it finishes.")
        return False
    try:
        if server.exporting() and not alert(
            "An export is running. Cancel the export and quit Reprint?", confirm=True
        ):
            return False
        server.closing = True
        return True
    finally:
        server.source_lock.release()


def tray(server, url, wait):
    import pystray
    from PIL import Image

    root = Path(sys._MEIPASS)
    stopping = Event()

    def show():
        try:
            os.startfile(url)
        except OSError:
            alert(f"Open this address in your browser:\n{url}")

    def setup(icon):
        try:
            icon.visible = True
            while not stopping.is_set():
                if wait() and not stopping.is_set():
                    show()
        except Exception as error:
            alert(f"Could not open the Reprint tray icon.\n{error}")
            icon.stop()

    def quit_app(icon):
        if allow_quit(server):
            stopping.set()
            icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open Reprint in Browser", show, default=True),
        pystray.MenuItem("Third-Party Notices", lambda: os.startfile(root / "Notices")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Reprint", quit_app),
    )
    with Image.open(root / "Reprint.ico") as image:
        try:
            pystray.Icon("Reprint", image, "Reprint", menu).run(setup)
        finally:
            stopping.set()


def main(args):
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")

    if args[:1] == ["--smoke-test"]:
        if len(args) != 2:
            return 2
        with Path(args[1]).open("w", encoding="utf-8", buffering=1) as log:
            try:
                from windows.smoke import check

                with running_server() as (_, url):
                    check(url, log, activation_event)
                print("PASS", file=log)
                return 0
            except Exception:
                traceback.print_exc(file=log)
                return 1

    try:
        with activation_event() as wait:
            if wait:
                with running_server() as (server, url):
                    tray(server, url, wait)
    except Exception as error:
        alert(f"Could not run Reprint.\n{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
