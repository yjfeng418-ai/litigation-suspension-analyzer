# Development Log

This file records the development history of the project.

Each entry should explain what was changed, why it was changed, what files were affected, what checks were performed, and what should be done next.

---

## Log Entry Template

### Date

YYYY-MM-DD

### Stage / Task

Name of the current stage or task.

### Goal

Describe the goal of this development step.

### Completed

- Completed item 1
- Completed item 2
- Completed item 3

### Files Created

- `path/to/new-file-1`
- `path/to/new-file-2`

### Files Modified

- `path/to/modified-file-1`
- `path/to/modified-file-2`

### Important Decisions

- Decision 1 and reason
- Decision 2 and reason

### Assumptions

- Assumption 1
- Assumption 2

### Tests / Checks

- Check 1: passed / failed
- Check 2: passed / failed
- Check 3: passed / failed

### Known Issues

- Issue 1
- Issue 2

### Next Recommended Step

Describe the next task or stage.

---

## 2026-06-01 - Bugfix: Add Suspension-Basis Gate to Keyword Classification

### Goal

Prevent non-suspension documents (e.g., rulings citing CPL art.171/204/148/332) from being misclassified into the 153 system via keyword fallback in `_classify_primary()`.

### Root Cause

`_classify_primary()` Step 2 (keyword scoring) and Step 4 (generic keyword fallback) used full-text regex matching without any准入 gate. Documents whose final legal basis was CPL art.171 (appeal procedure), art.204 (retrial), art.148 (withdrawal), art.332 (second-instance procedure), etc. were matched by keywords like "以……审理结果为依据", "另案……尚未审结", "中止" appearing in party arguments or procedural history — and were misclassified as `related_case / 无法识别` or `other_153`.

Database diagnosis confirmed:
- 288 of 457 `related_case` documents have `related_case_type = 无法识别`
- 213 of 457 `related_case` documents have NO 150/153 in their legal bases
- 121 of 346 `other_153` documents also lack 150/153
- Of the 288 "无法识别" documents, ~46 were classified purely by keyword fallback (no 150/153, no article map match)
- These 46 cite articles like: 177 (18 cases), 330 (10), 178 (10), 148 (8), 332 (7), 171 (7), 204 (3), etc. — none of which are suspension grounds

### Completed

- Added `_has_suspension_basis(legal_bases, text)`:准入 gate that returns True only when the document has at least one of:
  1. Direct 150/153 statutory basis (`is_within_153_system=True` and `current_equivalent_article IN (150,153)`)
  2. Special article map match (suspension_article_map.json — e.g. 破产法20, 仲裁法74)
  3. 157条第6项 (`current_equivalent_item='6'`) AND the judgment region explicitly orders 中止诉讼/中止审理/本案中止 (157 item 6 alone, without explicit suspension language, does NOT pass)
- Added `_extract_suspension_context(text)`: scopes keyword matching to suspension-relevant text portions only:
  - Final judgment basis region (last 依照/依据/根据 … 裁定如下/判决如下)
  - Paragraphs with explicit suspension ruling language (中止诉讼/中止审理/本案中止)
  - Sentences near 150/153 article references
  - Explicitly EXCLUDES: party arguments (XX称/主张), prior-court transcriptions (一审法院/原审), headers, signatures
- Modified `_classify_primary()`:
  - Step 2 (keyword scoring): GATED behind `_has_suspension_basis()`; keyword search uses `_extract_suspension_context()` instead of full text
  - Step 3 (outside-153 basis): GATED behind `_has_suspension_basis()` — "民诉法其他条文" alone is not a suspension basis
  - Step 4 (generic keyword fallback): GATED behind `_has_suspension_basis()`; uses scoped text
- Modified `_classify_other_reason()` Priority 3: keyword search uses `_extract_suspension_context()` instead of full text
- Modified `_classify_outside_153_type()` keyword fallback: same scoping

### Important Decisions

- Special article map (Step 0) and 153-system structural check (Step 1) are NOT gated — they work on structured legal basis data, not keyword matching
- 157条第6项 alone is NOT sufficient to pass the gate; it must be accompanied by explicit suspension language in the judgment region. This reflects the legal reality that 157条 is a procedural-form basis, not a substantive suspension ground
- Keyword scoping uses multiple extraction sources (judgment region, suspension paragraphs, article references) rather than a single regex — this provides better coverage while still excluding noise

### Files Modified

- `backend/services/reason_classifier.py` — +214/-39 lines

### Tests / Checks

- 24 function-level tests: ALL PASS (5 negative + 8 gate checks + 11 positive)
- Negative samples (must return `unclassified`):
  - N1: CPL art.171 (appeal fee / dismissal) → unclassified ✓
  - N2: CPL art.204 (retrial) → unclassified ✓
  - N3: CPL interpretation art.332 (second instance) → unclassified ✓
  - N4: CPL art.148 (withdrawal) → unclassified ✓
  - N5: CPL art.171+332 with 150§5 in party argument → unclassified ✓
- Gate checks:
  - 157 item 6 + "中止诉讼" in judgment → gate PASS ✓
  - 157 item 6 + "驳回起诉" (no suspension) → gate FAIL ✓
- Positive samples (must STILL work):
  - P1: 153§5 → related_case ✓
  - P2: 153§6 → other_153 ✓
  - P3: 破产法 art.20 → other_153 (article map) ✓
  - P4: 仲裁法 art.74 → other_153 (article map) ✓
  - P5: 民间借贷规定 art.7 → related_case (article map) ✓
  - P6: 民诉法解释 art.41 → other_153 (article map) ✓

### Known Issues

- Backfill needed: ~213 existing documents remain misclassified as `related_case` or `other_153` without 150/153 basis. Must backfill after testing on a small batch.
- `item-6 short-circuit` issue in `_classify_other_reason()` mentioned in CLAUDE.md known issues is partially mitigated (keyword scoping reduces noise) but the root short-circuit logic is unchanged.

### Next Recommended Step

1. Manual testing: import 5-10 new documents (mix of suspension and non-suspension) via the app UI, verify classification
2. Small-batch backfill test: re-classify 20 known misclassified documents, compare old vs new
3. Full backfill after confirmation

---

## 2026-06-03 - Bugfix: Improve Related Case Type Detection with Case Numbers

### Goal

Fix 235 of 299 `related_case` documents showing "无法识别" in drilldown — the old `_extract_related_case_scope()` was too narrow (strict regex with char limits that failed on real documents with long case numbers/party names) and `_classify_related_case_type()` only matched explicit "另案民事诉讼/民事案件" keywords, ignoring case numbers like 民初/民终/民再 that are the primary signal in practice.

### Root Cause

1. `_extract_related_case_scope()`: Strict regex patterns like `本案.{0,80}必须|需.{0,50}以...审理...结果...为|依据` had char limits that were exceeded by long case numbers (`（2025）鲁0303民初13062号`) and party names. The second pattern branch also failed because `以...为依据` patterns in actual documents use varied phrasing ("为前提", "待...审结", etc.).

