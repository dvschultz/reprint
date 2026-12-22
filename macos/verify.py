"""Fail a build when a bundled Mach-O needs a newer Mac or a third-party install."""

from pathlib import Path
import plistlib
import platform
import re
import subprocess
import sys

app = Path(sys.argv[1])
arch = platform.machine()
with (app / "Contents/Info.plist").open("rb") as stream:
    minimum = plistlib.load(stream)["LSMinimumSystemVersion"]
target = tuple(map(int, minimum.split(".")))
binaries = []
for path in (app / "Contents").rglob("*"):
    if not path.is_file() or path.is_symlink():
        continue
    with path.open("rb") as stream:
        if stream.read(4) in (
            b"\xcf\xfa\xed\xfe",
            b"\xca\xfe\xba\xbe",
            b"\xca\xfe\xba\xbf",
        ):
            binaries.append(path)
if not binaries:
    sys.exit("No Mach-O files to check")
for flag in ("-L", "-l"):
    result = subprocess.check_output(
        ["otool", "-arch", arch, flag, *map(str, binaries)], text=True
    )
    seen = set()
    command = None
    for line in result.splitlines():
        if line.endswith(":"):
            current = line.split(" (architecture ")[0].rstrip(":")
            seen.add(current)
        if line.lstrip().startswith("cmd "):
            command = line.split()[1]
        if line.startswith("\t/") and not line.startswith(
            ("\t/usr/lib/", "\t/System/Library/")
        ):
            sys.exit(f"External library in {current} {line}")
        # LC_BUILD_VERSION also includes the compiler's own version.
        field = "version" if command == "LC_VERSION_MIN_MACOSX" else "minos"
        match = re.match(rf"\s+{field} ([0-9]+\.[0-9]+)", line)
        if match and tuple(map(int, match[1].split("."))) > target:
            sys.exit(f"Requires macOS {match[1]} in {current}")
    missing = set(map(str, binaries)) - seen
    if missing:
        sys.exit(f"Missing {arch} in {sorted(missing)[0]}")
print(f"Checked {len(binaries)} bundled binaries for {arch} on macOS {minimum}.")
