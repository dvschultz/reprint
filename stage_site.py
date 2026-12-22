"""Assemble the landing page and downloads from Git HEAD and the three installers."""

from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile


INSTALLERS = ("Reprint.dmg", "Reprint-Intel.dmg", "Reprint-Setup.exe")


class SiteLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        for attr, value in attrs:
            if attr in ("href", "src") and value:
                url = urlsplit(value)
                if url.path and not url.scheme and not url.netloc:
                    self.paths.add(url.path.lstrip("/"))


def stage(root: Path) -> Path:
    installers = [root / "dist" / name for name in INSTALLERS]
    missing = [p.name for p in installers if not p.is_file() or not p.stat().st_size]
    if missing:
        raise ValueError(f"Missing or empty installers in dist/: {', '.join(missing)}")

    build = root / "build"
    build.mkdir(exist_ok=True)
    output = build / "site"
    with TemporaryDirectory(dir=build) as folder:
        # Extract only tracked site files from the exact source ZIP visitors download.
        source = Path(folder) / "Reprint-source.zip"
        subprocess.run(
            ["git", "archive", "--prefix=Reprint/", "-o", str(source), "HEAD"],
            cwd=root, check=True,
        )
        with ZipFile(source) as archive:
            members = [p for p in archive.namelist() if p.startswith("Reprint/site/")]
            archive.extractall(folder, members)
        site = Path(folder) / "Reprint/site"
        source.rename(site / source.name)
        for installer in installers:
            shutil.copyfile(installer, site / installer.name)

        links = SiteLinks()
        links.feed((site / "index.html").read_text(encoding="utf-8"))
        # Compare exact names even when staging on a case-insensitive disk.
        assets = {
            p.relative_to(site).as_posix() for p in site.rglob("*")
            if p.is_file() and p.stat().st_size
        }
        if missing := sorted(links.paths - assets):
            raise ValueError(f"Missing or empty site files: {', '.join(missing)}")

        if output.exists():
            if any(output.iterdir()) and not (output / source.name).is_file():
                raise ValueError(f"Cannot replace unrecognized output folder {output}")
            output.rename(Path(folder) / "previous")
        site.rename(output)
    return output


if __name__ == "__main__":
    try:
        print(f"Ready to serve {stage(Path(__file__).resolve().parent)}")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Could not stage the site. {error}") from error
