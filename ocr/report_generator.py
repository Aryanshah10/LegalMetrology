"""
PDF report generator for the Legal Metrology compliance engine.

Plugs in right after run_compliance_checks() — takes the ExtractionResult
and the list of ComplianceFlag objects and produces a single-product
compliance PDF report.
"""
import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
)

from lm_compliance_engine import ExtractionResult, ComplianceFlag

SEVERITY_COLORS = {
    "violation": colors.HexColor("#B00020"),
    "warning": colors.HexColor("#B26A00"),
    "info": colors.HexColor("#1A5FB4"),
}


def generate_pdf_report(
    extraction: ExtractionResult,
    flags: list,
    output_path: str,
    product_name: str = "N/A",
    check_id: str = "N/A",
    officer_name: str = "N/A",
    check_date: str = None,
    image_names: list = None,
    font_height_mm: float = None,
    pdp_area_cm2: float = None,
):
    """Writes a compliance report PDF to output_path. Returns output_path."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    check_date = check_date or datetime.now().strftime("%Y-%m-%d")
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleCustom", parent=styles["Title"], fontSize=16, spaceAfter=4, leading=20
    )
    section_style = ParagraphStyle(
        "SectionCustom", parent=styles["Heading2"], fontSize=11,
        spaceBefore=12, spaceAfter=6, textColor=colors.HexColor("#1A1A1A")
    )
    cell_style = ParagraphStyle(
        "CellCustom", parent=styles["Normal"], fontSize=8.5, leading=11
    )
    cell_bold_style = ParagraphStyle(
        "CellBoldCustom", parent=styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold"
    )
    header_cell_style = ParagraphStyle(
        "HeaderCellCustom", parent=styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold", textColor=colors.white
    )

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        topMargin=15 * mm, bottomMargin=15 * mm,
        leftMargin=15 * mm, rightMargin=15 * mm,
    )
    story = []

    # --- Header -------------------------------------------------------
    story.append(Paragraph("Legal Metrology Compliance Report", title_style))
    story.append(Paragraph(
        "Legal Metrology (Packaged Commodities) Rules, 2011 — Verification Record",
        styles["Normal"]
    ))
    story.append(Spacer(1, 8))

    violation_count = sum(1 for f in flags if f.severity == "violation")
    warning_count = sum(1 for f in flags if f.severity == "warning")
    overall_status = "NON-COMPLIANT" if violation_count > 0 else ("ACTION REQUIRED" if warning_count > 0 else "COMPLIANT")
    status_color = colors.HexColor("#B00020") if violation_count > 0 else (colors.HexColor("#B26A00") if warning_count > 0 else colors.HexColor("#1E7B34"))

    panels_str = ", ".join(image_names) if image_names else "1 panel"
    meta_table = Table([
        [Paragraph("<b>Check ID</b>", cell_style), Paragraph(check_id, cell_style),
         Paragraph("<b>Date</b>", cell_style), Paragraph(check_date, cell_style)],
        [Paragraph("<b>Product</b>", cell_style), Paragraph(product_name, cell_style),
         Paragraph("<b>Officer</b>", cell_style), Paragraph(officer_name, cell_style)],
        [Paragraph("<b>Panels Scanned</b>", cell_style), Paragraph(panels_str, cell_style),
         Paragraph("<b>Violations / Warnings</b>", cell_style), Paragraph(f"{violation_count} / {warning_count}", cell_style)],
        [Paragraph("<b>Overall Status</b>", cell_style), Paragraph(f"<b>{overall_status}</b>", ParagraphStyle("StatusStyle", parent=cell_style, textColor=status_color)),
         Paragraph("<b>Font Height / PDP</b>", cell_style),
         Paragraph(f"{font_height_mm:.2f} mm / {pdp_area_cm2:.1f} cm²" if font_height_mm and pdp_area_cm2 else "N/A", cell_style)],
    ], colWidths=[90, 165, 100, 155])
    meta_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F9F9F9")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(meta_table)

    # --- Extracted fields ----------------------------------------------
    story.append(Paragraph("Extracted Declarations", section_style))
    ext_rows = [
        [Paragraph("<b>Commodity Name</b>", cell_style), Paragraph(extraction.commodity_name or "Not explicitly labeled", cell_style)],
        [Paragraph("<b>Manufacturer / Marketer</b>", cell_style), Paragraph((extraction.manufacturer_name_address or "Not detected").replace("\n", "<br/>"), cell_style)],
        [Paragraph("<b>MRP</b>", cell_style), Paragraph(f"Rs. {extraction.mrp_value}" if extraction.mrp_value is not None else ("Printed on label (unpriced/other panel)" if extraction.mrp_label_present_but_blank else "Not detected"), cell_style)],
        [Paragraph("<b>MRP Tax Clause</b>", cell_style), Paragraph("Declared ('incl. of all taxes')" if extraction.mrp_has_tax_clause else "Missing / Not Adjacent", cell_style)],
        [Paragraph("<b>Net Quantity</b>", cell_style), Paragraph(f"{extraction.net_qty_value} {extraction.net_qty_unit}" if extraction.net_qty_value is not None else ("Printed on label (other panel)" if extraction.net_qty_label_present_but_blank else "Not detected"), cell_style)],
        [Paragraph("<b>State Mentioned</b>", cell_style), Paragraph(extraction.state_mentioned or "Not detected", cell_style)],
        [Paragraph("<b>Website</b>", cell_style), Paragraph(", ".join(extraction.website) or "Not detected", cell_style)],
        [Paragraph("<b>Consumer Care Email</b>", cell_style), Paragraph(", ".join(set(extraction.manufacturer_email)) or "Not detected", cell_style)],
        [Paragraph("<b>Consumer Care Phone</b>", cell_style), Paragraph(", ".join(set(extraction.manufacturer_phone)) or "Not detected", cell_style)],
        [Paragraph("<b>Date of Manufacture / Pkg (MFD)</b>", cell_style), Paragraph(extraction.mfg_date or "Not detected", cell_style)],
        [Paragraph("<b>Date of Expiry / Best Before (EXP)</b>", cell_style), Paragraph(extraction.exp_date or "Not detected (or declared as Best Before duration)", cell_style)],
        [Paragraph("<b>Batch / Lot Number</b>", cell_style), Paragraph(extraction.batch_number or "Not detected", cell_style)],
        [Paragraph("<b>Unit Sale Price (USP)</b>", cell_style), Paragraph(f"Rs. {extraction.usp_value}" if extraction.usp_value is not None else "Not detected", cell_style)],
        [Paragraph("<b>Cross-Panel Reference</b>", cell_style), Paragraph("Yes (References front/other panel)" if extraction.references_other_panel else "No", cell_style)],
    ]
    ext_table = Table([[Paragraph("<b>Mandatory Declaration Field</b>", header_cell_style), Paragraph("<b>Extracted Value / Status</b>", header_cell_style)]] + ext_rows, colWidths=[155, 355])
    ext_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F9F9F9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(ext_table)

    # --- Compliance flags ------------------------------------------------
    story.append(Paragraph("Compliance Findings", section_style))
    # Filter out info rows so only actionable findings (violations and warnings) are shown
    actionable_flags = [f for f in flags if f.severity != "info"]
    if not actionable_flags:
        story.append(Paragraph("All mandatory declarations verified. No compliance violations or warnings detected.", styles["Normal"]))
    else:
        flag_rows = [[Paragraph("<b>Severity</b>", header_cell_style), Paragraph("<b>Rule Citation</b>", header_cell_style), Paragraph("<b>Finding / Recommended Action</b>", header_cell_style)]]
        for f in actionable_flags:
            sev_color = SEVERITY_COLORS.get(f.severity, colors.black)
            flag_rows.append([
                Paragraph(f"<b>{f.severity.upper()}</b>", ParagraphStyle(f"SevStyle_{f.severity}", parent=cell_style, textColor=sev_color)),
                Paragraph(f.rule_citation, cell_style),
                Paragraph(f.message, cell_style)
            ])
        flag_table = Table(flag_rows, colWidths=[70, 120, 320])
        flag_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FDFDFD")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(flag_table)

    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "Generated by Legal Metrology AI Compliance Engine. "
        "Warnings indicate multi-panel references or low-confidence declarations requiring visual inspection.",
        ParagraphStyle("Footer", parent=styles["Normal"], fontSize=7.5, textColor=colors.grey)
    ))

    doc.build(story)
    return output_path


if __name__ == "__main__":
    from paddleocr_test import main as run_pipeline
    print("Running compliance pipeline on real product images...")
    run_pipeline()