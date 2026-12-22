#!/bin/bash
# Create a self-contained local app. Signing with a Developer ID is opt-in.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin ]]; then
  echo "Run on a Mac with Xcode Command Line Tools and uv installed." >&2
  exit 1
fi
export REPRINT_ARCH="${REPRINT_ARCH:-$(uname -m)}"
case "$REPRINT_ARCH" in
  arm64)
    [[ "$(uname -m)" == arm64 ]] || { echo "Use an Apple Silicon Mac for arm64." >&2; exit 1; }
    build="$PWD/build/mac"
    image=Reprint.dmg
    runtime=3.13.11
    platform=aarch64-apple-darwin
    export MACOSX_DEPLOYMENT_TARGET=14.0
    ;;
  x86_64)
    arch -x86_64 /usr/bin/true || { echo "Intel builds require an Intel Mac or Rosetta." >&2; exit 1; }
    build="$PWD/build/mac-intel"
    image=Reprint-Intel.dmg
    runtime=cpython-3.13.11-macos-x86_64-none
    platform=x86_64-apple-darwin
    export MACOSX_DEPLOYMENT_TARGET=12.0
    ;;
  *) echo "REPRINT_ARCH must be arm64 or x86_64." >&2; exit 1 ;;
esac
export REPRINT_BUILD_DIR="$build"
unset REPRINT_SIGN_IDENTITY
if [[ "$#" == 2 && "$1" == "--identity" && -n "$2" ]]; then
  export REPRINT_SIGN_IDENTITY="$2"
elif [[ "$#" != 0 ]]; then
  echo "Usage: ./macos/build.sh [--identity 'Developer ID Application: ...']" >&2
  exit 1
fi

mkdir -p "$build" dist
export PYINSTALLER_CONFIG_DIR="$build/cache"
if [[ ! -x "$build/venv/bin/python" ]]; then
  uv venv --managed-python --python "$runtime" "$build/venv"
fi
python="$build/venv/bin/python"
uv export --locked --no-dev --no-emit-project --output-file "$build/runtime.txt" >/dev/null
uv pip install --python "$python" --python-platform "$platform" --only-binary=:all: \
  -r "$build/runtime.txt" pyinstaller==6.22.3 pyinstaller-hooks-contrib==2026.11 pyobjc-framework-Cocoa==13.1

(
  cd "$build"
  archive=ffmpeg-9.1.tar.xz
  if [[ ! -f "$archive" ]]; then
    curl -fLsS --retry 2 "https://ffmpeg.org/releases/$archive" -o "$archive.download"
    mv "$archive.download" "$archive"
  fi
  echo "1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433  $archive" | shasum -a 256 -c -
  if [[ ! -x ffmpeg-9.1/ffmpeg || ! -x ffmpeg-9.1/ffprobe || ../../macos/ffmpeg.sh -nt ffmpeg-9.1/ffmpeg ]]; then
    tar -xf "$archive"
    cd ffmpeg-9.1
    echo "Building FFmpeg (once, takes several minutes). See $build/compile.log."
    ../../../macos/ffmpeg.sh > ../compile.log 2>&1 || { tail -40 ../compile.log; exit 1; }
  fi
)

"$python" macos/resources.py
"$python" -m PyInstaller --noconfirm --workpath "$build/work" --distpath "$build/output" macos/Reprint.spec
app="$build/output/Reprint.app"
if [[ "$REPRINT_ARCH" == x86_64 && -n "${REPRINT_SIGN_IDENTITY:-}" ]]; then
  # Intel PyObjC needs libffi closures. Scope the exception to the launcher,
  # leaving the nested video tools and libraries signed as built.
  codesign --force --timestamp --options runtime --sign "$REPRINT_SIGN_IDENTITY" \
    --entitlements macos/intel.entitlements "$app"
fi
codesign --verify --strict --deep --verbose=1 "$app"
"$python" macos/verify.py "$app"
# Run the bundled program without Homebrew, uv, a system Python, or a browser.
env -i HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" PATH=/usr/bin:/bin:/usr/sbin:/sbin \
  "$python" -c 'import subprocess, sys; subprocess.run(sys.argv[1:], check=True, timeout=180)' \
  "$app/Contents/MacOS/Reprint" --smoke-test
echo "Packaged PDF and TIFF tests passed."

staging="$(mktemp -d "$build/stage.XXXXXX")"
trap 'rm -rf "$staging"' EXIT
ditto "$app" "$staging/Reprint.app"
ln -s /Applications "$staging/Applications"
hdiutil create -quiet -ov -volname Reprint -format UDZO -fs HFS+ -srcfolder "$staging" "$build/Reprint.dmg"
if [[ -n "${REPRINT_SIGN_IDENTITY:-}" ]]; then
  codesign --force --timestamp --sign "$REPRINT_SIGN_IDENTITY" "$build/Reprint.dmg"
  codesign --verify --verbose "$build/Reprint.dmg"
fi
hdiutil verify -quiet "$build/Reprint.dmg"
mv -f "$build/Reprint.dmg" "dist/$image"
echo "Ready: dist/$image"
