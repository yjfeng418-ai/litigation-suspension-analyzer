<#
.SYNOPSIS
    诉讼中止裁定书分析工具 — 数据恢复脚本 (Windows PowerShell)
.DESCRIPTION
    从备份 ZIP 文件恢复数据库、上传文件和导出文件。
    恢复前如目标已存在数据，自动创建恢复前备份。
.PARAMETER BackupPath
    要恢复的备份 ZIP 文件路径。
.EXAMPLE
    .\restore.ps1 ..\backend\backups\backup_20260524_143000.zip
#>

param(
    [Parameter(Mandatory=$true)]
    [string]$BackupPath
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $ProjectRoot "backend"
$BackupDir = Join-Path $BackendDir "backups"

# Validate backup file
if (-not (Test-Path $BackupPath)) {
    Write-Host "Error: Backup file not found: $BackupPath" -ForegroundColor Red
    exit 1
}

Write-Host "Restoring from: $BackupPath" -ForegroundColor Cyan
Write-Host ""

# Check for existing data that would be overwritten
$conflicts = @()
$DbPath = Join-Path $BackendDir "data\data.db"
$UploadsPath = Join-Path $BackendDir "uploads"
$ExportsPath = Join-Path $BackendDir "exports"

if (Test-Path $DbPath) { $conflicts += "data/data.db" }
if ((Test-Path $UploadsPath) -and (Get-ChildItem $UploadsPath -File | Where-Object { $_.Name -ne '.gitkeep' })) {
    $conflicts += "uploads/"
}
if ((Test-Path $ExportsPath) -and (Get-ChildItem $ExportsPath -File)) {
    $conflicts += "exports/"
}

if ($conflicts.Count -gt 0) {
    Write-Host "The following existing data will be overwritten:" -ForegroundColor Yellow
    foreach ($c in $conflicts) { Write-Host "  - $c" }
    Write-Host ""

    # Auto-create pre-restore safety backup
    $PreTimestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $PreBackupName = "pre_restore_${PreTimestamp}.zip"
    $PreBackupPath = Join-Path $BackupDir $PreBackupName

    Write-Host "Creating safety backup before restore..." -ForegroundColor Cyan
    $TempDir = Join-Path $BackupDir "_pre_restore_temp"
    if (Test-Path $TempDir) { Remove-Item -Recurse -Force $TempDir }
    New-Item -ItemType Directory -Path $TempDir | Out-Null

    if (Test-Path $DbPath) {
        $d = Join-Path $TempDir "data"; New-Item -ItemType Directory -Path $d | Out-Null
        Copy-Item $DbPath $d
    }
    if (Test-Path $UploadsPath) {
        $d = Join-Path $TempDir "uploads"; New-Item -ItemType Directory -Path $d | Out-Null
        Get-ChildItem $UploadsPath -File | ForEach-Object { Copy-Item $_.FullName $d }
    }
    if (Test-Path $ExportsPath) {
        Copy-Item $ExportsPath (Join-Path $TempDir "exports") -Recurse -Force
    }

    Compress-Archive -Path "$TempDir\*" -DestinationPath $PreBackupPath -Force
    Remove-Item -Recurse -Force $TempDir

    Write-Host "Safety backup saved to: $PreBackupPath" -ForegroundColor Green
    Write-Host ""

    $confirm = Read-Host "Proceed with restore? (y/N)"
    if ($confirm -ne 'y' -and $confirm -ne 'Y') {
        Write-Host "Restore cancelled." -ForegroundColor Yellow
        exit 0
    }
}

# Extract ZIP to temp
$ExtractDir = Join-Path $BackupDir "_restore_temp"
if (Test-Path $ExtractDir) { Remove-Item -Recurse -Force $ExtractDir }
New-Item -ItemType Directory -Path $ExtractDir | Out-Null

Expand-Archive -Path $BackupPath -DestinationPath $ExtractDir -Force
Write-Host "Extracting backup..." -ForegroundColor Cyan

# Restore data.db
$SrcDb = Join-Path $ExtractDir "data\data.db"
if (Test-Path $SrcDb) {
    $DbDestDir = Split-Path -Parent $DbPath
    if (-not (Test-Path $DbDestDir)) { New-Item -ItemType Directory -Path $DbDestDir | Out-Null }
    Copy-Item $SrcDb $DbPath -Force
    Write-Host "  + Restored data/data.db" -ForegroundColor Green
} else {
    Write-Host "  ! No database found in backup" -ForegroundColor Yellow
}

# Restore uploads
$SrcUploads = Join-Path $ExtractDir "uploads"
if (Test-Path $SrcUploads) {
    if (-not (Test-Path $UploadsPath)) { New-Item -ItemType Directory -Path $UploadsPath | Out-Null }
    Get-ChildItem $SrcUploads -File | ForEach-Object {
        Copy-Item $_.FullName $UploadsPath -Force
    }
    $count = (Get-ChildItem $SrcUploads -File).Count
    Write-Host "  + Restored uploads/ ($count files)" -ForegroundColor Green
}

# Restore exports
$SrcExports = Join-Path $ExtractDir "exports"
if (Test-Path $SrcExports) {
    if (Test-Path $ExportsPath) { Remove-Item $ExportsPath -Recurse -Force }
    Copy-Item $SrcExports $ExportsPath -Recurse -Force
    Write-Host "  + Restored exports/" -ForegroundColor Green
}

# Cleanup
Remove-Item -Recurse -Force $ExtractDir

Write-Host ""
Write-Host "Restore complete." -ForegroundColor Green
Write-Host "Please restart the backend for changes to take effect." -ForegroundColor White
