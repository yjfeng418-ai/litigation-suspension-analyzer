import io
import csv
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database import get_db
from models.case_record import CaseRecord
from models.document import Document
from models.batch import Batch
from models.legal_basis import LegalBasis
from models.suspension_reason import SuspensionReason
from models.tag import Tag

router = APIRouter(prefix="/api/export", tags=["export"])

EXPORT_HEADERS = [
    "文件名", "数据来源", "导入批次", "案号",
    "法院名称", "法院地区", "法院层级", "裁定日期", "裁定年份",
    "文书类型", "案由", "程序阶段",
    "原告/申请人", "被告/被申请人", "申请主体", "裁定结果",
    "主中止原因", "二级分类", "关联案件类型", "辅助标签",
    "原文引用法条", "规范化法条", "校对状态",
]


def _query_export_data(db: Session, batch_ids: str = "", correction_status: str = "exclude_excluded"):
    docs = db.query(Document).join(CaseRecord, Document.document_id == CaseRecord.document_id)\
        .join(Batch, Document.batch_id == Batch.batch_id)

    if batch_ids:
        ids = [int(x) for x in batch_ids.split(",") if x.strip()]
        if ids:
            docs = docs.filter(Document.batch_id.in_(ids))

    if correction_status == "exclude_excluded":
        docs = docs.filter(CaseRecord.correction_status != "排除")
    elif correction_status:
        docs = docs.filter(CaseRecord.correction_status == correction_status)

    docs = docs.order_by(Document.created_at.desc()).all()

    rows = []
    for doc in docs:
        case = db.query(CaseRecord).filter(CaseRecord.document_id == doc.document_id).first()
        if not case:
            continue
        batch = db.query(Batch).filter(Batch.batch_id == doc.batch_id).first()

        sr = db.query(SuspensionReason).filter(SuspensionReason.case_id == case.case_id).first()
        tags = db.query(Tag.tag_name).filter(Tag.case_id == case.case_id).all()
        lbs = db.query(LegalBasis).filter(LegalBasis.case_id == case.case_id).all()

        orig_articles = ", ".join(f"第{lb.original_article_number}条" for lb in lbs if lb.original_article_number)
        norm_articles = ", ".join(
            f"{lb.normalized_law_category or ''}:第{lb.current_equivalent_article or '?'}条"
            for lb in lbs
        )

        date_val = case.decision_date.isoformat() if case.decision_date else ""

        rows.append([
            doc.file_name,
            doc.source_platform or batch.source_platform if batch else "",
            batch.batch_name if batch else "",
            case.case_number or "",
            case.court_name or "",
            case.court_region or "",
            case.court_level or "",
            date_val,
            str(case.decision_year) if case.decision_year else "",
            case.document_type or "",
            case.cause_of_action or "",
            case.procedure_stage or "",
            case.plaintiff_or_applicant or "",
            case.defendant_or_respondent or "",
            case.application_subject or "",
            case.decision_result or "",
            sr.primary_reason if sr else "",
            sr.secondary_reason if sr else "",
            sr.related_case_type if sr else "",
            ", ".join(t[0] for t in tags) if tags else "",
            orig_articles,
            norm_articles,
            case.correction_status or "",
        ])

    return rows


@router.get("/excel/field-data")
def export_excel_field_data(
    batch_ids: str = "",
    correction_status: str = "exclude_excluded",
    db: Session = Depends(get_db),
):
    from openpyxl import Workbook

    rows = _query_export_data(db, batch_ids, correction_status)
    wb = Workbook()
    ws = wb.active
    ws.title = "原始字段数据"
    ws.append(EXPORT_HEADERS)
    for row in rows:
        ws.append(row)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"field_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.get("/excel/stats")
