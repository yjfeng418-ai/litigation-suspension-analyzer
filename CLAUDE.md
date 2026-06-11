# Project Instructions

You are building a local Web App for analyzing litigation suspension-related legal documents.

## Quick Start

Read SPEC.md before making any code changes. Read DEVELOPMENT_LOG.md for full history.

```bash
# Backend
cd "D:\Claude projects\litigation-suspension-analyzer\backend"
uvicorn main:app --host 127.0.0.1 --port 8000

# Frontend
cd "D:\Claude projects\litigation-suspension-analyzer\frontend"
npm run dev
# Browser: http://localhost:5173
```

## Tech Stack

- Frontend: React + Vite + TypeScript + ECharts
- Backend: Python 3.12 + FastAPI + SQLAlchemy + SQLite
- DB path: `backend/data/data.db`

## Current State (2026-06-12)

- **Branch**: `master`
- **Latest tag**: `v0.5.0` (points to `b051a93`)
- **Latest commit**: `09046f1` feat: add private lending keyword variants for article 7 mapping
- **Commits since v0.5.0**: 3 (`fdb560e` → `1569516` → `09046f1`)
- Working tree: **dirty**
  - `frontend/src/pages/Dashboard.tsx` — 饼图标签换行 + 间距优化（未提交）
  - `frontend/src/pages/Export.tsx` — 修复双重 `/api` 前缀 bug（未提交）
  - `_test_import.txt` — 临时测试文件（未跟踪，不应提交）

## Project Structure

```
D:\Claude projects\litigation-suspension-analyzer\
├── SPEC.md                 # MVP product spec
├── CLAUDE.md               # This file
├── DEVELOPMENT_LOG.md      # Full dev history
├── README.md
├── backend/
│   ├── main.py             # FastAPI entry point + idempotent migrations
│   ├── config.py           # DATABASE_URL, UPLOAD_DIR
│   ├── database.py         # SQLAlchemy engine + session
│   ├── data/data.db        # SQLite database (not in git)
│   ├── models/             # 8 ORM models (batch, document, case_record, legal_basis, etc.)
│   ├── routers/
│   │   ├── batches.py      # Batch CRUD + document detail + legal basis CRUD + re-extract
│   │   ├── statistics.py   # Overview + legal-basis + custom stats + filter-values
│   │   ├── export.py       # Excel/CSV/Word/PDF export
│   │   └── health.py
│   ├── services/
│   │   ├── field_extractor.py     # Core extraction: court, date, parties, legal basis
│   │   ├── reason_classifier.py   # Suspension reason + drilldown labels + article mapping
│   │   ├── import_service.py      # File import orchestration + re-extract
│   │   ├── file_handler.py        # File save/hash/zip
│   │   ├── text_extractor.py      # PDF/Word/TXT/MD extraction
│   │   └── data/
│   │       ├── court_regions.json           # Court → province/region mapping
│   │       ├── law_article_map.json         # CPL version history (136→150→153)
│   │       ├── suspension_keywords.json     # Reason classification keywords
│   │       └── suspension_article_map.json  # Special law articles → 153 subcategories
│   └── uploads/             # Uploaded files
├── frontend/
│   └── src/pages/
│       ├── Home.tsx           # Card-style homepage
│       ├── BatchList.tsx      # Batch list with multi-select delete
│       ├── BatchDetail.tsx    # Batch stats + document list + status filter
│       ├── Import.tsx         # Two-step import (create batch → upload files)
│       ├── DocumentDetail.tsx # Left: original text, Right: editable fields + legal basis correction
│       ├── Dashboard.tsx      # Statistics dashboard (charts + filters + custom stats)
│       └── Export.tsx         # Export page (5 formats)
└── sample-data/             # 5 sample legal documents
```

## Key Architecture Notes

### Legal Basis Extraction (field_extractor.py)
- `_find_judgment_basis_region()`: Extracts only the final ruling section (last 裁定如下/判决如下)
- `_extract_legal_basis()`: Searches within the judgment region only
- OCR whitespace normalization: `search_text.replace('\\n','').replace(...)` for Chinese numerals
- `_scan_continuations()`: Inherits law name for consecutive articles (、/，/；connectors)
- `_is_complete_law_basis()`: Determines auto-confirm (law_name + article + valid type)
- `_extract_application_subject()`: Three-factor matching (subject + request + suspension words)

### Suspension Reason Classification (reason_classifier.py)
- `_classify_primary()`: Step 0=article map, Step 1=153 item, Step 2=keywords, Step 3=outside-153, Step 4=generic
- `suspension_article_map.json`: Special laws (破产法20, 仲裁法74, etc.) mapped to 153 subcategories
- Drilldown label normalization: `_normalize_drilldown()` → only allowed labels
- Item5 drilldown: 民事案件 / 刑事诉讼 / 行政先决 / 无法识别
- Item6 drilldown: 管辖尚未确定 / 涉外案件 / 破产 / 仲裁 / 离婚涉及婚姻无效 / 证券纠纷代表人诉讼 / 其他

### Statistics Dashboard (statistics.py + Dashboard.tsx)
- `_apply_filters()`: always inner-joins Document+Batch, excludes deleted/orphaned
- `sample_scope`: core / core_plus_extended / all (three-way toggle)
- `_get_scope_case_ids()`: Uses suspension_article_map.json for extended detection
- `core_only` param backward-compatible with `sample_scope`
- Legal basis stats: normalized by law_name (OCR-space removal, bracket unification)

### Database
- SQLite, 8 tables: batches, documents, case_records, legal_bases, suspension_reasons, tags, correction_logs, export_records
- `batches.deleted_at`: soft delete
- `legal_bases.review_status`: pending/confirmed, auto-set by `is_complete`
- `legal_bases.legal_basis_type`: law/judicial_interpretation/regulation/unknown
- Backups in `backend/backups/` (not in git)

## Known Issues (Pending)

1. **Keyword over-classification**: `_classify_primary()` Step 2/4 uses full-text keyword matching instead of judgment-basis-region. Many non-suspension documents (e.g., fee rulings citing art.171) are misclassified as `related_case` → 无法识别.

2. **Related case type "无法识别" count**: ~260 documents remain "无法识别" because they were classified before the keyword-fallback fix. Need a full backfill to refresh.

3. **item-6 short-circuit**: Same issue exists in `_classify_other_reason()` — item-6 hit returns "其他" before keyword matching runs.

## Do Not

- Delete any git tags (v0.1.0-mvp through v0.4.0)
- Commit .db files or backups/*.db
- Modify the database schema without backing up first
- Use `git reset --hard` or `git clean -fd` without confirmation
- Run full backfill without testing on a small batch first
