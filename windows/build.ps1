# Run from PowerShell 7 on a Windows 11 x64 build machine.
[CmdletBinding()]
param(
    [ValidateSet('Tools', 'App', 'Installer', 'All')]
    [string] $Stage = 'All'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'Reprint must be built on a Windows x64 machine.'
}

# Native program exit codes do not consistently throw across PowerShell versions.
function Invoke-BuildCommand([string] $Program, [string[]] $Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE"
    }
}

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $Build = Join-Path $PWD 'build\windows'
    $Venv = Join-Path $Build 'venv'
    $Python = Join-Path $Venv 'Scripts\python.exe'
    $Requirements = Join-Path $Build 'requirements.txt'
    $App = Join-Path $PWD 'dist\Reprint\Reprint.exe'

    if ($Stage -in 'Tools', 'All') {
        New-Item -ItemType Directory -Force -Path $Build | Out-Null
        if (-not (Test-Path -LiteralPath $Python)) {
            Invoke-BuildCommand uv @('venv', '--managed-python', '--python', '3.13.11', $Venv)
        }
        Invoke-BuildCommand $Python @('-c', 'import sys, struct; assert sys.version_info[:2] == (3, 13) and struct.calcsize("P") == 8')
        Invoke-BuildCommand uv @('export', '--locked', '--no-emit-project', '--output-file', $Requirements, '--quiet')
        Invoke-BuildCommand uv @(
            'pip', 'install', '--python', $Python, '-r', $Requirements,
            'pyinstaller==6.22.3', 'pyinstaller-hooks-contrib==2026.11', 'pystray==0.19.5', 'six==1.17.0'
        )
        Invoke-BuildCommand $Python @('windows\resources.py')
        foreach ($Tool in 'ffmpeg.exe', 'ffprobe.exe') {
            Invoke-BuildCommand (Join-Path $Build "tools\$Tool") @('-version')
        }
    }

    if ($Stage -in 'App', 'All') {
        Invoke-BuildCommand $Python @(
            '-m', 'PyInstaller', '--noconfirm', '--workpath', (Join-Path $Build 'work'),
            '--distpath', 'dist', 'windows\Reprint.spec'
        )
        foreach ($File in $App, 'dist\Reprint\_internal\static\sample.mp4', 'dist\Reprint\_internal\Reprint.ico') {
            if (-not (Test-Path -LiteralPath $File -PathType Leaf)) {
                throw "Missing packaged file $File"
            }
        }
        foreach ($Tool in 'ffmpeg.exe', 'ffprobe.exe') {
            Invoke-BuildCommand "dist\Reprint\_internal\tools\$Tool" @('-version')
        }
    }

    # Run this stage separately after smoke tests and any desired app signing.
    if ($Stage -in 'Installer', 'All') {
        if (-not (Test-Path -LiteralPath $App -PathType Leaf)) {
            throw 'Build the App stage before running Installer.'
        }
        $Compiler = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1 -ExpandProperty Source
        if (-not $Compiler) {
            $Compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
        }
        if (-not (Test-Path -LiteralPath $Compiler -PathType Leaf)) {
            throw 'Install Inno Setup 6.3 or newer and put ISCC.exe on PATH.'
        }
        Invoke-BuildCommand $Compiler @('/Qp', 'windows\Reprint.iss')
        Get-Item -LiteralPath 'dist\Reprint-Setup.exe'
    }
} finally {
    Pop-Location
}
