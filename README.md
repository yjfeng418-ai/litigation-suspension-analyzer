# 诉讼中止裁定书分析工具

> **当前稳定版本**: `v0.1.0-mvp` (`eba57b5`) — MVP 全阶段完成，导入流程已修复验证通过。

本地 Web App，用于批量导入、结构化提取、统计分析和导出诉讼中止相关裁判文书。

## 环境要求

- **Python** 3.11+
- **Node.js** 18+
- **npm** 9+

## 快速开始（本地运行）

### 1. 安装后端依赖

```bash
cd backend
pip install -r requirements.txt
```

### 2. 启动后端

```bash
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000
```

后端运行在 http://localhost:8000 ，首次启动自动创建 SQLite 数据库。

### 3. 安装前端依赖

```bash
cd frontend
npm install
```

### 4. 启动前端

```bash
cd frontend
npm run dev
```

前端运行在 http://localhost:5173 ，API 请求自动代理到后端。

## Docker 一键启动

```bash
docker compose up -d
```

- 前端: http://localhost:5173
- 后端: http://localhost:8000

## 数据备份

```bash
# Linux / macOS
bash backend/backup.sh

# Windows PowerShell
.\scripts\backup.ps1
```

备份 ZIP 文件保存在 `backend/backups/`，包含数据库、上传文件和导出文件。默认排除 `.env`。

## 数据恢复

```bash
# Windows PowerShell
.\scripts\restore.ps1 backend\backups\backup_20260524_143000.zip
```

恢复前如检测到现有数据，自动创建恢复前安全备份 (`pre_restore_*.zip`)。恢复后需重启后端。

```bash
# Linux / macOS（手动恢复）
cp path/to/restored/data.db backend/data/data.db
```

## 项目结构

```
├── backend/           # Python FastAPI 后端
│   ├── models/        # SQLAlchemy ORM 模型（8张表）
│   ├── routers/       # API 路由
│   ├── services/      # 业务逻辑（导入、提取、分类）
│   └── data.db        # SQLite 数据库
├── frontend/          # React + Vite + TypeScript 前端
│   └── src/pages/     # 页面组件
├── sample-data/       # 示例裁定书数据集
├── docs/              # 使用说明
├── docker-compose.yml
└── SPEC.md            # 产品规格说明
```

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | React 19, Vite, TypeScript, ECharts |
| 后端 | Python 3.12, FastAPI, SQLAlchemy |
| 数据库 | SQLite（MVP）/ PostgreSQL（生产） |
| 打包 | Docker + docker compose |
