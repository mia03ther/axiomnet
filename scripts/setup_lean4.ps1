# Windows: install elan + the pinned Lean 4 toolchain, then verify all benchmarks.
#   powershell -ExecutionPolicy Bypass -File scripts\setup_lean4.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Toolchain = (Get-Content -Raw (Join-Path $Root "lean-toolchain")).Trim()

if (-not (Get-Command elan -ErrorAction SilentlyContinue)) {
    Write-Host "Installing elan (Lean toolchain manager) with $Toolchain ..."
    $Installer = Join-Path $env:TEMP "elan-init.ps1"
    Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/leanprover/elan/master/elan-init.ps1" -OutFile $Installer
    & $Installer -NoPrompt $true -DefaultToolchain $Toolchain
    Remove-Item $Installer
}
$env:Path = "$env:USERPROFILE\.elan\bin;$env:Path"

elan toolchain install $Toolchain
elan default $Toolchain
lean --version

python (Join-Path $PSScriptRoot "verify_benchmarks.py") --require-lean