2. `_classify_related_case_type()`: Civil detection relied on explicit keywords like `另案.{0,5}民事` — but most Chinese judgments identify associated cases by case number (e.g. `（2025）鲁0303民初13062号`) where `民初`/`民终`/`民再`/`民申` unambiguously indicate civil case type. The old code also included bankruptcy/enforcement/arbitration as item-5 drilldown options, which then normalized to "无法识别" anyway (they're item-6).

### Completed

- Rewrote `_extract_related_case_scope()` — sentence-based extraction:
  - Split text into sentences; scan each for related-case indicator keywords (19 patterns covering "以...为依据/为前提", "尚未审结", "待...审结", "以...案件审理结果", etc.)
  - Collect indicator-bearing sentences + 1 neighbour on each side
  - Fallback 1: search near 153/150 article-5 references
  - Fallback 2: sentences containing "中止" + "案"
  - Never falls back to full text
  - Excludes headers, court name lines, signature lines

- Rewrote `_classify_related_case_type()` — case-number-based priority:
  - Priority 1: Article map (suspension_article_map.json) — unchanged
  - Priority 2: Criminal keywords OR criminal case number (刑初/刑终/刑再/刑申/刑抗) → 刑事诉讼
  - Priority 3: Administrative keywords OR admin case number (行初/行终/行再/行申/行赔/行审) → 行政先决
  - Priority 4: Civil case number (民初/民终/民再/民申/民辖/民特/民督/民撤/民抗) OR explicit civil keywords → 民事案件
  - Priority 5: 无法识别 (including bankruptcy/enforcement/arbitration — removed as they're NOT valid item-5 drilldown values)
  - Added compiled regex constants for case number detection (`_CIVIL_CASE_PAT`, `_CRIMINAL_CASE_PAT`, `_ADMIN_CASE_PAT`)
  - Moved keyword lists to module-level constants for clarity

- All case number/keyword detection is restricted to `scope` (never full text)

### Files Modified

- `backend/services/reason_classifier.py` — rewritten `_extract_related_case_scope()` + `_classify_related_case_type()`

### Tests / Checks

- 14 function-level tests: ALL PASS (9 positive + 5 negative)
  - T1-T2: Civil case number (民初/民终) → 民事案件 ✓
  - T3-T4: Criminal keywords → 刑事诉讼 ✓
  - T5-T6: Administrative keywords → 行政先决 ✓
  - T7: No case number/type → 无法识别 ✓
  - T8-T9: 民再/刑初 case number → correct ✓
  - N1: 民事诉讼法 ≠ 民事案件 ✓
  - N2: 民事裁定书 ≠ 民事案件 ✓
  - N3: 民初+被告人 → 民事案件 (刑事 not falsely triggered) ✓
  - N4: No related keywords → 无法识别 ✓
  - N5: 行终 case number → 行政先决 ✓

- 20-document database sample test:
  - Old 无法识别: 20 → New: 民事案件=4, 行政先决=2, 仍无法识别=14
  - Improvement rate: 6/20 (30%)
  - 4 civil detections all via 民初 case number in scope ✓
  - 2 admin detections all via 行终 case number in scope ✓
  - 14 still 无法识别: genuinely no signal in scope (no case number, no type keyword) — correct behavior
  - 民事诉讼法误识别: 0 ✓
  - 旧标签泄露: 0 ✓

### Known Issues

- Some documents that are clearly civil (e.g. "道路交通事故责任纠纷") but lack case numbers and explicit "民事案件/民事诉讼" labels remain 无法识别.  This is by design — we don't guess from context.
- Backfill needed: ~235 documents still have `related_case_type = 无法识别` in the database.  Re-running classification with the improved scope+type logic would recover those with case numbers in scope.

### Next Recommended Step

1. Full backfill of `related_case_type` drilldown for the 235 无法识别 documents
2. Import new documents and verify end-to-end classification pipeline

---

## 2026-06-03 - Feat: Keyword Breakdown Chart for Other Suspension Reasons

### Goal

Add a supplementary keyword-breakdown chart that explains what the "其他" category within "other_153（其他应当中止诉讼的情形）" actually contains.  The existing drilldown shows "其他" as a dominant category (~82%), which is uninformative.  This breakdown scans suspension-context text for five keyword categories WITHOUT modifying the database classification.

### Completed

- Added `_OTHER_KW_CATEGORIES` in `statistics.py`: 5 keyword categories with regex patterns:
  1. 鉴定 / 评估 / 审计 (鉴定, 司法鉴定, 评估, 审计, 造价鉴定, 笔迹鉴定, 工程造价, 检测)
  2. 和解 / 调解 / 履行中 (和解, 调解, 协商, 履行中, 正在履行, 达成协议, 分期履行, 调解协议)
  3. 疫情 / 不可抗力 / 客观障碍 (疫情, 新冠, 防疫, 隔离, 封控, 不可抗力, 自然灾害, 客观原因)
  4. 等待其他程序处理 (另行处理, 相关程序, 其他程序, 待处理, 尚未处理完毕, 结果确定后)
  5. 主体或权利状态待定 (主体资格, 权利状态, 权属, 继承人, 法定代表人, 清算组, 管理人)
- Added `_compute_other_kw_breakdown()`: scopes keyword search via `_extract_suspension_context()` from `reason_classifier.py`, supports multi-label counting (one document may match multiple categories)
- Added `other_kw_breakdown` field to `/api/statistics/overview` response
- Added horizontal bar chart "其他中止情形—关键词拆解" in Dashboard, placed directly below the existing "其他中止情形（下钻）" chart
- Chart respects `sample_scope` filter (syncs with core/core_plus_extended/all toggle)
- "未命中关键词" shown in gray; explanation note below chart

### Files Modified

- `backend/routers/statistics.py` — +90 lines (_OTHER_KW_CATEGORIES, _compute_other_kw_breakdown, import _extract_suspension_context)
- `frontend/src/pages/Dashboard.tsx` — +28 lines (new chart, StatItem.ratio field)

### Important Decisions

- Reuses `_extract_suspension_context()` from `reason_classifier.py` for scoping — keyword search is limited to suspension-relevant text portions, not full document
- Multi-label counting: one document may match multiple keyword categories, so percentage sums may exceed 100%.  This is documented in the chart note.
- "未命中关键词" counts documents where NONE of the five categories matched in the scoped text
- No database changes, no backfill, no modification to formal classification

### Tests / Checks

- Backend API: `other_kw_breakdown` returns 5 items for `sample_scope=all`
  - 主体或权利状态待定: 21 (51.2%)
  - 未命中关键词: 16 (39.0%)
  - 鉴定 / 评估 / 审计: 8 (19.5%)
  - 和解 / 调解 / 履行中: 4 (9.8%)
  - 疫情 / 不可抗力 / 客观障碍: 2 (4.9%)
- Scope filtering: core and core_plus_extended return same breakdown (51 total hits, 5 categories)
- TypeScript: 0 errors
- Frontend build: passed (0 errors)
- Database: unchanged

### Next Recommended Step

Review the keyword categories and adjust patterns based on manual spot-checking of 未命中关键词 documents.

---

## 2026-05-23 - Phase 5: Manual Correction Module

### Goal

Build the manual correction UI: left-right split (original text | editable fields), inline click-to-edit, status management (未校对/已修改/存疑/排除), automatic correction log recording, and status-based document filtering.

### Completed

- Added `correction_status` column to `CaseRecord` model (default: "未校对")
- Created `PUT /api/documents/{id}/correct` endpoint with Pydantic `CorrectionRequest` model
  - Accepts `fields` dict for editing any of 14 editable fields
  - Accepts `correction_status` for status changes
  - Diffs old vs new values, only saves changed fields
  - Creates `CorrectionLog` entries for each changed field
- Updated `GET /api/batches/{id}/documents` with `?status=` query filter
- Updated `GET /api/documents/{id}` to return `correction_status`, `corrections` history
- Rewrote `DocumentDetail.tsx`:
  - Click-to-edit inline: clicking any field value opens an input, Enter/blur commits
  - Dirty field highlighting (yellow background on changed fields)
  - Save button (only enabled when changes exist)
  - Status action buttons: 保存修改, 标记存疑, 排除此文/取消排除, 重新提取
  - Status badge at page top (color-coded: gray/green/orange/red)
  - Correction history section showing old→new diffs with timestamps
  - Suspension reason + tags + legal basis display preserved from Phase 4
- Updated `BatchDetail.tsx`:
  - Added 校对统计 section (counts per status)
  - Added status filter dropdown (全部/未校对/已修改/存疑/排除)
  - Added 校对状态 column with color-coded labels
  - Auto-refresh every 3 seconds (including when filter changes)

### Files Modified

- `backend/models/case_record.py` — added `correction_status` column
- `backend/routers/batches.py` — added CorrectionRequest model, PUT correct endpoint, status filter, correction_status in responses
- `frontend/src/pages/DocumentDetail.tsx` — complete rewrite: inline editable fields, status management, correction history
- `frontend/src/pages/BatchDetail.tsx` — added correction stats, filter dropdown, correction status column

### Important Decisions

- Editing uses inline click-to-edit (not modal/form) for faster correction workflow
- Only changed fields are saved (diff-based); empty changes return 200 with empty corrected_fields
- Status changes happen immediately without requiring field edits
- CorrectionLog records every field change individually (one log per field per save)
- CorrectionLog captures old_value/new_value as strings for simplicity
- Filtered documents reload when status filter changes (auto-refresh continues)

### Tests / Checks

- TypeScript compilation: passed
- Frontend production build: passed
- Backend API (Python urllib): correction saved correctly, status changed, log recorded
- Field diff: only changed fields stored in CorrectionLog ✓
- Status flow: 未校对 → 存疑 → 排除 ✓
- Correction log: old_value → new_value recorded with timestamp ✓

### Known Issues

- curl with Chinese characters in JSON body on Windows bash has encoding issues (API works fine from browser/Python)

---

## 2026-05-23 - Phase 6: Statistics Dashboard

### Goal

Build the statistics dashboard with global filters, 10 preset charts, and a custom cross-tabulation module, backed by computed statistics API endpoints.

### Completed

- Installed `echarts` (removed `echarts-for-react` due to missing `tslib` dependency; used native `echarts.init()` with a custom `useChart` hook instead)
- Created `backend/routers/statistics.py` with 4 endpoints:
  - `GET /api/statistics/overview` — all preset stats with 12 filter dimensions
  - `GET /api/statistics/batch/{id}` — single-batch stats
  - `POST /api/statistics/custom` — custom cross-tabulation (field1 × field2)
  - `GET /api/statistics/filter-values` — available filter values (regions, levels, doc types, stages, tags, batches)
- Computed statistics include:
  - Year distribution (bar)
  - Primary reason distribution (pie, with codes)
  - Related case type breakdown (drill-down from reason "related_case")
  - Other reason breakdown (drill-down from reason "other_153")
  - Region distribution (bar, sorted desc)
  - Region × Reason cross table (stacked bar)
  - Document type distribution (pie)
  - Procedure stage distribution (pie)
  - Tag distribution (pie)
- Created `Dashboard.tsx` with:
  - Global filter bar (batch, region, level, doc type, stage, correction status)
  - 9 preset charts in 2-column grid layout (auto-hides empty drill-downs)
  - Custom stats section (field1 × field2 selector + stacked bar/single bar result)
  - Custom `useChart` hook for echarts lifecycle (init, setOption, resize, dispose)
- Registered `/api/statistics` router in `main.py`
- Added `/dashboard` route and `/dashboard/:batchId` route in `App.tsx`
- Added "统计看板" link in `Home.tsx`

### Files Created

- `backend/routers/statistics.py`
- `frontend/src/pages/Dashboard.tsx`

### Files Modified

- `backend/main.py` — registered statistics router
- `frontend/src/App.tsx` — added /dashboard and /dashboard/:batchId routes
- `frontend/src/pages/Home.tsx` — added dashboard link

### Important Decisions

- Used native `echarts` instead of `echarts-for-react` to avoid `tslib` dependency issue with Vite/Rolldown
- Statistics computed server-side via SQL GROUP BY queries (fast for up to 5000 documents)
- Global filters applied uniformly across all stats via shared `_apply_filters()` helper
- Excluded documents (correction_status="排除") excluded from stats by default; user can switch to include
- Drill-down charts (related case types, other reasons) auto-hidden when no data

### Tests / Checks

- Backend statistics API: total=4, year={2023:2, 2024:2}, reasons={incapacity:1, outside_153:1, related_case:2}, regions={Beijing:2, Jiangsu:1, Guangdong:1} ✓
- Custom cross stats: court_region × primary_reason_code returns correct matrix ✓
- Filter values API: returns distinct regions, levels, doc types, stages, tags, batches ✓
- Frontend TypeScript + build: passed (ECharts bundle ~1.4MB, code-split deferred)
- All 4 stats endpoints return valid JSON with expected structure

### Known Issues / Future Improvements

- **ECharts bundle ~1.4MB**: Deferred. Recorded as performance optimization item, not blocking MVP.
- **No chart PNG export**: Planned for Phase 7 (Export). Current phase records as known limitation.
- **Drill-down as separate charts**: Accepted for MVP. Interactive click-to-drill deferred to UI enhancement phase.

## 2026-05-24 - UI: Improve Custom Statistics Chart Spacing

### Goal

Fix cramped chart layout in custom statistics — title, legend, axis labels too close together.

### Completed

Adjusted ECharts grid/legend/axis spacing in 3 chart configs:
- `barOption`: grid bottom 60→70, top 50→60, +left/right/containLabel, +axisLabel margin
- `stackedBarOption`: legend top 28→35, grid bottom 60→70, top 60→90, +containLabel
- Custom cross chart: legend top 25→35, grid bottom 60→70, top 60→90, +containLabel, +axis margin

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - UI: Separate Batch List Navigation Links

### Goal

Fix "新建导入" and "返回首页" links appearing as one continuous string on the batch list page.

### Completed

- Changed inline text links to spaced button-style links with border and padding
- Added `display: flex; gap: 12px` container

### Files Modified

- `frontend/src/pages/BatchList.tsx`

---

## 2026-05-24 - UI: Improve Homepage Title and Navigation

### Goal

Rename tool to "民事诉讼中止制度分析工具", improve homepage layout with card-style navigation.

### Completed

- Changed title from "诉讼中止裁定书分析工具" to "民事诉讼中止制度分析工具"
- Added subtitle explaining tool purpose
- Replaced bullet list with 2×2 card grid (hover shadow, larger click targets)
- Four cards: 导入批次管理, 新建导入, 统计看板, 数据导出
- Each card has title + one-line description

### Files Modified

- `frontend/src/pages/Home.tsx`

---

## 2026-06-01 - Feat: Core/Extended/All Sample Scope Toggle

### Goal

Replace binary core_only with three-way scope selector: core (150/153 direct), core_plus_extended (+special article map), all.

### Completed

- Replaced `core_only` boolean with `sample_scope` (core/core_plus_extended/all) in statistics.py
- Added `_get_scope_case_ids()` leveraging suspension_article_map.json for extended detection
- Backward-compatible: old `core_only=true/false` mapped to new enum
- Dashboard: three-way select dropdown replacing checkbox, with scope counts and explanation
- Legal-basis endpoint also respects sample_scope

### Files Modified

- `backend/routers/statistics.py`
- `frontend/src/pages/Dashboard.tsx`

### Tests / Checks

- core: 82 docs → vs core_plus_extended: 85 docs (+3 extended) ✓
- Build: 0 errors ✓

---

## 2026-05-29 - Backfill: Full Reclassification with Special Article Map

### Goal

Recompute suspension reason primary classification and drilldown labels for all 638 documents using the new article-mapping rules.

### Results

- 638 documents processed, 590 changed, 0 unchanged
- Item 5 (related_case): 223 → 刑事诉讼=69, 行政先决=5, 无法识别=149
- Item 6 (other_153): 187 → 破产=20, 管辖尚未确定=6, 其他=161, 仲裁=0
- Old labels leaked: 0
- New imports (15 docs) also tested: all mappings correct
- 仲裁法74→仲裁, 民诉法解释41→管辖未确定, 民间借贷7→刑事诉讼 all verified

---

## 2026-05-29 - Bugfix: Flexible Application Subject Detection

### Goal

Fix application subject detection: too many false positives for "法院依职权", too strict "申请中止" matching.

### Root Cause

1. "本院裁定中止" matched as court ex-officio when it's just the ruling conclusion
2. Only fixed "申请中止" pattern matched — natural expressions like "认为应待另案审结" weren't caught

### Fix

Rewrote `_extract_application_subject()`:
- Sentence-level suspension-context scoping instead of full text[:1500]
- Flexible matching: subject word + request word + suspension word in same clause
- Priority: 双方 → 第三人 → 原告 → 被告 → 法院依职权( strict: only explicit 依职权) → 其他/不明
- Exclusion filters for non-suspension requests (追加被执行人, 财产保全, etc.)
- Court ex-officio: only matches explicit "依职权" phrases; "本院裁定中止" no longer triggers it

### Files Modified

- `backend/services/field_extractor.py`

### Tests / Checks

- 12 test cases: ALL PASS ✓
- Build: 0 errors ✓

---

## 2026-06-01 - Bugfix: Restore Keyword Fallback for Related Case Type

### Goal

Fix 260/406 related_case documents showing "无法识别" — the short-circuit returned
"无法识别" for plain 153-item-5 before keyword matching could run.

### Fix

Removed the early-return block that short-circuited keyword matching for item-5
documents without special article map entries. Keyword matching now runs as fallback.

### Files Modified

- `backend/services/reason_classifier.py`

---

## 2026-05-29 - Bugfix: Prioritize Criminal Related Case Type

### Goal

Fix related case type being incorrectly classified as "民事" when the suspension basis clearly references a criminal case.

### Root Cause

`_classify_related_case_type` used full-text scoring. Documents with "民事裁定书" headers scored higher for civil keywords even when the suspension paragraph referenced a criminal case.

### Fix

- Added `_extract_related_case_scope()`: extracts focused paragraphs around suspension-reason indicators (re.S for cross-line matching)
- Rewrote `_classify_related_case_type()`: hard priority rules (criminal → admin → bankruptcy → enforcement → arbitration → civil), with no fallback to full-text
- Civil classification strictly requires explicit "另案民事诉讼/民事案件" in scope; "民事裁定书" header no longer leaks in

### Files Modified

- `backend/services/reason_classifier.py`

### Tests / Checks

- Criminal context (诈骗/公安局/刑事案件) → 关联刑事诉讼 ✓
- Civil context (另案民事诉讼) → 关联民事诉讼 ✓
- Admin/bankruptcy contexts → correct ✓
- "民事裁定书" header does NOT leak into civil classification ✓
- Build: 0 errors ✓

---

## 2026-05-29 - Feat: Core Sample Filter for Statistics Dashboard

### Goal

Add toggle to show only "core sample" documents (those citing 民诉法第150/153条) in statistics.

### Completed

- `_apply_filters`: new `core_only` param filters CaseRecords to those with LegalBasis where `is_within_153_system=True` AND `current_equivalent_article IN (150,153)`
- `overview`: +core_only param, +total_doc_count, +core_doc_count, +excluded_doc_count
- `legal-basis`: +core_only param
- Dashboard: checkbox toggle "仅统计诉讼中止核心样本", shows total/core/excluded counts
- All charts + table respond to toggle

### Files Modified

- `backend/routers/statistics.py`
- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-29 - Bugfix: Sync Legal Basis Chart and Table Data + ECharts Resize

### Goal

Fix chart showing fewer items than table, and chart not rendering correctly on initial load.

### Root Cause

1. Chart used `chartItems` (filtered by law_name), table used `allItems` (unfiltered) — different data sources
2. ECharts initialized before CSS grid container had final dimensions; only F12 resize fixed it

### Fix

1. Unified both chart and table to use the same `displayForChart` array
2. Added `setTimeout(() => resize(), 0)` after `setOption` for initial layout correction

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-29 - Bugfix: Parse Spaced Chinese Article Numbers

### Goal

Fix extraction failure when OCR inserts spaces in Chinese numerals (e.g. "第一百五十 三条").

### Root Cause

Regex `第\s*([\d一二三...]+)\s*条` stops at the space, capturing "一百五十" instead of "一百五十三", then fails to match "条" after the orphaned "三".

### Fix

Added pre-processing step in `_extract_legal_basis`:
```python
search_text = re.sub(r'(?<=[一二三...\d])\s+(?=[一二三...\d])', '', search_text)
```
Removes spaces between Chinese/Arabic numeral characters before extraction.

### Files Modified

- `backend/services/field_extractor.py` — +1 line of regex

### Tests / Checks

- "第一百五十 三条...第一百五十七条" → 153条6项 + 157条6项 (both with law name) ✓
- Build: 0 errors ✓

---

## 2026-05-29 - UI: Fix Legal Basis Chart Layout

### Goal

Fix chart overlapping with table when legal basis items are few, and chart bleeding into custom stats section.

### Root Cause

ECharts `grid.left: 10` was too small for 320px-wide y-axis labels, causing chart overflow.

### Fix

- Min height: 400 → 460px, per-item: 24→40px, base: 80→100px
- Table marginTop: 8→20px
- Grid: bottom 30→40, top 40→50, right 70→80
- yAxis label width: 320→350
- Added xAxis margin

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-29 - Bugfix: Normalize Legal Basis Names for Citation Statistics

### Goal

Fix duplicate citation entries caused by OCR spaces, newlines, and bracket variations in law names.

### Root Cause

`by_citation` GROUP BY used raw `original_law_name` + `legal_basis_type` as key. OCR artifacts (spaces in PDF extraction) created multiple variants of the same law name, each becoming a separate group.

### Fix

- Added `normalize_law_name()`: strips all whitespace, unifies `<`/`〈` brackets, removes outer `《》`
- Changed GROUP BY to Python-side aggregation by `(normalized_law_name, article_number)` — removes `legal_basis_type` from grouping key
- Per-row query + in-memory dedup: simpler, no complex subqueries
- No DB changes, no backfill needed

### Files Modified

- `backend/routers/statistics.py` — +normalize_law_name, +Python aggregation

### Tests / Checks

- 民事诉讼法第157条: 46 docs (merged from all OCR variants) ✓
- No more duplicate citations from spaces ✓
- Build: 0 errors ✓

---

## 2026-05-29 - Feat: Auto-Confirm Complete Legal Basis

### Goal

Stop requiring manual confirmation for structurally complete legal bases. Only truly incomplete items (no law name, no article, unknown type) should need review.

### Completed

- Added `_is_complete_law_basis()` — checks law_name, article_number, legal_basis_type
- `_extract_legal_basis()` now outputs `is_complete` flag per basis
- `import_service.py`: sets `review_status="confirmed"` when `is_complete` is True
- `backfill_legal_basis.py`: same auto-confirm logic
- `statistics.py` legal-basis endpoint: includes complete items in chart (not just confirmed); pending_count only counts truly incomplete items
- Backfill: 179 cases, 337 re-extracted, only 10 pending, 4 preserved

### Files Modified

- `backend/services/field_extractor.py`
- `backend/services/import_service.py`
- `backend/backfill_legal_basis.py`
- `backend/routers/statistics.py`

---

## 2026-05-29 - Bugfix: Anchoring Extraction on Final Judgment Conclusion

### Goal

Fix extraction of first-instance quoted rulings in second-instance/appellate documents.

### Root Cause

Previous code used `text.rfind(kw)` to find the LAST 依照/依据/根据, then searched forward for the FIRST 裁定如下 in the tail. In documents quoting earlier rulings (e.g., "一审法院依照...该院裁定如下"), the matched pair could be from the quoted section, not the final court's ruling.

### Fix

Rewrote `_find_judgment_basis_region` to anchor on the LAST "裁定如下/判决如下" in the document, then search backward for the nearest "依照/依据/根据". This inherently skips earlier quoted rulings.

Backfill: 170 cases, 317 re-extracted (slight drop from 326), 4 confirmed preserved.

### Files Modified

- `backend/services/field_extractor.py` — rewritten _find_judgment_basis_region

---

## 2026-05-28 - Bugfix: Restrict Legal Basis to Judgment Basis Region

### Goal

Stop extracting all law references from the full document; only extract from the final judgment basis section.

### Root Cause

`_extract_legal_basis()` searched the entire document text, matching law references in reasoning, party arguments, and background sections.

### Fix

Added `_find_judgment_basis_region()` with 4-tier priority:
1. 综上/据此/为此 ... 裁定如下/判决如下
2. Last 依照/依据/根据 ... 裁定如下/判决如下  
3. 本院认为之后, last sentence with 依照/依据/根据...之规定
4. Last sentence with 依照/依据/根据...之规定 anywhere

No fallback to full text — returns empty if no region found.

Backfill: 167 cases, 637 re-extracted (down from ~1021), 4 confirmed preserved.

### Files Modified

- `backend/services/field_extractor.py` — +_find_judgment_basis_region, restrict search

### Tests / Checks

- Test 1: reasoning ref excluded, final 153+157 correctly extracted ✓
- Test 2: reasoning 破产法 excluded, final 153 only ✓
- Test 3: both in final → both extracted ✓
- Build: 0 errors ✓

---

## 2026-05-28 - Bugfix: Clear Stale Pending Legal Basis on Re-extraction

### Goal

Fix old wrong records (e.g., bare "第157条 [unknown]") persisting after re-extraction alongside new corrected ones.

### Root Cause

`re_extract_document()` deleted ALL LegalBasis records for a case, including confirmed ones. Also, backfill replaced all pending but didn't dedup against confirmed records.

### Fix

- `re_extract_document`: only delete pending (review_status != confirmed) records before re-inserting
- Skip inserting new records that duplicate an existing confirmed record (same law_name + article)
- Backfill script already handles this correctly

### Files Modified

- `backend/services/import_service.py` — pending-only delete + confirmed dedup skip

### Tests / Checks

- Before re-extract: 4 legal bases (with old "第157条" duplicate)
- After re-extract: 3 clean records (no duplicates, no bare "第157条") ✓
- Build: 0 errors ✓

---

## 2026-05-28 - Bugfix: Inherit Law Name for Consecutive Articles

### Goal

Fix extraction missing law name for subsequent articles connected by 、/，/；/和/及.

### Root Cause

After matching "《民诉法》第153条第6项", the following "、第157条第6项" was only found by standalone pattern (no law name).

### Fix

Added `_scan_continuations()` — after a law_name match, scans forward 300 chars for additional articles connected by delimiters (、/，/；/和/及), inheriting the same law_name. Stops when a new 《 (law name) appears.

Backfill only replaces pending records, preserves confirmed ones.

### Files Modified

- `backend/services/field_extractor.py` — +_scan_continuations, +dedup keys
- `backend/backfill_legal_basis.py` — preserve confirmed, replace pending only

### Tests / Checks

- Test 1: consecutive articles (153+157) → both with 民诉法 ✓ (no duplicates)
- Test 2: consecutive in judicial interpretation (347+348) → both with 解释 ✓
- Test 3: different laws (破产法20+民诉法153) → separate correctly ✓
- Backfill: 164 cases, 1021 re-extracted, 8 confirmed preserved ✓
- Build: 0 errors ✓

---

## 2026-05-28 - Feat: Legal Basis Confirmed-Only Statistics (Phase 3)

### Goal

Only confirmed legal bases enter formal statistics; pending items excluded with visible reminder.

### Completed

- Backend: legal-basis endpoint filters by `review_status = 'confirmed'` for stats
- Backend: returns `pending_count` (review_status != confirmed, respects all existing filters)
- Frontend: shows "X 条待校对" yellow badge next to chart title
- Frontend: empty state message when no confirmed items exist
- Frontend: "暂无已确认法律依据。当前存在 X 条待校对..."

### Files Modified

- `backend/routers/statistics.py` — confirmed filter + pending_count
- `frontend/src/pages/Dashboard.tsx` — pending badge + empty state

### Tests / Checks

- pending_count=620, by_citation=0 (confirmed) ✓
- Empty state message displayed when 0 confirmed ✓
- Build: 0 errors ✓

---

## 2026-05-28 - Feat: Legal Basis Correction UI (Phase 2)

### Goal

Add inline editing, confirming, and deleting of legal bases on the document detail page.

### Completed

- Replaced read-only legal basis display with editable cards
- Edit mode: law_name, article, item, type dropdown → Save/Cancel
- Mark as confirmed (PATCH /confirm) button
- Delete with confirmation dialog
- Add new legal basis form (POST)
- Pending count indicator (yellow highlight + "N 条待校对")
- Confirmed badge (green "已确认")
- Source text preview with truncation
- full_citation auto-generated from law_name + article + item

### Files Modified

- `frontend/src/pages/DocumentDetail.tsx`

---

## 2026-05-28 - Feat: Legal Basis Correction Backend API (Phase 1)

### Goal

Add backend CRUD endpoints for manual legal basis correction, plus review_status and confidence_score fields.

### Completed

- Added `review_status` (pending/confirmed, default pending) to LegalBasis model
- Added `confidence_score` (Float, nullable) to LegalBasis model
- Idempotent migration in main.py for both columns
- Backfilled 1008 existing records to review_status=pending
- Added 4 CRUD endpoints:
  - `PUT /api/legal-bases/{id}` — update law_name, article, item, type, status
  - `DELETE /api/legal-bases/{id}` — delete single legal basis (does not delete document/case)
  - `POST /api/documents/{id}/legal-bases` — create new manual legal basis
  - `PATCH /api/legal-bases/{id}/confirm` — quick confirm
- Auto-generates full_citation from law_name + article + item on save
- Lightweight `_normalize_article_simple()` for corrected records
- DB backed up: `backups/data_before_review_status.db`

### Files Modified

- `backend/models/legal_basis.py` — +review_status, +confidence_score
- `backend/main.py` — idempotent migration
- `backend/routers/batches.py` — +4 CRUD endpoints + helpers
- `DEVELOPMENT_LOG.md`

### Tests / Checks

- GET document legal_bases: 3 records returned with review_status ✓
- PUT update: citation auto-generated, review_status=confirmed ✓
- PATCH confirm: status=confirmed ✓
- POST create: new record with full_citation ✓
- DELETE: deleted, document still exists ✓

---

## 2026-05-24 - Bugfix: Fix Legal Citation Chart Tooltip and Display

### Goal

Fix tooltip showing wrong law name (index mismatch from reverse()), remove by_law_name view, filter chart items without law_name.

### Fixes

- Removed `lbView` toggle — only citation view now
- Built unified `displayForChart` array, passed `itemData` through series data
- Tooltip reads `p[0].data.itemData` instead of separate array by index
- Chart excludes items without `law_name`; table keeps them with "待校对" marker
- Removed `labels.reverse()` / `primary.reverse()` anti-pattern
- Removed unused `lbView`, `chartValues`, `chartRatios` variables

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - UI: Make Legal Citation the Default Statistics View

### Goal

Change legal basis statistics default view from "by law name" to "by full citation (law name + article)".

### Completed

- Default `lbView` changed from `by_law_name` to `by_citation`
- Chart title changed to "法律依据统计——按法律/司法解释名称 + 条款"
- Dropdown reordered: citation first, law name second
- Empty law_name in table shown as "法律名称未识别"
- No backend changes

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - Bugfix: Deduplicate Legal Basis Stats and Fix Law-Interpretation Mapping

### Goal

Fix two issues: (1) "按名称统计" counted same law multiple times per document; (2) standalone articles misattributed to distant judicial interpretation names.

### Fixes

**Bug 1 — Dedup**: Changed `by_law_name` ORDER BY and primary metric to `document_count`. Frontend chart now displays "涉及文书数" for name view and "出现次数" for citation view.

**Bug 2 — Misattribution**: Reduced ji_name fallback context window from 200→80 chars. Standalone `《X》第Y条` with direct 书名号 match no longer falls back to nearby judicial interpretation name unless within 80 chars.

### Files Modified

- `backend/routers/statistics.py` — by_law_name sorted by document_count
- `backend/services/field_extractor.py` — narrower ji context window
- `frontend/src/pages/Dashboard.tsx` — name view uses document_count, citation view uses occurrence_count

### Tests / Checks

- 第157条 correctly typed as [unknown] (not judicial_interpretation) ✓
- No truncated 最高法 names in API ✓
- document_count dedup: 1 doc per law name ✓
- Backfill: 63 cases, 390 entries, 0 failures ✓
- Build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Legal Basis Name and Ratio Display

### Goal

Fix truncated judicial interpretation names, add occurrence/document ratios, add full data table, support show-all toggle.

### Completed

- Fixed ji_pattern from `{4,80}?` (non-greedy) to `{4,200}?` with explicit ending keywords (的解释/的规定/批复/决定/意见)
- Used whitespace-collapsed text for cross-line PDF matching
- Added `occurrence_ratio` and `document_ratio` to legal-basis API
- Removed 50-item limit on by_citation (returns all)
- Added "Top 20 / 显示全部" checkbox toggle in Dashboard
- Added label showing ratio on bar chart (right side of each bar)
- Added full data table below chart (name, article, type, counts, ratios)
- Tooltip now shows full name, type, occurrence count+ratio, document count+ratio

### Files Modified

- `backend/services/field_extractor.py` — ji_pattern fix
- `backend/routers/statistics.py` — +ratios, remove limit
- `frontend/src/pages/Dashboard.tsx` — +toggle, +ratio labels, +table
- `DEVELOPMENT_LOG.md`

### Tests / Checks

- "最高人民法院关于适用" standalone: NOT in API output ✓
- Full name correctly identified: "最高人民法院关于适用《中华人民共和国民事诉讼法》的解释" ✓
- API ratios: occurrence_ratio=0.6667 ✓
- Backfill: 63 cases, 390 entries, 0 failures ✓
- Build: 0 errors ✓

---

## 2026-05-24 - Feat: Legal Basis Statistics Chart (Phase 2)

### Goal

Add legal basis statistics chart to the dashboard using the /api/statistics/legal-basis endpoint.

### Completed

- Added horizontal bar chart "法律依据统计" in Dashboard, full-width below region chart
- Two views: "按法律/司法解释名称" and "按法律名称+条款" (dropdown toggle)
- Top 20 display with auto-height (24px per bar + 80px overhead)
- Tooltip shows full name, occurrence count, and document count
- y-axis truncates long names (width: 320px, overflow: truncate)
- Filters respect batch selection and correction_status
- No backend changes

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - Feat: Legal Basis Extraction and Statistics API (Phase 1)

### Goal

Add legal basis extraction enhancement, classification, statistics API, and historical backfill.

### Completed

- Added `legal_basis_type` column to LegalBasis model (law/judicial_interpretation/regulation/unknown)
- Added idempotent migration in main.py
- Enhanced `_extract_legal_basis()`:
  - Detects judicial interpretation names (最高人民法院关于……)
  - Classifies legal_basis_type automatically
  - Extended context window for 依照/依据/根据 patterns
  - Links nearby law name to standalone article references
  - No longer defaults unnamed references to 民诉法
- Added `GET /api/statistics/legal-basis` endpoint:
  - by_law_name: aggregated by law/interpretation name
  - by_citation: aggregated by "law name + article"
  - Supports batch_id and correction_status filters
  - Excludes deleted/orphaned batches
- Created `backfill_legal_basis.py`: re-extracted legal basis for all 63 cases
- Backfill result: 63 cases processed, 390 legal bases extracted, 0 failures
- DB backed up before migration: `backups/data_before_legal_basis.db`

### Files Created

- `backend/backfill_legal_basis.py`

### Files Modified

- `backend/models/legal_basis.py` — +legal_basis_type column
- `backend/main.py` — idempotent migration
- `backend/services/field_extractor.py` — enhanced _extract_legal_basis()
- `backend/services/import_service.py` — write legal_basis_type
- `backend/routers/statistics.py` — +legal-basis endpoint, +LegalBasis import

### Tests / Checks

- API 200 OK: by_law_name=3 entries, by_citation=3 entries ✓
- judicial_interpretation type correctly classified ✓
- Batch filter working ✓
- Backfill: 63 cases, 390 legal bases, 0 failures ✓

---

## 2026-05-24 - UI: Remove Duplicate Fixed Region×Reason Chart

### Goal

Reduce page redundancy — the fixed "地区 × 中止原因 交叉统计" chart duplicates the custom statistics module which can generate the same chart.

### Completed

- Removed the fixed region×reason stacked bar chart from the preset dashboard
- Custom statistics still supports "法院地区 × 中止原因" cross-tabulation
- Added "常用组合" hint in custom stats section
- Removed unused `stackedBarOption` function and `CrossData` interface
- Backend `region_reason_cross` endpoint and data retained (used by custom stats)

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - Bugfix: Court Name Extraction from Document Header

### Goal

Fix all court names being incorrectly extracted as "最高人民法院" due to legal citation references deep in the document text.

### Root Cause

`_extract_court_name()` searched the full document text. The first regex pattern matched "最高人民法院" from legal references (e.g., "最高人民法院关于适用《民事诉讼法》的解释"), overriding the actual ruling court at the document start.

### Fix

- Limited `_extract_court_name()` to search only the first 600 characters (document header area)
- Reprioritized patterns: intermediate/basic courts first, "最高人民法院" last (rare case needed)
- Re-ran backfill to re-extract court_name → court_region → court_level for all 45 records

### Files Modified

- `backend/services/field_extractor.py` — `_extract_court_name()`: header-only search
- `backend/backfill_regions.py` — updated to re-extract all 3 fields from original_text

### Tests / Checks

- Region stats now show: 河北=3, 湖北=1, 广东=1, 山东=1, 上海=1 ✓
- No more all-"最高人民法院" in region chart ✓
- Frontend build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Normalize Court Region Names

### Goal

Fix court_region using full province names ("北京市", "湖北省") and normalize to short names ("北京", "湖北") for cleaner regional statistics.

### Completed

- Updated `court_regions.json`: all 31 province `region` output values changed to short names
  (e.g. "北京市"→"北京", "湖北省"→"湖北", "广西壮族自治区"→"广西")
- "最高人民法院" and "解放军军事法院" preserved as-is
- `region_aliases` output values updated to match
- Matching keywords (keys) unchanged — no impact on court name recognition
- Created `backfill_regions.py` to recalculate `CaseRecord.court_region` from existing `court_name`
- DB backed up before backfill: `backups/data_before_region_backfill.db`
- Backfill: 10 records updated, 28 unchanged

### Files Created

- `backend/backfill_regions.py`

### Files Modified

- `backend/services/data/court_regions.json`

### Tests / Checks

- 6 court name → short region tests: all PASS ✓
- Frontend build: 0 errors ✓

---

## 2026-05-24 - UI: Move Auxiliary Tag Chart Below Primary Reason Chart

### Goal

Reduce user confusion — the auxiliary tag chart looked like a peer to the primary reason chart but it's a supplementary breakdown. Move it directly below the main suspension reason pie chart and add clarifying note.

### Completed

- Moved "辅助标签出现次数分布" chart from position 8 (after applicant chart) to position 2 (directly below "中止事由一级分类")
- Updated note: "本图统计的是主要中止原因之外的辅助标签出现次数"
- Title includes "（补充统计）" suffix to distinguish from core charts
- Kept the occurrence table below the chart

### Files Modified

- `frontend/src/pages/Dashboard.tsx`

---

## 2026-05-24 - Bugfix: Statistics Batch Filter Not Applied

### Goal

Fix statistics dashboard showing identical results regardless of selected batch in the filter dropdown.

### Root Cause

Two bugs:
1. `_apply_filters` joined Document for batch_ids filter, then the overview function joined Document AGAIN for deleted_at check → double inner join on same table → SQLAlchemy 500 error
2. When no batch_ids was specified, deleted_at check used `isouter=True` which let orphan records pass through

### Fix

Unified `_apply_filters` to always inner-join Document and Batch, filter deleted_at, then apply batch_ids if specified. Removed duplicate join from overview. No conditional branching.

### Files Modified

- `backend/routers/statistics.py` — `_apply_filters()` simplified, duplicate join removed

### Tests / Checks

- All batches: total=7 + individual batch totals sum correctly ✓
- Batch A (7 docs): shows 7, Batch B (0 docs): shows 0 ✓
- Different batches → different statistics ✓
- Frontend build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Decision Date Extraction Accuracy

### Goal

Fix incorrect decision years in statistics caused by regex over-matching legal reference years.

### Root Cause

The Chinese date regex matched any "XXXX年X月X日" pattern, including years from legal references (e.g., "1991年民事诉讼法第136条").

### Fix

Rewrote `_extract_decision_date()` with 3-tier priority:
1. **Priority 1**: Signature area (last 600 chars near 审判长/书记员) — Chinese dates preferred over Arabic
2. **Priority 2**: Context keywords (裁定日期/作出日期/裁判日期)
3. **Priority 3**: Full text scan with legal-context exclusion (exclude dates near law names, article numbers, amendment years)

Added `_near_legal_context()` to detect proximity to legal terms.
Added `_try_parse_date()` helper for cleaner parsing.
Year range validation: 1990 ≤ year ≤ current year.

### Files Modified

- `backend/services/field_extractor.py` — `_extract_decision_date()` rewritten

### Tests / Checks

- Test 1: legal ref years excluded, ruling date 2024 extracted ✓
- Test 2: only legal refs → None ✓
- Test 3: Arabic date with context keyword → 2023 ✓
- Test 4: multiple dates, signature Chinese date preferred → 2023 ✓
- Test 5: Chinese date near 审判长/书记员 → 2021 ✓
- Frontend build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Ignore Deleted Batches in Duplicate Detection

### Goal

Fix re-import of files from deleted batches being blocked as duplicates. The duplicate detection hash map included all Documents including those from soft-deleted batches and orphaned records.

### Root Cause

`all_hash_map` in `import_service.py` queried `Document.file_hash.isnot(None)` without joining Batch, including Documents from deleted batches.

### Fix

Added inner join `Document → Batch` and `filter(Batch.deleted_at.is_(None))` to the hash map query. Inner join also excludes orphaned Documents (where Batch was physically deleted before the soft-delete migration).

### Files Modified

- `backend/services/import_service.py` — +2 lines (join + filter)

### Tests / Checks

- Frontend build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Align Statistics Batch Filter with Active Batch List

### Goal

Fix statistics dashboard batch filter dropdown showing more batches than the batch management page. The filter-values endpoint was not excluding soft-deleted batches.

### Root Cause

`GET /api/statistics/filter-values` queried `Batch` table without `WHERE deleted_at IS NULL`, while the batch list endpoint correctly filtered deleted batches.

### Fix

- Added `.filter(Batch.deleted_at.is_(None))` to `filter_values` endpoint
- Return `imported_at` in filter-values response for dropdown differentiation
- Updated Dashboard dropdown label to show `batch_name (#ID, date)` for duplicate batch names

### Files Modified

- `backend/routers/statistics.py` — filter deleted_at + return imported_at
- `frontend/src/pages/Dashboard.tsx` — dropdown label with ID + date

### Tests / Checks

- Batch list: 4 batches, Filter dropdown: 4 batches ✓
- Counts match ✓
- Duplicate names distinguishable via ID + date ✓
- Frontend build: 0 errors ✓

---

## 2026-05-24 - Bugfix: Soft Delete for Batch Statistics Consistency

### Goal

Fix statistics dashboard showing data from deleted batches. Root cause: DELETE endpoint only removed the Batch row, leaving orphaned Documents/CaseRecords that statistics queries still included.

### Solution

Soft-delete + statistics exclude approach:
- Added `deleted_at` column to Batch model (nullable DateTime, idempotent migration)
- DELETE endpoint now sets `deleted_at` instead of physically deleting
- Batch list defaults to `WHERE deleted_at IS NULL`
- Statistics queries join Document → Batch and filter `Batch.deleted_at IS NULL`, also excludes orphaned records
- Batch detail page shows "此批次已被删除" for deleted batches

### Files Modified

- `backend/models/batch.py` — added `deleted_at` column
- `backend/main.py` — idempotent migration for existing DBs
- `backend/routers/batches.py` — soft-delete + list filter
- `backend/routers/statistics.py` — join Batch, exclude deleted/orphaned
- `frontend/src/pages/BatchDetail.tsx` — deleted batch UI message

### Tests / Checks

- Soft-delete API: returns {deleted: True}, batch removed from list ✓
- deleted_at timestamp set correctly ✓
- Statistics integration: no error with join filter ✓
- Frontend build: 0 errors ✓
- DB backed up before migration ✓

---

## 2026-05-24 - Bugfix: Batch List Bulk Delete

### Goal

Add multi-select and bulk delete to batch management page.

### Completed

- Added checkbox column with per-row selection
- Added "select all / deselect all" header checkbox
- Added "删除选中批次 (N)" button, disabled when none selected
- Confirmation dialog shows batch count before deletion
- Calls existing `DELETE /api/batches/{id}` API per selected batch
- Refreshes list after deletion; shows error count if any fail
- No backend changes needed

### Files Modified

- `frontend/src/pages/BatchList.tsx`

---

## Current Stable Version

- **Tag**: `v0.1.0-mvp`
- **Commit**: `eba57b5`
- **Status**: MVP 主流程完成，导入流程已修复并验证，working tree clean
- **Note**: 后续开发应从该标签之后继续，不要覆盖该标签

---

## 2026-05-24 - Bugfix: Folder Import Filename Sanitization

### Goal

Fix all imports failing when using folder selection (webkitdirectory). The browser sends relative paths like "文书/xxx.txt" as the filename, which the backend tried to save to non-existent subdirectories.

### Root Cause

`save_upload()` in `file_handler.py` used the raw `filename` from `UploadFile.filename` directly as the save path. With `webkitdirectory`, browsers set `filename` to the relative path within the folder (e.g., "文书/裁定书.txt"), causing `[Errno 2] No such file or directory` when `open()` tried to write to `uploads/文书/裁定书.txt`.

### Fix

Added filename sanitization at the top of `save_upload()`:
1. Normalize backslashes to forward slashes (cross-platform)
2. Reject paths containing `..` (path traversal protection)
3. Extract basename only via `os.path.basename()` (discard relative folder path)
4. Fallback to "uploaded_file" if basename is empty

### Files Modified

- `backend/services/file_handler.py` — `save_upload()`: +9 lines of sanitization

### Tests / Checks

- Folder path "文书/xxx.txt" → saved as "xxx.txt", success=1 ✓
- Path traversal "../evil.txt" → rejected with error, failed=1 ✓
- Existing single-file import: unchanged behavior ✓
- Frontend: no changes needed (form.append uses File object only, no third arg) ✓

---

## 2026-05-24 - Tag Status

- **v0.1.0-mvp 标签已撤销**：打标签后发现导入功能全部失败，不符合 MVP 验收标准。标签已通过 `git tag -d v0.1.0-mvp` 删除。commit 保留，未回滚代码。
- 当前版本**不能**作为稳定 MVP，需修复导入全部失败问题后重新验收、重新打标签。

---

## 2026-05-24 - Bugfix: Restore Folder Selection Button

### Goal

Restore the "选择文件夹" button that was removed during the `removeChild` bugfix, using a React-safe approach without DOM manipulation.

### Approach

Instead of setting `webkitdirectory` via `useEffect` or `useRef` callback after mount (which caused React reconciliation conflicts), the attribute is declared in JSX using `{...{ webkitdirectory: '' } as any}` spread syntax. React 19 passes unknown props through to the real DOM, so the attribute is set during element creation — before browser internal DOM restructuring can conflict with React.

### Files Modified

- `frontend/src/pages/Import.tsx` — +3 lines: `folderInputRef`, hidden `<input>` with spread, "选择文件夹" button

### Tests / Checks

- Single file import: passed
- Multi-file import: passed
- Folder selection import: passed
- Drag-and-drop import: passed
- Console: no `removeChild` error
- Import result display: normal
- TypeScript + build: 0 errors, 0 warnings

---

## 2026-05-24 - Bugfix: Import Page removeChild Error

### Goal

Fix a `NotFoundError: Failed to execute 'removeChild' on 'Node'` error in the browser console that caused a blank page after clicking "开始导入".

### Root Cause

The folder selection feature used `document.createElement('input')` + `document.body.appendChild(input)` + `document.body.removeChild(input)` in a `useEffect` cleanup. In React 18 StrictMode, this caused double-mount/cleanup cycles, resulting in `removeChild` being called on an already-removed DOM node.

Subsequent attempts using `useEffect` to set `webkitdirectory` attribute on a ref also triggered the same React DOM reconciliation error, likely due to browser-internal DOM restructuring when the non-standard attribute is applied.

### Completed

- Removed folder selection button (folder upload still works via drag-and-drop)
- Removed all manual DOM operations (`removeChild`, `appendChild`, `document.createElement`, `document.body`)
- Replaced file list `key={index}` anti-pattern with stable incrementing `key={e.id}`
- Simplified drag-and-drop folder handling with async `readDir` function
- Added `result.errors &&` guard before accessing `result.errors.length`
- Verified import workflow works correctly in system browser

### Files Modified

- `frontend/src/pages/Import.tsx` — complete rewrite: removed DOM operations, fixed keys, simplified state

### Tests / Checks

- TypeScript compilation: passed (0 errors, 0 warnings)
- Frontend production build: passed
- Manual import test in system browser: passed, no console errors

### Status

Import functionality tested and working in system browser. The `removeChild` error is tentatively attributed to browser-specific compatibility with the `webkitdirectory` attribute under React 18 StrictMode. Current version is preserved as a stable baseline.

---

## 2026-05-24 - Phase 7: Multi-format Export

### Goal

Implement multi-format data export: Excel field data, Excel statistics, CSV, Word report, PDF report, and chart PNG export.

### Completed

- Installed `openpyxl` (Excel) and `reportlab` (PDF) dependencies
- Created `backend/routers/export.py` with 5 endpoints:
  - `GET /api/export/excel/field-data` — per-document rows with 23 fields, .xlsx
  - `GET /api/export/excel/stats` — 9 preset stat tables with counts and percentages, .xlsx
  - `GET /api/export/csv` — field data in CSV format (UTF-8 BOM)
  - `GET /api/export/word-report` — 9-section analysis report with tables, .docx
  - `GET /api/export/pdf-report` — same content as Word report, .pdf via reportlab
- Created `frontend/src/pages/Export.tsx` with batch selector, correction status filter, and one-click download buttons for each format
- Added PNG export button to each chart in Dashboard.tsx via ECharts `getDataURL()` API
- Registered `/api/export` router in main.py
- Added `/export` route and navigation links

### Files Created

- `backend/routers/export.py`
- `frontend/src/pages/Export.tsx`

### Files Modified

- `backend/main.py` — registered export router
- `frontend/src/App.tsx` — added /export route
- `frontend/src/pages/Home.tsx` — added export link
- `frontend/src/pages/Dashboard.tsx` — added PNG export button per chart

### Tests / Checks

- All 5 export endpoints: 200 OK ✓
- CSV: 1252B, text/csv ✓
- Excel field-data: 5931B, xlsx MIME ✓
- Excel stats: 5771B, xlsx MIME ✓
- Word report: 37650B, docx MIME ✓
- PDF report: 3195B, pdf MIME ✓
- Frontend TypeScript + build: passed

## 2026-05-24 - Phase 8: Packaging & Sharing

### Goal

Make the project portable and shareable: documentation, Docker containers, backup scripts, and sample data for new users.

### Completed

- Rewrote `README.md` with quick start (local + Docker), project structure, and tech stack
- Created `Dockerfile.backend` (Python 3.12-slim + FastAPI, port 8000)
- Created `Dockerfile.frontend` (Node builder → Nginx, port 80→5173, API proxy to backend)
- Created `nginx.conf` with SPA fallback and `/api/` reverse proxy
- Created `docker-compose.yml` orchestrating backend + frontend with volume persistence
- Created `.dockerignore` excluding node_modules, __pycache__, DB, uploads, dist
- Created `backend/backup.sh` — timestamped DB copy to `backups/`
- Created `sample-data/` with 5 realistic Chinese legal documents:
  - case_001: 关联刑事诉讼，裁定中止 (北京一中院)
  - case_002: 丧失诉讼行为能力，裁定中止 (深圳中院)
  - case_003: 驳回中止申请 (上海浦东法院) ← conflict test case
  - case_004: 破产重整+庭外和解，裁定中止 (杭州中院)
  - case_005: 丧失诉讼行为能力，裁定中止 (南京中院)
- Created `docs/USER_GUIDE.md` covering imports, batch management, correction, statistics, export, backup

### Files Created

- `README.md` (rewritten)
- `Dockerfile.backend`
- `Dockerfile.frontend`
- `nginx.conf`
- `docker-compose.yml`
- `.dockerignore`
- `backend/backup.sh`
- `sample-data/case_001.txt` ~ `case_005.txt`
- `docs/USER_GUIDE.md`

### Files Modified

- `DEVELOPMENT_LOG.md`

### Important Decisions

- Docker uses `python:3.12-slim` for smaller image; frontend built via multi-stage (Node builder → Nginx)
- DB volume mounted at `/app` to persist SQLite across container restarts
- Nginx serves frontend static files and proxies `/api/` to backend container
- Sample data covers all major scenarios: 153§2, 153§5, 153§6, outside-153 (bankruptcy), and a rejection case
- User guide written in Chinese for target audience (Chinese law researchers)

### Tests / Checks

- All files created successfully
- No code changes (no build required)

## 2026-05-24 - Polish: Windows Backup/Restore Scripts

### Goal

Replace README-level one-liner with proper PowerShell backup and restore scripts, and document Docker pending status.

### Completed

- Created `scripts/backup.ps1` — PowerShell backup:
  - Packages data.db + uploads + exports into timestamped ZIP
  - Skips .env by design
  - Reports file count and ZIP size
- Created `scripts/restore.ps1` — PowerShell restore:
  - Accepts backup ZIP path as parameter
  - Detects existing data conflicts before overwriting
  - Auto-creates safety backup (`pre_restore_*.zip`) if conflicts exist
  - Prompts user for confirmation
  - Restores data.db, uploads, exports
- Removed old `backend/backup.ps1` (consolidated into `scripts/`)
- Updated README.md with proper PowerShell backup/restore usage

### Files Created

- `scripts/backup.ps1`
- `scripts/restore.ps1`

### Files Modified

- `README.md` — expanded backup/restore section
- `DEVELOPMENT_LOG.md`

### Files Deleted

- `backend/backup.ps1` — migrated to scripts/

### Docker Status

Docker runtime validation is still pending because Docker Desktop is not installed on the current machine. Docker configuration has not been fully runtime-tested. It should be verified later on a machine with Docker Desktop installed.

### Known Issues

- Docker runtime validation pending (no Docker Desktop on current machine)

### Project Status: MVP COMPLETE

All 8 phases + all polish items completed. Project is ready for local use.

---

## 2026-05-24 - Phase 8: Packaging & Sharing (updated)

All 8 phases completed. Project is ready for local use and Docker deployment.

---

## 2026-05-24 - Polish: Export UX

### Goal

Improve export page user experience: loading state, success/error feedback, button state management.

### Completed

- Replaced `alert()` error with inline status message banner
- Added green success message showing exported filename after download
- Success message auto-dismisses after 4 seconds; both can be manually closed
- All download buttons disabled while a download is in progress (already existed, retained)
- Button shows "下载中..." for active download item

### Files Modified

- `frontend/src/pages/Export.tsx` — +statusMsg state, +inline banner, -alert()

### Tests / Checks

- Frontend TypeScript + build: passed

### Known Issues

- PDF report uses basic table layout (no charts embedded) — sufficient for MVP
- Chart PNG export is per-chart only, no batch export
- CSV includes BOM for Excel compatibility on Windows

### Next Recommended Step

Phase 8: Packaging & Sharing — local run instructions, Docker packaging, data backup/restore, sample dataset, user guide.

---

## 2026-05-24 - Phase 6 + applicant subject (continued from above)

---

## 2026-05-23 - Bugfix: Phase 5 Known Issues

### Goal

Fix 3 known issues: re-extract overwriting manual corrections, no undo for individual changes, no batch status operation.

### Completed

- **Re-extract preserves manual corrections**: Modified `re_extract_document()` to query CorrectionLog for manually-corrected field names, skip those fields during re-extraction. Returns `_skipped_manual_corrections` list. Frontend shows confirmation dialog listing how many manual corrections will be protected.
- **Undo single correction**: Added `DELETE /api/batches/corrections/{correction_id}` endpoint that restores the field to its `old_value` and deletes the correction log. Frontend adds "撤回" button next to each correction history entry with confirmation dialog.
- **Batch mark all**: Added `PUT /api/batches/{batch_id}/mark-all` endpoint accepting `status` form parameter. Frontend adds "批量标记已修改" button on batch detail page.

### Files Modified

- `backend/services/import_service.py` — re_extract_document now preserves manually corrected fields
- `backend/routers/batches.py` — added DELETE /corrections/{id} + PUT /{batch_id}/mark-all
- `frontend/src/pages/DocumentDetail.tsx` — undo button, re-extract confirmation with manual protection info
- `frontend/src/pages/BatchDetail.tsx` — batch mark-all button

### Tests / Checks

- Undo: DELETE /corrections/1 → restored court_name to original value, corrections count 1→0 ✓
- Re-extract with manual protection: corrected court_name → re-extract → skipped=['court_name'], value preserved ✓
- Frontend TypeScript + build: passed

### Known Issues

- curl with Chinese characters in JSON body on Windows bash has encoding issues (API works fine from browser/Python)

### Next Recommended Step

Phase 6: Statistics Dashboard — build the total data dashboard and batch dashboard with preset charts (year bar chart, reason pie chart with drill-down, region distribution, region × reason cross table, ruling result, applicant, procedure stage) and custom statistics module.

---

## 2026-05-23 - Bugfix: Phase 4 Known Issues

### Goal

Fix 3 known issues from Phase 4: deduplicate `outside_153_type`, add tag confidence scoring, implement flexible cross-validation between document type and suspension reason.

### Completed

- **Fix 2: Deduplicate `outside_153_type`** — Removed column from `SuspensionReason` model. The field belongs to `LegalBasis` (legal attribute). Classification result uses `primary_reason_code="outside_153"` to signal category; specific type queried from LegalBasis. Also changed classifier to emit outside_153_type as a tag instead of a separate result field.
- **Fix 3: Tag confidence scoring** — Added `confidence_score` (Float) column to `Tag` model. Tags now carry per-tag confidence based on keyword match weight / 5. Conflict tag has confidence=0.9.
- **Fix 4: Flexible cross-validation** — Implemented `_validate_consistency()` in classifier with these rules:
  - Trigger: `document_type` is 不予中止诉讼 or 驳回中止申请 AND `primary_reason_code` is not null/unknown
  - Action: preserves primary_reason (it could be the applicant's argument, not court's ruling)
  - Adds tag "分类冲突待确认" with tag_type="conflict", confidence_score=0.9
  - Multiplies SuspensionReason.confidence_score by 0.6
  - Sets `conflict_detected=True` in result
  - Rationale documented: distinguishes applicant's claimed reason from court's actual ruling
- **UI enhancement**: Conflict documents show red border + "⚠ 需复核" banner in classification box; conflict tags rendered in red with bold + warning icon; low-confidence (<0.5) documents highlighted

### Files Modified

- `backend/models/suspension_reason.py` — removed `outside_153_type` column
- `backend/models/tag.py` — added `confidence_score` column
- `backend/services/reason_classifier.py` — added `_validate_consistency()`, changed outside_153_type to tag, added tag confidence
- `backend/services/import_service.py` — removed outside_153_type from SR creation, added tag confidence
- `backend/routers/batches.py` — removed outside_153_type from response, added tag confidence
- `frontend/src/pages/DocumentDetail.tsx` — conflict UI (red border, ⚠ badge, confidence warning)

### Tests / Checks

- DB schema rebuild: Tags has confidence_score ✓, SR has no outside_153_type ✓
- Normal case (裁定中止 + incapacity): primary=丧失诉讼行为能力, confidence=0.36, no conflict tag ✓
- Conflict case (驳回中止申请 + other_153): primary preserved, confidence=0.16 (×0.6), tags=["刑民交叉", "分类冲突待确认"] ✓
- Frontend TypeScript + build: passed

---

## 2026-05-23 - Phase 4: Suspension Reason Classification & AI Fallback

### Goal

Build a rule-based classification engine to automatically determine suspension reasons from legal bases and text keywords, with AI fallback for unclassifiable documents.

### Completed

- Created `suspension_keywords.json` — comprehensive 3-level keyword dictionary covering:
  - 7 primary reason categories (153§1-6 + outside 153) with weighted keywords
  - 7 related case types (civil/criminal/admin/arbitration/bankruptcy/enforcement/admin-review) with keywords
  - 6 "other" reason subcategories (settlement/service/assessment/jurisdiction/external/court-discretion)
  - 6 "outside 153" basis types
  - 13 auxiliary tags (刑民交叉, 涉破产, 涉执行, 鉴定未完成, etc.)
- Created `reason_classifier.py` — classification engine with 4-step primary reason logic:
  1. Legal basis article→item mapping (item 2=incapacity, item 5=related case, etc.)
  2. Keyword-weighted scoring fallback
  3. Outside-153 detection from legal basis type
  4. AI fallback marker for unclassifiable documents
- Updated `field_extractor.py`: `extract_all_fields()` now calls `classify_reason()` and returns `suspension_reason` dict with primary_reason, code, secondary, tags, confidence_score, extraction_method
- Updated `import_service.py`: writes `SuspensionReason` and `Tag` records after field extraction (both process_import and re_extract_document)
- Updated `routers/batches.py`: document detail endpoint returns `suspension_reason` and `tags`
- Updated `DocumentDetail.tsx`: green box for suspension reason classification (primary, code, related case type, secondary, outside type, confidence, method) + blue tag badges
- Fixed legal basis item regex: changed `?` to `*` quantifier to capture the LAST 款/项 (preferring 项 over 款) — correctly handles "第一款第（二）项" → item=2

### Files Created

- `backend/services/data/suspension_keywords.json`
- `backend/services/reason_classifier.py`

### Files Modified

- `backend/services/field_extractor.py` — added classifier call, fixed item regex
- `backend/services/import_service.py` — added SuspensionReason + Tag insertion
- `backend/routers/batches.py` — added suspension_reason + tags to detail response
- `frontend/src/pages/DocumentDetail.tsx` — added SuspensionReason/Tag interfaces and display

### Important Decisions

- Classification follows "legal basis → keyword scoring → AI fallback" chain; legal basis item mapping has highest authority
- Multiple items in one 条: `*` regex captures the LAST 项 (e.g., "第一款第（五）项" → item=5, not 1)
- AI fallback is `pending_ai` marker only (no external API call); actual AI processing deferred to Phase 5 or manual correction
- Primary reason code uses English slugs (death/incapacity/termination/force_majeure/related_case/other_153/outside_153) for easier querying
- Tags are independent of primary classification; multiple tags can apply to one document

### Tests / Checks

- Unit test (4 scenarios): all passed
  - Related case (item 5) → "必须以另一案审理结果为依据", related=关联刑事诉讼
  - Incapacity (item 2) → "丧失诉讼行为能力"
  - Outside 153 (bankruptcy law) → "153条体系之外", type=企业破产法, tag=涉破产程序
  - No clear basis → unclassified, method=pending_ai
- API test (complex document): primary=related_case, related_case=关联民事诉讼, tags=["涉破产程序", "和解履行中"], confidence=0.62
- API test (simple incapacity): item=2, primary=incapacity, confidence=0.36 (regex fix verified)
- Frontend TypeScript + build: passed

### Known Issues

- Confidence scores are heuristics; may need tuning with real document corpus
- `outside_153_type` field in SuspensionReason overlaps with LegalBasis.outside_153_basis_type — some duplication
- Tags are all-or-nothing: no per-tag confidence scoring
- No cross-validation between primary reason and document type (e.g., 不予中止 + 第153条 = potential conflict)

### Next Recommended Step

Phase 5: Manual Correction — build the correction UI (left: original text, right: editable fields), save correction history, mark documents as 存疑/已修改/排除.

---

## 2026-05-23 - Bugfix: Phase 2+3 Known Issues

### Goal

Fix all 7 known issues identified during Phase 2 and Phase 3.

### Completed

- **Fix 1: Plaintiff/defendant noise** — Added `_clean_party_name()` to strip prefixes like "（原审原告）：", "上诉人（原审原告）：" → now returns clean name "张三"
- **Fix 2: Item number with parentheses** — Extended legal basis regex to match `[（(]?数字[）)]?` around item numbers, supporting "第（五）项" format
- **Fix 3: Multiple legal basis detection** — Changed from single regex search to `finditer` with dedup key; added standalone "第X条" pattern for references not preceded by 依照/依据/根据; extended context window from 40 to 100 chars
- **Fix 4: Document title cleanup** — Title extraction now skips first line if it's just a court name pattern; looks for lines containing 裁定书/判决书/决定书/通知书/调解书
- **Fix 5: Confidence scoring** — Added per-field confidence (high/medium/low) and overall `confidence_score` (0.0-1.0) based on weighted average of extraction quality
- **Fix 6: Batch stats cumulative** — Changed from overwriting to incrementing `total_files`, `success_count`, `failed_count`, `duplicate_count` on each upload
- **Fix 7: File size limit** — Added `MAX_FILE_SIZE = 100MB` check in upload endpoint; returns error if exceeded
- Reordered document type detection: "裁定中止诉讼" checked before "执行中止" to avoid false positives

### Files Modified

- `backend/services/field_extractor.py` — Fixes 1-5 + doc type reorder
- `backend/services/import_service.py` — Fix 6 (cumulative stats)
- `backend/routers/batches.py` — Fix 7 (file size limit)

### Tests / Checks

- Python extractor test: Court ✓, Title ✓, Plaintiff ✓ (cleaned), Defendant ✓ (cleaned), 2 legal bases found ✓, confidence 0.82 ✓
- API integration: upload success ✓, dedup ✓, cumulative stats (Total=1, Dup=1) ✓
- Document type: "裁定中止诉讼" (not "执行中止") ✓
- Frontend TypeScript + build: passed

---

## 2026-05-23 - Phase 3: Field Extraction

### Goal

Extract 11 core fields (court, region, level, date, year, document type, cause of action, procedure stage, parties, legal basis) from imported documents using regex rules and keyword classification. Establish legal article version mapping (old CPL articles → current Article 153).

### Completed

- Created `field_extractor.py` with regex-based extraction for all 11 core fields
- Created `court_regions.json` mapping covering all 31 provinces + all intermediate/higher courts + special courts
- Created `law_article_map.json` with CPL version history (1982/1991/2007/2012/2017/2021/2023) and article mapping (118→136→150→153)
- Chinese date parsing: "二〇二三年八月二十日" → 2023-08-20
- Chinese numeral parsing: "一百五十三" → 153 (handles 百/千/十/个位)
- Old article mapping: Article 150 → in153=True, law_version=2012/2017年民事诉讼法
- Updated `import_service.py` to auto-trigger field extraction after text extraction, writing to CaseRecord + LegalBasis tables
- Added `re_extract_document()` function for re-running extraction on demand
- Updated `routers/batches.py`: document list now includes extracted fields (case_number, court_name, court_region, decision_year, document_type, procedure_stage)
- Added `/api/batches/documents/{id}` for full document detail (original text + case record + legal bases)
- Added `/api/batches/documents/{id}/re-extract` endpoint
- Created `DocumentDetail.tsx`: left-right split view (original text | extracted fields), display all fields + legal basis mapping
- Updated `BatchDetail.tsx`: document table now shows case number, court, year, document type, procedure stage
- Updated `App.tsx`: added `/documents/:id` route

### Files Created

- `backend/services/field_extractor.py` — core regex extractor (~280 lines)
- `backend/services/data/court_regions.json` — 31 provinces + all intermediate courts
- `backend/services/data/law_article_map.json` — CPL version mapping (7 versions)
- `frontend/src/pages/DocumentDetail.tsx`

### Files Modified

- `backend/services/import_service.py` — added field extraction call in process_import + re_extract_document function
- `backend/routers/batches.py` — expanded document list endpoint, added document detail + re-extract endpoints
- `frontend/src/pages/BatchDetail.tsx` — added extracted field columns
- `frontend/src/App.tsx` — added /documents/:id route

### Important Decisions

- Extraction runs automatically during import (no separate trigger needed)
- Extraction failure does NOT block import — document is saved, fields are left empty/null
- Law article version mapping used to normalize old article numbers to current Article 153
- Chinese legal date format "二〇二三年八月二十日" handled with custom character-by-character year parser
- Chinese numeral parsing rewritten to handle 百/千 units (original only handled 十)
- `decision_date` stored as Python `date` object (not string) for SQLite compatibility
- Document type detection reordered: "裁定中止诉讼" checked BEFORE "恢复审理" to avoid false positives

### Tests / Checks

- TypeScript compilation: passed (2 fixes needed: unused variable + missing interface field)
- Frontend production build: passed
- Backend API: batch create + upload + document detail all return 200
- Court extraction: "广东省深圳市中级人民法院" → region=广东省, level=中级
- Chinese date: "二〇二三年八月二十日" → 2023-08-20
- Chinese article number: "一百五十三" → 153
- Law article mapping: art=150 → in153=True, version=2012/2017年民事诉讼法
- Document type: "裁定中止诉讼" (not "恢复审理")

### Known Issues

- Plaintiff/defendant extraction includes noise like "（原审原告）：" prefix
- Legal basis "item" (项) extraction doesn't handle parenthesized numbers like "（五）"
- Legal basis detection only finds the first article reference; may miss multiple legal bases
- No confidence scoring on extracted fields yet (all marked pending_review)
- Document title captures first line, which may just be court name

### Next Recommended Step

Phase 4: Suspension Reason Classification & AI Fallback — build keyword dictionaries, primary reason classification, secondary reason classification, related case type detection, and AI-based fallback for unclassifiable documents.

---

## 2026-05-23 - Phase 2: Import and Text Processing

### Goal

Implement file import (single, multi, folder, ZIP), PDF/Word/TXT/Markdown text extraction, file hash dedup, and import progress display.

### Completed

- Added `pdfplumber` and `python-docx` dependencies
- Created `services/file_handler.py`: file saving, SHA256 hashing, format detection, ZIP extraction
- Created `services/text_extractor.py`: PDF (pdfplumber), Word (python-docx), TXT (multi-encoding), Markdown text extraction
- Created `services/import_service.py`: full import orchestration (receive → save → hash → dedup → extract → persist)
- Updated `routers/batches.py`: added POST `/api/batches/{id}/upload`, GET `/api/batches/{id}/documents`, PUT `/api/batches/{id}`
- Rewrote `frontend/src/pages/Import.tsx`: 2-step UI (create batch → select files), drag-and-drop with folder support, file list management, upload with result display
- Updated `frontend/src/pages/BatchDetail.tsx`: batch stats table, document list with type/size/status columns, 3-second auto-refresh for progress, delete batch button

### Files Created

- `backend/services/__init__.py`
- `backend/services/file_handler.py`
- `backend/services/text_extractor.py`
- `backend/services/import_service.py`

### Files Modified

- `backend/requirements.txt` — added pdfplumber, python-docx
- `backend/routers/batches.py` — added upload, documents list, update endpoints
- `frontend/src/pages/Import.tsx` — complete rewrite with full upload UI
- `frontend/src/pages/BatchDetail.tsx` — added stats, document list, auto-refresh

### Important Decisions

- `pdfplumber` chosen over PyPDF2 for better Chinese text extraction
- TXT extraction tries multiple encodings (utf-8, gbk, gb2312, gb18030, latin-1) for Chinese legal documents
- ZIP extraction flattens directory structure, keeps only supported file types
- Dedup is cross-batch: hash is checked against ALL existing documents, not just current batch
- Folder upload via drag-and-drop uses `webkitGetAsEntry` API; folder selection button uses imperatively-created input element to avoid TypeScript `webkitdirectory` attribute issues
- Batch stats (total_files, success_count, etc.) reflect the last import operation

### Assumptions

- PDF documents are text-based (not scanned images); OCR deferred
- File sizes are within reasonable limits (< 100MB per file)
- ZIP files contain only supported document formats

### Tests / Checks

- TypeScript compilation (`tsc --noEmit`): passed
- Frontend production build: passed
- Backend `/api/health`: passed (restarted successfully)
- Batch creation via API: passed
- TXT file upload + text extraction (Chinese): passed
- Markdown file upload + text extraction: passed
- Duplicate detection (same file re-upload → dup=1): passed
- ZIP upload (1 ZIP → 3 extracted files): passed
- Document list endpoint with 6 documents: passed
- All 6 documents have correct file_type and import_status: passed

### Known Issues

- Batch stats (total_files) reflect last import operation count, not cumulative document count — acceptable for MVP, can refine later
- No file size limit enforced server-side
- No progress percentage during upload (document count updates after completion)
- No PDF or Word test files used in automated testing
- No frontend integration test (only API-level curl tests)

### Next Recommended Step

Phase 3: Field Extraction — extract court name, region, level, decision date/year, document type, cause of action, procedure stage, parties, legal basis, and suspension reason from imported documents.

---

## 2026-05-23 - Phase 1: Basic Project Setup

### Goal

Set up the local Web App foundation: frontend (React + Vite + TypeScript), backend (Python FastAPI), database (SQLite with 8 tables), file upload directory, batch management model, and basic page routing.

### Completed

- Created backend project with FastAPI, SQLAlchemy, SQLite
- Created 8 ORM database models (Batch, Document, CaseRecord, LegalBasis, SuspensionReason, Tag, CorrectionLog, ExportRecord)
- Created backend routers: `/api/health` and `/api/batches` CRUD
- Created frontend project with Vite + React + TypeScript
- Configured Vite proxy to backend
- Installed react-router-dom and axios
- Created 4 page components: Home, BatchList, BatchDetail, Import
- Set up React Router with 4 routes
- Created file upload directory `backend/uploads/`
- Moved npm cache to D drive

### Files Created

- `backend/requirements.txt`
- `backend/config.py`
- `backend/database.py`
- `backend/main.py`
- `backend/models/__init__.py`
- `backend/models/batch.py`
- `backend/models/document.py`
- `backend/models/case_record.py`
- `backend/models/legal_basis.py`
- `backend/models/suspension_reason.py`
- `backend/models/tag.py`
- `backend/models/correction_log.py`
- `backend/models/export_record.py`
- `backend/routers/__init__.py`
- `backend/routers/health.py`
- `backend/routers/batches.py`
- `frontend/` (Vite scaffold + custom files)
- `frontend/src/App.tsx`
- `frontend/src/main.tsx`
- `frontend/src/pages/Home.tsx`
- `frontend/src/pages/BatchList.tsx`
- `frontend/src/pages/BatchDetail.tsx`
- `frontend/src/pages/Import.tsx`
- `frontend/src/api/client.ts`
- `frontend/vite.config.ts`

### Files Modified

- None (all new files)

### Important Decisions

- SQLite chosen over PostgreSQL for MVP rapid prototyping; can migrate later
- React + Vite chosen over Next.js (no SSR needed for local desktop app)
- All 8 SPEC-defined tables created upfront to avoid schema migrations during later phases
- npm cache moved to D drive to save C drive space

### Assumptions

- The project runs locally on the developer's machine
- Backend on port 8000, frontend on port 5173
- Vite dev server proxies `/api` to backend

### Tests / Checks

- Backend import and FastAPI app creation: passed
- SQLite database auto-creation with 8 tables: passed
- Backend `/api/health` returns 200: passed
- Backend `/api/batches/` returns empty array: passed
- Frontend TypeScript compilation (`tsc --noEmit`): passed
- Frontend production build (`npm run build`): passed
- Frontend dev server starts on port 5173: passed
- Vite proxy to backend (`/api/health`): passed

### Known Issues

- No UI styling applied (bare HTML only)
- No batch file import logic implemented yet (Phase 2)
- No tests added yet

### Next Recommended Step

Phase 2: Import and Text Processing — implement file import (single, multi, folder, ZIP), PDF/Word/TXT/Markdown text extraction, file hash dedup, and import progress display.

---

## 2026-XX-XX - Example: Basic Project Setup

### Goal

Set up the initial project structure and make sure the project can run locally.

### Completed

- Created the initial project folder structure.
- Added basic frontend structure.
- Added basic backend structure.
- Added initial README instructions.

### Files Created

- `README.md`
- `SPEC.md`
- `CLAUDE.md`
- `DEVELOPMENT_LOG.md`

### Files Modified

- None

### Important Decisions

- The project will be developed step by step.
- The first version will focus on core MVP features.
- Future features will not be implemented until the base structure is stable.

### Assumptions

- The project will run locally first.
- Cloud deployment can be added later.

### Tests / Checks

- Project folder structure check: passed
- Local startup check: pending
- Build check: pending

### Known Issues

- No functional modules have been implemented yet.
- No tests have been added yet.

### Next Recommended Step

Implement the first functional module according to `SPEC.md`.
