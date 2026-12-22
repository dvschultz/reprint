# Run through macos/build.sh from the repository root.
import os
from pathlib import Path

root = Path(SPECPATH).parent
work = Path(os.environ["REPRINT_BUILD_DIR"])
sign = os.environ.get("REPRINT_SIGN_IDENTITY") or None
a = Analysis(
    [str(root / "macos/launcher.py")],
    pathex=[str(root)],
    binaries=[(str(work / "ffmpeg-9.1" / name), "tools") for name in ("ffmpeg", "ffprobe")],
    datas=[
        (str(root / "static"), "static"),
        (str(root / "site/templates/*.pdf"), "site/templates"),
        (str(work / "Notices"), "Notices"),
    ],
    hiddenimports=["imagecodecs." + name for name in ("_png", "_tiff", "_shared_cython", "_shared")],
    excludes=["tkinter", "pytest", "pydoc", "unittest.mock"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="Reprint",
    console=False, target_arch=os.environ["REPRINT_ARCH"], codesign_identity=sign,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Reprint")
app = BUNDLE(
    coll, name="Reprint.app", icon=str(work / "Reprint.icns"),
    bundle_identifier="com.derrickschultz.reprint",
    info_plist={
        "CFBundleShortVersionString": "0.1.0",
        "CFBundleVersion": "1",
        "LSMinimumSystemVersion": os.environ["MACOSX_DEPLOYMENT_TARGET"],
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "Derrick Schultz",
    },
)
