# 数据库备份脚本 (Windows PowerShell)
# Usage: .\backup.ps1

$BackupDir = "backups"
$DbFile = "data\data.db"
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupName = "data_${Timestamp}.db"

if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir | Out-Null
}

if (Test-Path $DbFile) {
    Copy-Item $DbFile (Join-Path $BackupDir $BackupName)
    Write-Host "Backup created: $BackupDir\$BackupName"
} else {
    Write-Host "Error: $DbFile not found" -ForegroundColor Red
    exit 1
}
