#!/bin/bash
# 数据库备份脚本
# Usage: bash backup.sh

BACKUP_DIR="backups"
DB_FILE="data/data.db"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_NAME="data_${TIMESTAMP}.db"

mkdir -p "$BACKUP_DIR"

if [ -f "$DB_FILE" ]; then
    cp "$DB_FILE" "${BACKUP_DIR}/${BACKUP_NAME}"
    echo "Backup created: ${BACKUP_DIR}/${BACKUP_NAME}"
else
    echo "Error: ${DB_FILE} not found"
    exit 1
fi
