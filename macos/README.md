# Reprint for Mac

## Install

1. In **Apple menu → About This Mac**, check your chip or processor. Open **Reprint.dmg** for Apple silicon (macOS 14+) or **Reprint-Intel.dmg** for Intel (targets macOS 12+).
2. Drag **Reprint** to **Applications** and eject the disk image.
3. Open **Reprint** from Applications. It opens in the default browser.

Processing stays on the Mac. You can close the browser tab during an export. Click Reprint in the Dock to open the app again. To stop Reprint, choose **Quit** from its Dock menu.

## Build a disk image

Use a Mac with Xcode Command Line Tools and uv. Only the build Mac needs these tools. From the repository root, build for the current architecture with the following command.

```sh
./macos/build.sh
```

Intel builds also need NASM on PATH. To build and test the Intel version on Apple silicon, install Rosetta and run

```sh
REPRINT_ARCH=x86_64 ./macos/build.sh
```

The first build downloads pinned dependencies, verifies the FFmpeg 9.1 archive and compiles the video tools. Later builds reuse them under `build/mac` for Apple silicon or `build/mac-intel` for Intel. The packaged app includes the web assets, sample clip, Python runtime, image libraries, and local FFmpeg and ffprobe commands. The app menu includes third-party notices, FFmpeg source and build instructions.

The script checks the signature, CPU architecture, minimum OS and binary dependencies. It runs a preview and two sample exports with a minimal system PATH, then writes `dist/Reprint.dmg` or `dist/Reprint-Intel.dmg`. To rerun the packaged tests without opening a browser, use the appropriate build directory.

```sh
build/mac/output/Reprint.app/Contents/MacOS/Reprint --smoke-test
```

## Distribution

Set `REPRINT_ARCH=x86_64` for **both** the signing and notarization commands when preparing an Intel release on Apple silicon. Before public release, test on an Intel Mac running Monterey. Rosetta exercises the Intel code on the build Mac's operating system.

The default signature is ad hoc for local testing. For a release, pass the intended Developer ID Application signing identity.

```sh
./macos/build.sh --identity "Developer ID Application: Your Name (TEAMID)"
```

The script signs the binaries, app and disk image. Apple notarization and stapling are separate release steps. The build script does not submit artifacts to Apple or distribute them.

On Intel, [PyObjC](https://pyobjc.readthedocs.io/en/latest/notes/codesigning.html) creates native callbacks through libffi. The signed launcher needs the unsigned executable memory entitlement because the narrower JIT entitlement still stalls at startup under Rosetta. This exception applies only to the Intel launcher. The bundled video tools retain the default hardened runtime protections.

For an authorized release, submit the signed disk image to Apple using an existing notarytool profile. This command waits for Apple's result, staples the ticket to the disk image and checks Gatekeeper before distribution.

```sh
APPLE_KEYCHAIN_PROFILE="your-profile-name" ./macos/notarize.sh
```

If Apple reports a missing or expired agreement, the account holder must review it at [Apple Developer](https://developer.apple.com/account/). After acceptance, retry the notarization command using the existing signed image. See [Apple's distribution guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution).
