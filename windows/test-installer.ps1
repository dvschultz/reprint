# Run on a clean, disposable Windows runner. This exercises the actual installed app.
param([switch]$RequireSignature)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Use a fresh GitHub-hosted Windows runner for the installer test.'
}

function Invoke-Checked([string]$File, [string[]]$Arguments) {
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -PassThru -Wait
    if ($process.ExitCode -ne 0) {
        throw "$File exited with code $($process.ExitCode)"
    }
}

function Assert-Signature([string]$Path) {
    if ($RequireSignature -and (Get-AuthenticodeSignature $Path).Status -ne 'Valid') {
        throw "Invalid signature on $Path"
    }
}

$setup = (Resolve-Path "$PSScriptRoot/../dist/Reprint-Setup.exe").Path
$install = Join-Path $env:RUNNER_TEMP 'Reprint test é'
$app = Join-Path $install 'Reprint.exe'
$log = Join-Path $env:RUNNER_TEMP 'Reprint smoke.txt'
$quiet = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
Assert-Signature $setup
Invoke-Checked $setup ($quiet + @('/SP-', "/DIR=`"$install`""))
try {
    Assert-Signature $app
    $shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Reprint.lnk'
    if (-not (Test-Path $shortcut)) { throw 'Missing Start menu shortcut' }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($link.TargetPath -ne $app) { throw "Shortcut points to $($link.TargetPath)" }

    # Make sure no development dependencies can accidentally satisfy the test.
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
    Invoke-Checked $app @('--smoke-test', "`"$log`"")
    if (-not (Test-Path $log)) { throw 'Missing smoke test log' }
} finally {
    if (Test-Path $log) { Get-Content $log }
    Invoke-Checked (Join-Path $install 'unins000.exe') $quiet
}
if ((Test-Path $app) -or (Test-Path $shortcut)) { throw 'Incomplete uninstall' }
$hash = (Get-FileHash $setup).Hash.ToLowerInvariant()
# LF keeps the filename readable by macOS shasum and Linux sha256sum.
"$hash  Reprint-Setup.exe`n" | Set-Content -NoNewline -Encoding ascii "$setup.sha256"
