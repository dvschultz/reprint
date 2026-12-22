"""Build through windows/build.ps1 on Windows x64."""
from pathlib import Path

root = Path(SPECPATH).parent
work = root / "build/windows"
icon = str(work / "Reprint.ico")
analysis = Analysis(
    [str(root / "windows/launcher.py")],
    pathex=[str(root)],
    binaries=[(str(path), "tools") for path in sorted((work / "tools").iterdir())
              if path.suffix.lower() in {".exe", ".dll"}],
    datas=[
        (str(root / "static"), "static"),
        (str(root / "site/templates/*.pdf"), "site/templates"),
        (str(work / "Notices"), "Notices"),
        (icon, "."),
    ],
    hiddenimports=[
        "pystray._win32", "pystray._util.win32", "windows.smoke",
        "imagecodecs._png", "imagecodecs._tiff",
        "imagecodecs._shared_cython", "imagecodecs._shared",
    ],
    excludes=["tkinter", "pytest", "pystray._xorg", "pystray._darwin", "pystray._gtk", "pystray._appindicator"],
)
exe = EXE(
    PYZ(analysis.pure), analysis.scripts, [],
    name="Reprint", icon=icon, exclude_binaries=True, console=False, upx=False,
)
app = COLLECT(exe, analysis.binaries, analysis.datas, name="Reprint", upx=False)
