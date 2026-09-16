import os
import shutil
import uuid
import cv2
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from typing import List
import base64

# Setup environment for PaddleOCR before importing
os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "False"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

from ocr.lm_compliance_engine import extract_fields, run_compliance_checks
from ocr.report_generator import generate_pdf_report

app = FastAPI(title="Legal Metrology Compliance API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Loaded on first /api/check so the website can start without OCR models.
ocr_instance = None
ocr_helpers = None


def get_ocr():
    global ocr_instance, ocr_helpers
    if ocr_instance is not None:
        return ocr_instance, ocr_helpers
    try:
        from paddleocr import PaddleOCR
        from ocr.paddleocr_test import (
            _estimate_dpi,
            _pdp_area_cm2,
            _min_declaration_font_mm,
            _normalise_text,
            ocr_image_all_rotations,
        )
    except ImportError as exc:
        raise RuntimeError(
            "PaddleOCR is not installed. Run: pip install paddlepaddle paddleocr"
        ) from exc
    ocr_instance = PaddleOCR(use_textline_orientation=True, lang="en")
    ocr_helpers = {
        "estimate_dpi": _estimate_dpi,
        "pdp_area_cm2": _pdp_area_cm2,
        "min_declaration_font_mm": _min_declaration_font_mm,
        "normalise_text": _normalise_text,
        "ocr_image_all_rotations": ocr_image_all_rotations,
    }
    return ocr_instance, ocr_helpers

import tempfile

# Define paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "Frontend")
# Store temp uploads and reports outside the workspace so file watchers (Live Server, Uvicorn) don't trigger page reloads
TEMP_IMAGE_DIR = os.path.join(tempfile.gettempdir(), "legal_metrology_temp_uploads")
REPORTS_DIR = os.path.join(tempfile.gettempdir(), "legal_metrology_reports")

os.makedirs(TEMP_IMAGE_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)


@app.post("/api/check")
async def check_compliance(
    images: List[UploadFile] = File(...),
    common_name: str = Form(""),
    brand_name: str = Form(""),
    officer_name: str = Form("")
):
    try:
        ocr, helpers = get_ocr()
    except RuntimeError as exc:
        return JSONResponse({"status": "error", "detail": str(exc)}, status_code=503)

    product_id = str(uuid.uuid4())[:8]
    product_name = f"{common_name} ({brand_name})" if brand_name and common_name else (common_name or brand_name or "Uploaded Product")
    active_officer = officer_name.strip() or "Compliance Verification Officer"
    
    # Save uploaded files temporarily
    saved_paths = []
    panel_names = []
    
    for img in images:
        file_ext = os.path.splitext(img.filename)[1]
        if not file_ext:
            file_ext = ".jpg"
        temp_filename = f"{uuid.uuid4()}{file_ext}"
        temp_path = os.path.join(TEMP_IMAGE_DIR, temp_filename)
        
        with open(temp_path, "wb") as f:
            shutil.copyfileobj(img.file, f)
            
        saved_paths.append(temp_path)
        panel_names.append(img.filename)

    product_lines = []
    product_heights_px = []
    product_pdp_areas = []
    avg_dpi = 96.0

    for img_path in saved_paths:
        dpi = helpers["estimate_dpi"](img_path)
        avg_dpi = dpi
        img_meta = cv2.imread(img_path)
        if img_meta is not None:
            h_px, w_px = img_meta.shape[:2]
            area = helpers["pdp_area_cm2"](w_px, h_px, dpi)
            product_pdp_areas.append(area)

        lines, heights = helpers["ocr_image_all_rotations"](ocr, img_path, dpi)
        for l in lines:
            norm_l = helpers["normalise_text"](l)
            if norm_l and norm_l not in [helpers["normalise_text"](x) for x in product_lines]:
                product_lines.append(l)
        product_heights_px.extend(heights)

    min_font_mm = helpers["min_declaration_font_mm"](product_heights_px, avg_dpi)
    est_pdp_area = max(product_pdp_areas) if product_pdp_areas else None

    full_text = "\n".join(product_lines)
    ext = extract_fields(full_text)
    
    flags = run_compliance_checks(
        ext,
        pdp_area_cm2=est_pdp_area,
        measured_font_height_mm=min_font_mm,
    )
    
    pdf_filename = f"{product_id}_compliance_report.pdf"
    pdf_path = os.path.join(REPORTS_DIR, pdf_filename)
    
    generate_pdf_report(
        extraction=ext,
        flags=flags,
        output_path=pdf_path,
        product_name=product_name,
        check_id=f"CHK-{product_id.upper()}",
        officer_name=active_officer,
        image_names=panel_names,
        font_height_mm=min_font_mm,
        pdp_area_cm2=est_pdp_area,
    )
    
    # Cleanup temp images
    for p in saved_paths:
        try:
            os.remove(p)
        except:
            pass

    # Read PDF bytes for frontend to upload to Supabase Storage
    try:
        with open(pdf_path, "rb") as f:
            pdf_base64 = base64.b64encode(f.read()).decode("utf-8")
    except Exception as e:
        pdf_base64 = ""
        print(f"Failed to read PDF for base64 encoding: {e}")

    # Build JSON response
    # We need to make sure fields are serializable
    def serialize_set(obj):
        if isinstance(obj, set):
            return list(obj)
        return obj

    # Convert dataclass/object to dict
    ext_dict = {
        "commodity_name": ext.commodity_name,
        "manufacturer_name_address": ext.manufacturer_name_address,
        "mrp_value": ext.mrp_value,
        "mrp_has_tax_clause": ext.mrp_has_tax_clause,
        "net_qty_value": ext.net_qty_value,
        "net_qty_unit": ext.net_qty_unit,
        "state_mentioned": ext.state_mentioned,
        "pincode_candidates": list(ext.pincode_candidates),
        "website": ext.website,
        "manufacturer_phone": list(ext.manufacturer_phone),
        "manufacturer_email": list(ext.manufacturer_email),
        "toll_free_numbers": list(ext.toll_free_numbers),
        "dates_found": ext.dates_found,
        "mfg_date": ext.mfg_date,
        "exp_date": ext.exp_date,
        "batch_number": ext.batch_number,
        "usp_value": ext.usp_value,
    }
    
    flags_list = []
    for f in flags:
        flags_list.append({
            "rule_citation": f.rule_citation,
            "message": f.message,
            "severity": f.severity
        })
        
    has_violations = any(f.severity == "violation" for f in flags)
    return JSONResponse({
        "status": "success",
        "common_name": common_name,
        "brand_name": brand_name,
        "officer_name": active_officer,
        "pdf_url": f"/api/reports/{pdf_filename}",
        "pdf_base64": pdf_base64,
        "pdf_filename": pdf_filename,
        "extraction": ext_dict,
        "flags": flags_list,
        "compliant": not has_violations
    })


@app.get("/api/reports/{filename}")
async def get_report(filename: str):
    file_path = os.path.join(REPORTS_DIR, filename)
    if os.path.exists(file_path):
        return FileResponse(file_path, media_type="application/pdf", filename=filename)
    return JSONResponse({"error": "Report not found"}, status_code=404)

INDEX_HTML = os.path.join(BASE_DIR, "index.html")


@app.get("/")
async def serve_index():
    return FileResponse(INDEX_HTML)


@app.get("/index.html")
async def serve_index_html():
    return FileResponse(INDEX_HTML)


# Mount last so API and index routes stay reachable
app.mount("/Frontend", StaticFiles(directory=FRONTEND_DIR), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
