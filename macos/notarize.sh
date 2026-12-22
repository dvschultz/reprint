#!/bin/bash
# Run only for a release authorized for submission to Apple.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${APPLE_KEYCHAIN_PROFILE:?Set APPLE_KEYCHAIN_PROFILE to the saved notarytool profile name.}"
case "${REPRINT_ARCH:-$(uname -m)}" in
  arm64) image=dist/Reprint.dmg ;;
  x86_64) image=dist/Reprint-Intel.dmg ;;
  *) echo "REPRINT_ARCH must be arm64 or x86_64." >&2; exit 1 ;;
esac
codesign --verify --strict --verbose "$image"
codesign -dvv "$image" 2>&1 | grep '^Authority=Developer ID Application:'
xcrun notarytool submit "$image" --keychain-profile "$APPLE_KEYCHAIN_PROFILE" --wait --no-progress
xcrun stapler staple "$image"
xcrun stapler validate "$image"
spctl --assess --type open --context context:primary-signature -vv "$image"
