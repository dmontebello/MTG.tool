<#
.SYNOPSIS
  Builds dist\MTGtool (PyInstaller) and dist\MTGtool-<version>-<arch>.msi (WiX >= 5).
.DESCRIPTION
  Must run on the target architecture (PyInstaller does not cross-compile).
  Needs: uv, and WiX >= 5 (`dotnet tool install --global wix --version 5.0.2`, or set $env:WIX_EXE
  to a wix.exe / `dotnet wix.dll` command).
.EXAMPLE
  powershell -File packaging\build.ps1 -Arch arm64
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('arm64', 'x64')][string]$Arch
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$host_arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' }
if ($host_arch -ne $Arch) { throw "Host is $host_arch but -Arch is ${Arch}; build on the target architecture." }

# The version comes ONLY from pyproject.toml, so the MSI and the exe never diverge.
$Version = (Select-String -Path pyproject.toml -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "== MTGtool $Version ($Arch)"

# Build environment kept apart from the development .venv.
$env:UV_PROJECT_ENVIRONMENT = Join-Path $root '.venv-build'
Write-Host '== uv sync'
uv sync --frozen --no-dev --extra gui --group packaging
if ($LASTEXITCODE) { throw 'uv sync failed' }

Write-Host '== PyInstaller'
uv run --no-sync pyinstaller packaging/mtgtool.spec --noconfirm --distpath dist --workpath build
if ($LASTEXITCODE) { throw 'pyinstaller failed' }

Write-Host '== WiX'
$msi = "dist/MTGtool-$Version-$Arch.msi"
$wixArgs = @('build', 'packaging/wix/Package.wxs', '-arch', $Arch, '-d', "Version=$Version",
             '-d', "RepoRoot=$root", '-d', "DistDir=$root\dist\MTGtool", '-o', $msi)
if ($env:WIX_EXE) { & $env:WIX_EXE @wixArgs } else { wix @wixArgs }
if ($LASTEXITCODE) { throw 'wix build failed' }
Write-Host "== done: $msi"
