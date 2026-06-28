$ErrorActionPreference = "Stop"

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  throw "Virtual environment not found. Run: uv venv .venv; uv pip install --python .venv\Scripts\python.exe -r requirements.txt pyinstaller"
}

& $python -m PyInstaller `
  --onefile `
  --console `
  --name DouKDownloader-Web `
  --collect-all yt_dlp `
  --add-data "locale;locale" `
  --add-data "static;static" `
  main.py

Write-Host "Build finished: dist\\DouKDownloader-Web.exe"
