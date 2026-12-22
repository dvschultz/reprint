"""Named local recipes shared across ports. Never save clip paths or trim ranges."""
import json
import os
from pathlib import Path
import sys
from threading import Lock

import jobs


def presets_file():
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path.home() / "Library" / "Application Support"
    return base / "Reprint" / "presets.json"


FILE = presets_file()
_LOCK = Lock()
_FIELDS = {"mode", "film", "perf", "fit", "step", "preset", "format", "dpi", "keep", "printer",
           "optimize", "rows", "columns", "left", "top", "item_width", "item_height", "page_width",
           "page_height", "start_count"}


def load():
    if not FILE.is_file():
        return {}
    entries = json.loads(FILE.read_text(encoding="utf-8"))
    if not isinstance(entries, dict):
        raise ValueError("Could not read saved settings.")
    return entries


def change(data):
    name = data.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("Name your settings using up to 64 characters.")
    name = name.strip()
    with _LOCK:
        entries = load()
        if data.get("delete") is True:
            entries.pop(name, None)
        else:
            values = data.get("settings")
            if not isinstance(values, dict):
                raise ValueError("Invalid settings.")
            settings = {k: v for k, v in values.items() if k in _FIELDS}
            jobs.sheet(settings)
            jobs.choice(settings, "format", ["pdf", "tiff"])
            jobs.integer(settings, "dpi", 600, 1200, 72)
            jobs.integer(settings, "step", 1, 10000)
            for key in ("printer", "optimize", "keep"):
                if key in settings and type(settings[key]) is not bool:
                    raise ValueError(f"Invalid {key}.")
            if name in entries and data.get("replace") is not True:
                raise ValueError("That name is already saved.")
            entries[name] = settings
        FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(entries, indent=2, allow_nan=False), encoding="utf-8")
        temp.replace(FILE)
        return entries
