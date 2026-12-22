"""Exercise the landing page without needing a release build."""

import json
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

import pytest

from stage_site import INSTALLERS, SiteLinks, stage


def test_vercel_downloads_match_release_assets():
    site = Path(__file__).resolve().parent / "site"
    links = SiteLinks()
    links.feed((site / "index.html").read_text(encoding="utf-8"))
    redirects = json.loads((site / "vercel.json").read_text(encoding="utf-8"))["redirects"]
    assert {link for link in links.paths if not (site / link).is_file()} == set(INSTALLERS)
    assert {r["source"]: r["destination"] for r in redirects} == {
        f"/{name}": f"https://github.com/dvschultz/reprint/releases/latest/download/{name}"
        for name in INSTALLERS
    }


def test_missing_installers_leave_existing_output_alone(tmp_path):
    previous = tmp_path / "build/site/index.html"
    previous.parent.mkdir(parents=True)
    previous.write_text("previous")
    with pytest.raises(ValueError, match="Missing or empty installers") as error:
        stage(tmp_path)
    assert all(name in str(error.value) for name in INSTALLERS)
    assert previous.read_text() == "previous"


def test_stage_downloads_from_git(tmp_path):
    repo = Path(__file__).resolve().parent
    if not (repo / ".git").exists() or not shutil.which("git"):
        pytest.skip("Staging needs a Git checkout")
    subprocess.run(
        ["git", "clone", "--quiet", "--shared", "--no-checkout", repo, tmp_path],
        check=True,
    )
    (tmp_path / "dist").mkdir()
    for name in INSTALLERS:
        (tmp_path / "dist" / name).write_bytes(name.encode())

    site = stage(tmp_path)
    assert site == tmp_path / "build/site"
    for name in INSTALLERS:
        assert (site / name).read_bytes() == name.encode()
        assert not (site / name).is_symlink()
    with ZipFile(site / "Reprint-source.zip") as archive:
        assert "Reprint/app.py" in archive.namelist()
        for pdf in ("direct-anim-16mm_v3.pdf", "direct-anim-35mm-4perf_v3.pdf"):
            assert (site / "templates" / pdf).read_bytes() == archive.read("Reprint/site/templates/" + pdf)
