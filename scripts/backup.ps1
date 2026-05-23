<#
.SYNOPSIS
    诉讼中止裁定书分析工具 — 数据备份脚本 (Windows PowerShell)
.DESCRIPTION
    将数据库、上传文件、导出文件打包为 ZIP，保存到 backups/ 目录。
    默认排除 .env 文件。
.EXAMPLE
    .\backup.ps1
#>

$ErrorActionPreference = "Stop"

# Resolve project root (parent of scripts/)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

$BackupDir = Join-Path $ProjectRoot "backend\backups"
$TempDir = Join-Path $ProjectRoot "backend\backups\_temp"
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$ZipName = "backup_${Timestamp}.zip"
$ZipPath = Join-Path $BackupDir $ZipName

# Ensure backup directory exists
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir | Out-Null
}

# Clean up any leftover temp
if (Test-Path $TempDir) {
    Remove-Item -Recurse -Force $TempDir
}
New-Item -ItemType Directory -Path $TempDir | Out-Null

Write-Host "Creating backup..." -ForegroundColor Cyan

# 1. Database
$DbFile = Join-Path $ProjectRoot "backend\data\data.db"
if (Test-Path $DbFile) {
    $DbDest = Join-Path $TempDir "data"
    New-Item -ItemType Directory -Path $DbDest | Out-Null
    Copy-Item $DbFile $DbDest
    Write-Host "  + data/data.db" -ForegroundColor Green
} else {
    Write-Host "  ! data/data.db not found, skipping" -ForegroundColor Yellow
}

# 2. Uploads (exclude .gitkeep)
$UploadsDir = Join-Path $ProjectRoot "backend\uploads"
if (Test-Path $UploadsDir) {
    $UploadsDest = Join-Path $TempDir "uploads"
    New-Item -ItemType Directory -Path $UploadsDest | Out-Null
    Get-ChildItem $UploadsDir -File | ForEach-Object {
        Copy-Item $_.FullName $UploadsDest
    }
    $uploadCount = (Get-ChildItem $UploadsDir -File).Count
    Write-Host "  + uploads/ ($uploadCount files)" -ForegroundColor Green
} else {
    Write-Host "  ! uploads/ not found, skipping" -ForegroundColor Yellow
}

# 3. Exports (if exists)
$ExportsDir = Join-Path $ProjectRoot "backend\exports"
if (Test-Path $ExportsDir) {
    $ExportsDest = Join-Path $TempDir "exports"
    New-Item -ItemType Directory -Path $ExportsDest | Out-Null
    Copy-Item "$ExportsDir\*" $ExportsDest -Recurse -Force
    $exportCount = (Get-ChildItem $ExportsDir -Recurse -File).Count
    Write-Host "  + exports/ ($exportCount files)" -ForegroundColor Green
}

# Skip .env by design — never back up secrets

# Create ZIP
$totalItems = (Get-ChildItem $TempDir -Recurse -File).Count
if ($totalItems -eq 0) {
    Write-Host "Nothing to backup. Exiting." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $TempDir
    exit 0
}

Compress-Archive -Path "$TempDir\*" -DestinationPath $ZipPath -Force
Remove-Item -Recurse -Force $TempDir

$zipSize = [math]::Round((Get-Item $ZipPath).Length / 1KB, 1)
Write-Host ""
Write-Host "Backup created:" -ForegroundColor Green
Write-Host "  $ZipPath" -ForegroundColor White
Write-Host "  Size: ${zipSize} KB" -ForegroundColor White
