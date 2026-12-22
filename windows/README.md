# Reprint for Windows

Reprint targets Windows 11 x64. A per-user installer puts the app in `%LOCALAPPDATA%\Programs\Reprint` and adds a Start menu shortcut. Artists need a browser. Python, the print engine, FFmpeg and ffprobe ship with the app. The app listens on a random loopback port and opens the default browser.

## Build and verify on GitHub

Under **Actions → Windows installer → Run workflow**, choose a reviewed revision. Leave signing unchecked for an internal test. The workflow runs the Python tests on Windows Server 2025, builds the app, compiles Setup, installs it in a temporary folder, checks the shortcut, and runs the installed app with a minimal PATH. It checks the sample video, preview frames, PDF, 600 DPI TIFF and retained PNGs before uninstalling.

A successful run stores the installer and SHA-256 checksum as a workflow artifact for seven days. Publishing a release is separate. Keep unsigned test builds private.

## Build locally

On a Windows x64 build machine with PowerShell 7, [uv](https://docs.astral.sh/uv/) and [Inno Setup 6.3 or later](https://jrsoftware.org/isinfo.php), run from the repository root.

```powershell
pwsh -File windows/build.ps1
```

This creates `dist\Reprint\Reprint.exe` and `dist\Reprint-Setup.exe`. The build downloads pinned x64 FFmpeg shared libraries, sources and build scripts, verifies their checksums and bundles notices. Right-click the tray icon and choose **Third-Party Notices** to inspect them.

To test the packaged program without opening a browser, run the following commands.

```powershell
$log = Join-Path $env:TEMP 'reprint-smoke.log'
$process = Start-Process .\dist\Reprint\Reprint.exe -ArgumentList '--smoke-test', ('"' + $log + '"') -PassThru -Wait
Get-Content $log
if ($process.ExitCode) { throw 'Smoke test failed' }
```

## Sign a release candidate

Use an existing [Microsoft Artifact Signing](https://github.com/Azure/artifact-signing-action) account and certificate profile. Restrict the `windows-signing` GitHub environment to approved branches and reviewers. Configure Azure OIDC federation specifically for that environment and grant the identity permission to sign with the selected profile.

Set the environment secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` and variables `SIGNING_ENDPOINT`, `SIGNING_ACCOUNT`, `SIGNING_PROFILE`. Select **Sign Reprint and Setup** when running the workflow. It signs the app before building the installer and verifies both signatures during the installation test.

Before distribution, check the signed installer on a Windows 11 PC with a standard user account. Open the app twice, try both native pickers, drop a video with spaces and non-ASCII characters in its name, export and reveal the folder, then quit from the tray. Confirm that cancelling the quit prompt keeps an active export running. Check **Settings → Apps → Installed apps** to uninstall. Keep exports and presets separate from the installation folder.
