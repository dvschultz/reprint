"""Fail a build when a bundled Mach-O needs a newer Mac or a third-party install."""

from pathlib import Path
import re
import subprocess
import sys

app = Path(sys.argv[1])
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
        ["otool", "-arch", "arm64", flag, *map(str, binaries)], text=True
    )
    for line in result.splitlines():
        if line.endswith(":"):
            current = line
        if line.startswith("\t/") and not line.startswith(
            ("\t/usr/lib/", "\t/System/Library/")
        ):
            sys.exit(f"External library in {current} {line}")
        match = re.match(r"\s+minos ([0-9]+\.[0-9]+)", line)
        if match and tuple(map(int, match[1].split("."))) > (14, 0):
            sys.exit(f"Requires macOS {match[1]} in {current}")
print(f"Checked {len(binaries)} bundled binaries.")
