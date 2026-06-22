# Build BurnNoteBot.exe for Windows
# Run in PowerShell from the project folder:
#   .\build_exe.ps1

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot

Set-Location $ProjectRoot

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Host "Virtual env not found. Create it first:" -ForegroundColor Yellow
    Write-Host "  python -m venv .venv"
    Write-Host "  .\.venv\Scripts\Activate.ps1"
    Write-Host "  pip install -r requirements.txt"
    exit 1
}

Write-Host "Installing PyInstaller..." -ForegroundColor Cyan
& $Python -m pip install pyinstaller --quiet

Write-Host "Building BurnNoteBot.exe (this may take a few minutes)..." -ForegroundColor Cyan
& $Python -m PyInstaller --noconfirm --clean BurnNoteBot.spec

$DistDir = Join-Path $ProjectRoot "dist"
$ReleaseDir = Join-Path $DistDir "BurnNoteBot-release"

if (Test-Path $ReleaseDir) {
    Remove-Item $ReleaseDir -Recurse -Force
}
New-Item -ItemType Directory -Path $ReleaseDir | Out-Null

Copy-Item (Join-Path $DistDir "BurnNoteBot.exe") $ReleaseDir
Copy-Item (Join-Path $ProjectRoot ".env.example") (Join-Path $ReleaseDir "env.example.txt")
if (Test-Path (Join-Path $ProjectRoot "USER_GUIDE.txt")) {
    Copy-Item (Join-Path $ProjectRoot "USER_GUIDE.txt") $ReleaseDir
}

Write-Host ""
Write-Host "Done!" -ForegroundColor Green
Write-Host "Release package: $ReleaseDir"
Write-Host ""
Write-Host "Give users this folder. They must:"
Write-Host "  1. Copy env.example.txt to .env"
Write-Host "  2. Edit .env with their Telegram bot token and Taostats API key"
Write-Host "  3. Double-click BurnNoteBot.exe (keep the window open)"
