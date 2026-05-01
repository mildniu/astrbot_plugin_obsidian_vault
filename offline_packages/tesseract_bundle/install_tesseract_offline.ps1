$ErrorActionPreference = "Stop"

$bundleRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$downloadRoot = Join-Path $bundleRoot "downloads"
$installer = Join-Path $downloadRoot "tesseract-ocr-w64-setup-5.5.0.20241111.exe"
$tessdataDir = Join-Path $downloadRoot "tessdata"
$pythonWheelDir = Join-Path $downloadRoot "python"
$defaultInstallDir = "C:\Program Files\Tesseract-OCR"

if (-not (Test-Path $installer)) {
    throw "Tesseract installer not found: $installer"
}

Write-Host "1. Launching the offline Tesseract installer..."
Start-Process -FilePath $installer -Wait

if (-not (Test-Path $defaultInstallDir)) {
    Write-Warning "Default install directory not found: $defaultInstallDir"
    Write-Warning "If you installed Tesseract to a different folder, copy the tessdata files there manually."
} else {
    $targetTessdata = Join-Path $defaultInstallDir "tessdata"
    New-Item -ItemType Directory -Force $targetTessdata | Out-Null
    Copy-Item (Join-Path $tessdataDir "*.traineddata") $targetTessdata -Force
    Write-Host "2. Copied OCR language data (Chinese, English, Japanese, Korean) to: $targetTessdata"
}

Write-Host "3. Installing Python OCR dependencies..."
python -m pip install --no-index --find-links "$pythonWheelDir" pytesseract Pillow packaging

Write-Host ""
Write-Host "After installation, run:"
Write-Host "tesseract --version"
Write-Host "python E:\diydemo\obsidian_astrbot\astrbot_plugin_obsidian_vault\selfcheck.py"
