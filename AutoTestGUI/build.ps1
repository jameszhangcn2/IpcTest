$ErrorActionPreference = "Stop"

Write-Host "===== Start build =====" -ForegroundColor Cyan
pyinstaller build.spec

if ($LASTEXITCODE -ne 0) {
    Write-Host "pyinstaller failed!" -ForegroundColor Red
    exit 1
}

Write-Host "`n===== Copy resources =====" -ForegroundColor Cyan
python copy_resources.py

if ($LASTEXITCODE -ne 0) {
    Write-Host "resource copy failed!" -ForegroundColor Red
    exit 1
}

Write-Host "`nDone. Output: dist\AutoTestGUI" -ForegroundColor Green
