# Reprint for Mac

## Install

1. On an Apple Silicon Mac running macOS 14 or later, open **Reprint.dmg**.
2. Drag **Reprint** to **Applications** and eject the disk image.
3. Open **Reprint** from Applications. It opens in the default browser.

Processing stays on the Mac. You can close the browser tab during an export. Click Reprint in the Dock to open the app again. To stop Reprint, choose **Quit** from its Dock menu.

## Build a disk image

Use an Apple Silicon build Mac with Xcode Command Line Tools and uv. Only the build Mac needs these tools. From the repository root, run the following command for a local build.

```sh
./macos/build.sh
```

The first build downloads pinned dependencies, verifies the FFmpeg 9.1 archive and compiles the video tools. Later builds reuse them under `build/mac`. The packaged app includes the web assets, sample clip, Python runtime, image libraries, and local FFmpeg and ffprobe commands. The app menu includes third-party notices, FFmpeg source and build instructions.

The script checks the signature and binary dependencies, runs a preview and two sample exports with a minimal system PATH, and writes `dist/Reprint.dmg`. The app inside `build/mac/output/Reprint.app` can be opened directly for local testing. To rerun the packaged tests without launching a browser, run the following command.

```sh
build/mac/output/Reprint.app/Contents/MacOS/Reprint --smoke-test
```

## Distribution

The default signature is ad hoc for local testing. For a release, pass the intended Developer ID Application signing identity.

```sh
./macos/build.sh --identity "Developer ID Application: Your Name (TEAMID)"
```

The script signs the binaries, app and disk image. Apple notarization and stapling are separate release steps. The build script does not submit artifacts to Apple or distribute them.

For an authorized release, submit the signed disk image to Apple using an existing notarytool profile. This command waits for Apple's result, staples the ticket to the disk image and checks Gatekeeper before distribution.

```sh
APPLE_KEYCHAIN_PROFILE="your-profile-name" ./macos/notarize.sh
```

If Apple reports a missing or expired agreement, the account holder must review it at [Apple Developer](https://developer.apple.com/account/). After acceptance, retry the notarization command using the existing signed image. See [Apple's distribution guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution).