def export_excel_stats(batch_ids: str = "", db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from routers.statistics import overview, legal_basis_stats as _lb_stats_fn

    stats = overview(batch_ids=batch_ids, db=db)

    # Fetch legal basis stats with same params
    lb_params = {"batch_ids": batch_ids, "sample_scope": "core_plus_extended"}
    lb_stats = _lb_stats_fn(
        batch_ids=batch_ids,
        sample_scope="core_plus_extended",
        db=db,
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "统计结果"

    def write_section(title, data):
        ws.append([title])
        ws.append(["类别", "数量", "占比"])
        total = sum(d["value"] for d in data) if data else 0
        for d in data:
            pct = f"{d['value']/total*100:.1f}%" if total > 0 else "0%"
            ws.append([d.get("name", d.get("code", "")), d["value"], pct])
        ws.append([])

    write_section("案件年份统计", stats["year_stats"])
    write_section("中止事由分类", stats["reason_stats"])
    write_section("关联案件类型", stats["related_case_stats"])
    write_section("其他中止情形", stats["other_reason_stats"])
    write_section("地区文书数量", stats["region_stats"])
    write_section("裁定结果", stats["document_type_stats"])
    write_section("程序阶段", stats["procedure_stage_stats"])
    write_section("申请主体", stats["applicant_stats"])
    write_section("辅助标签", stats["tag_stats"])

    # Legal basis stats
    by_law = lb_stats.get("by_law_name", [])
    if by_law:
        ws.append(["法律依据——按法律名称"])
        ws.append(["法律名称", "类型", "出现次数", "出现占比", "涉及文书", "文书占比"])
        for item in by_law:
            ws.append([
                item.get("name", ""),
                item.get("type", ""),
                item.get("occurrence_count", 0),
                f"{item.get('occurrence_ratio', 0) * 100:.1f}%",
                item.get("document_count", 0),
                f"{item.get('document_ratio', 0) * 100:.1f}%",
            ])
        ws.append([])

    by_cit = lb_stats.get("by_citation", [])
    if by_cit:
        ws.append(["法律依据——按条款引用（前50项）"])
        ws.append(["引用法条", "法律名称", "条款", "类型", "出现次数", "出现占比", "涉及文书", "文书占比"])
        for item in by_cit[:50]:
            ws.append([
                item.get("citation", ""),
                item.get("law_name", ""),
                item.get("article", ""),
                item.get("type", ""),
                item.get("occurrence_count", 0),
                f"{item.get('occurrence_ratio', 0) * 100:.1f}%",
                item.get("document_count", 0),
                f"{item.get('document_ratio', 0) * 100:.1f}%",
            ])
        ws.append([])

    ws.append(["待校对法律依据", lb_stats.get("pending_count", 0)])
    ws.append(["样本总量", stats["total"]])

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"stats_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.get("/csv")
def export_csv(batch_ids: str = "", correction_status: str = "exclude_excluded", db: Session = Depends(get_db)):
    rows = _query_export_data(db, batch_ids, correction_status)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(EXPORT_HEADERS)
    for row in rows:
        writer.writerow([str(c) for c in row])
    output.seek(0)
    filename = f"field_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.get("/word-report")
def export_word_report(batch_ids: str = "", db: Session = Depends(get_db)):
    from docx import Document as DocxDocument
    from routers.statistics import overview

    stats = overview(batch_ids=batch_ids, db=db)
    ids = [int(x) for x in batch_ids.split(",") if x.strip()] if batch_ids else []
    batches = db.query(Batch).filter(Batch.batch_id.in_(ids)).all() if ids else db.query(Batch).all()
    batch_names = [b.batch_name for b in batches] or ["全部批次"]

    doc = DocxDocument()
    doc.add_heading("诉讼中止裁定书分析报告", level=0)
    doc.add_heading("一、数据范围说明", level=1)
    doc.add_paragraph(f"导入批次: {', '.join(batch_names)}")
    doc.add_paragraph(f"样本总量: {stats.get('total', 0)} 份")
    doc.add_paragraph(f"生成时间: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}")

    sections = [
        ("二、文书类型分布", stats.get("document_type_stats", [])),
        ("三、年份分布", stats.get("year_stats", [])),
        ("四、地区分布", stats.get("region_stats", [])),
        ("五、中止原因分布", stats.get("reason_stats", [])),
        ("六、关联案件类型分布", stats.get("related_case_stats", [])),
        ("七、程序阶段分布", stats.get("procedure_stage_stats", [])),
        ("八、申请主体分布", stats.get("applicant_stats", [])),
    ]

    for title, data in sections:
        doc.add_heading(title, level=2)
        total = sum(d["value"] for d in data) if data else 0
        table = doc.add_table(rows=1, cols=3)
        hdr = table.rows[0].cells
        hdr[0].text = "类别"; hdr[1].text = "数量"; hdr[2].text = "占比"
        for d in data:
            row = table.add_row().cells
            row[0].text = str(d.get("name", ""))
            row[1].text = str(d["value"])
            row[2].text = f"{d['value']/total*100:.1f}%" if total > 0 else "0%"

    # Legal basis section
    from routers.statistics import legal_basis_stats as _lb_stats_fn
    lb_stats = _lb_stats_fn(
        batch_ids=batch_ids,
        sample_scope="core_plus_extended",
        db=db,
    )
    doc.add_heading("九、法律依据统计", level=2)
    lb_total = sum(item.get("occurrence_count", 0) for item in lb_stats.get("by_citation", []))
    doc.add_paragraph(f"已确认法律依据引用次数: {lb_total}")
    doc.add_paragraph(f"待校对法律依据: {lb_stats.get('pending_count', 0)} 条")

    by_law = lb_stats.get("by_law_name", [])
    if by_law:
        doc.add_heading("按法律名称", level=3)
        lb_table = doc.add_table(rows=1, cols=5)
        lb_hdr = lb_table.rows[0].cells
        lb_hdr[0].text = "法律名称"; lb_hdr[1].text = "类型"; lb_hdr[2].text = "出现次数"; lb_hdr[3].text = "涉及文书"; lb_hdr[4].text = "文书占比"
        for item in by_law:
            row = lb_table.add_row().cells
            row[0].text = str(item.get("name", ""))
            row[1].text = str(item.get("type", ""))
            row[2].text = str(item.get("occurrence_count", 0))
            row[3].text = str(item.get("document_count", 0))
            row[4].text = f"{item.get('document_ratio', 0) * 100:.1f}%"

    by_cit = lb_stats.get("by_citation", [])
    if by_cit:
        doc.add_heading("按条款引用（前30项）", level=3)
        cit_table = doc.add_table(rows=1, cols=5)
        cit_hdr = cit_table.rows[0].cells
        cit_hdr[0].text = "引用法条"; cit_hdr[1].text = "出现次数"; cit_hdr[2].text = "涉及文书"; cit_hdr[3].text = "文书占比"; cit_hdr[4].text = "来源"
        for item in by_cit[:30]:
            row = cit_table.add_row().cells
            row[0].text = str(item.get("citation", ""))
            row[1].text = str(item.get("occurrence_count", 0))
            row[2].text = str(item.get("document_count", 0))
            row[3].text = f"{item.get('document_ratio', 0) * 100:.1f}%"
            row[4].text = str(item.get("type", ""))

    doc.add_heading("十、附录：字段说明", level=1)
    for label in EXPORT_HEADERS:
        doc.add_paragraph(label, style="List Bullet")

    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    filename = f"analysis_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
    return StreamingResponse(output,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.get("/pdf-report")
def export_pdf_report(batch_ids: str = "", db: Session = Depends(get_db)):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors
    from routers.statistics import overview

    stats = overview(batch_ids=batch_ids, db=db)
    ids = [int(x) for x in batch_ids.split(",") if x.strip()] if batch_ids else []
    batches = db.query(Batch).filter(Batch.batch_id.in_(ids)).all() if ids else db.query(Batch).all()
    batch_names = [b.batch_name for b in batches] or ["全部批次"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=20*mm, bottomMargin=20*mm)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("诉讼中止裁定书分析报告",
        ParagraphStyle('Title', parent=styles['Heading1'], fontSize=18, spaceAfter=12)))
    elements.append(Spacer(1, 6*mm))
    elements.append(Paragraph(f"导入批次: {', '.join(batch_names)}", styles['Normal']))
    elements.append(Paragraph(f"样本总量: {stats.get('total', 0)} 份", styles['Normal']))
    elements.append(Paragraph(f"生成时间: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}", styles['Normal']))
    elements.append(Spacer(1, 6*mm))

    sections = [
        ("文书类型分布", stats.get("document_type_stats", [])),
        ("年份分布", stats.get("year_stats", [])),
        ("地区分布", stats.get("region_stats", [])),
        ("中止原因分布", stats.get("reason_stats", [])),
        ("关联案件类型分布", stats.get("related_case_stats", [])),
        ("程序阶段分布", stats.get("procedure_stage_stats", [])),
        ("申请主体分布", stats.get("applicant_stats", [])),
    ]

    # Fetch legal basis stats for PDF
    from routers.statistics import legal_basis_stats as _lb_stats_fn
    lb_stats = _lb_stats_fn(
        batch_ids=batch_ids,
        sample_scope="core_plus_extended",
        db=db,
    )

    for title, data in sections:
        elements.append(Paragraph(title, styles['Heading2']))
        total = sum(d["value"] for d in data) if data else 0
        table_data = [["类别", "数量", "占比"]]
        for d in data:
            pct = f"{d['value']/total*100:.1f}%" if total > 0 else "0%"
            table_data.append([str(d.get("name", "")), str(d["value"]), pct])
        t = Table(table_data, colWidths=[220, 80, 80])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4472C4')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 4*mm))

    # Legal basis section for PDF
    elements.append(Paragraph("法律依据统计", styles['Heading2']))
    lb_total = sum(item.get("occurrence_count", 0) for item in lb_stats.get("by_citation", []))
    elements.append(Paragraph(f"已确认法律依据引用次数: {lb_total}", styles['Normal']))
    elements.append(Paragraph(f"待校对法律依据: {lb_stats.get('pending_count', 0)} 条", styles['Normal']))
    elements.append(Spacer(1, 2*mm))

    by_law = lb_stats.get("by_law_name", [])
    if by_law:
        elements.append(Paragraph("按法律名称", styles['Heading3']))
        lb_table_data = [["法律名称", "类型", "出现", "文书", "占比"]]
        for item in by_law[:20]:
            lb_table_data.append([
                str(item.get("name", ""))[:40],
                str(item.get("type", ""))[:20],
                str(item.get("occurrence_count", 0)),
                str(item.get("document_count", 0)),
                f"{item.get('document_ratio', 0) * 100:.1f}%",
            ])
        t2 = Table(lb_table_data, colWidths=[200, 70, 50, 50, 50])
        t2.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4472C4')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
        ]))
        elements.append(t2)
        elements.append(Spacer(1, 4*mm))

    doc.build(elements)
    buf.seek(0)
    filename = f"analysis_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    return StreamingResponse(buf, media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"})
