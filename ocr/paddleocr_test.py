"""
Local PaddleOCR test harness & multi-panel compliance validator.

SETUP (run once):
    pip install paddlepaddle paddleocr opencv-python pillow reportlab

USAGE:
    1. Place label photos in ./label_photos/
       - Either as standalone images: ./label_photos/amul_gold_milk.jpeg, etc.
       - Or in product subfolders (up to 6 panel images per product):
           ./label_photos/amul_milk/front.jpeg
           ./label_photos/amul_milk/back.jpeg
           ./label_photos/amul_milk/seal.jpeg
    2. python paddleocr_test.py (or python report_generator.py)

WHAT THIS DOES:
    - Automatically discovers products and up to 6 panel images per product
    - Runs PaddleOCR at 4 rotations (0°, 90°, 180°, 270°) on each panel image
    - Measures declaration font sizes using PaddleOCR bounding boxes (dt_polys)
    - Merges multi-panel OCR text into a unified product-level compliance assessment
    - Generates a PDF compliance report for each product in ./reports/
"""
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import math
import os
import re

os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "False"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

import cv2
from paddleocr import PaddleOCR
from ocr.lm_compliance_engine import extract_fields, run_compliance_checks
from ocr.report_generator import generate_pdf_report

IMAGE_DIR       = "./label_photos"
REPORTS_DIR     = "./reports"
MAX_PANELS_PER_PRODUCT = 6
CONF_THRESHOLD  = 0.60
ROTATIONS = [
    (0,   None),
    (90,  cv2.ROTATE_90_CLOCKWISE),
    (180, cv2.ROTATE_180),
    (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
]


# ------------------------------------------------------------------
# Product discovery (up to 6 images per product)
# ------------------------------------------------------------------

def discover_products(base_dir: str, max_images: int = MAX_PANELS_PER_PRODUCT) -> list[dict]:
    """
    Discovers products to analyze:
      1. If subdirectories exist inside base_dir, each subdirectory is a product
         containing up to max_images panel images.
      2. If direct image files exist in base_dir, each image is treated as a product.
    Returns list of dicts:
      [{"name": "Amul Gold Milk", "id": "PROD_AMUL", "images": [path1, path2, ...]}]
    """
    valid_exts = ('.jpg', '.jpeg', '.png', '.webp', '.bmp')
    if not os.path.exists(base_dir):
        return []

    products = []
    subdirs = sorted([d for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))])

    if subdirs:
        for s in subdirs:
            s_path = os.path.join(base_dir, s)
            imgs = sorted([
                os.path.join(s_path, f) for f in os.listdir(s_path)
                if f.lower().endswith(valid_exts)
            ])[:max_images]
            if imgs:
                clean_name = s.replace('_', ' ').replace('-', ' ').title()
                products.append({
                    "name": clean_name,
                    "id": s,
                    "images": imgs,
                })

    # Also check for standalone images in base_dir
    top_images = sorted([
        os.path.join(base_dir, f) for f in os.listdir(base_dir)
        if f.lower().endswith(valid_exts) and os.path.isfile(os.path.join(base_dir, f))
    ])

    for img_path in top_images:
        fname = os.path.basename(img_path)
        stem = os.path.splitext(fname)[0]
        clean_name = stem.replace('_', ' ').replace('-', ' ').title()
        products.append({
            "name": clean_name,
            "id": stem,
            "images": [img_path],
        })

    return products


# ------------------------------------------------------------------
# Font-height helpers
# ------------------------------------------------------------------

def _box_height_px(poly) -> float:
    """Height in pixels of a text bounding quadrilateral."""
    left  = math.dist(poly[0], poly[3])
    right = math.dist(poly[1], poly[2])
    return (left + right) / 2.0


def _estimate_dpi(image_path: str) -> float:
    """Read DPI from EXIF metadata or default to 96."""
    try:
        from PIL import Image
        with Image.open(image_path) as img:
            dpi_meta = img.info.get("dpi", None)
            if dpi_meta and dpi_meta[0] > 10:
                return float(dpi_meta[0])
    except Exception:
        pass
    return 96.0


def _pdp_area_cm2(w_px: int, h_px: int, dpi: float) -> float:
    """Estimate PDP area in cm2 (50% of frame area)."""
    w_cm = w_px / dpi * 2.54
    h_cm = h_px / dpi * 2.54
    return w_cm * h_cm * 0.50


def _min_declaration_font_mm(heights_px: list, dpi: float):
    """Derive 10th-percentile font height (mm) of declaration text."""
    if not heights_px:
        return None
    max_px = 60.0 * (dpi / 96.0)
    filtered = [h for h in heights_px if 4.0 < h < max_px]
    if not filtered:
        return None
    p10_px = sorted(filtered)[max(0, int(len(filtered) * 0.10) - 1)]
    return p10_px / dpi * 25.4


# ------------------------------------------------------------------
# Core OCR loop
# ------------------------------------------------------------------

def _normalise_text(t: str) -> str:
    return " ".join(t.split()).strip()


def ocr_image_all_rotations(ocr, image_path: str, dpi: float):
    """Run OCR at 0, 90, 180, 270 degrees on a single panel image."""
    img_bgr = cv2.imread(image_path)
    if img_bgr is None:
        print(f"    [ERROR] cv2 could not read: {image_path}", flush=True)
        return [], []

    seen_normalised = set()
    all_lines       = []
    heights_px      = []

    for angle, rot_flag in ROTATIONS:
        rotated = img_bgr if rot_flag is None else cv2.rotate(img_bgr, rot_flag)
        result  = ocr.predict(rotated)

        rot_new = 0
        for page in result:
            if page is None:
                continue
            rec_texts  = page.get("rec_texts",  [])
            rec_scores = page.get("rec_scores", [])
            dt_polys   = page.get("dt_polys",   [])

            for i, (text, conf) in enumerate(zip(rec_texts, rec_scores)):
                flag = "OK " if conf >= CONF_THRESHOLD else "LOW"
                print(f"    [ROT{angle:3d}° {flag} {conf:.2f}] {text}", flush=True)

                if angle == 0 and conf >= CONF_THRESHOLD and i < len(dt_polys):
                    try:
                        heights_px.append(_box_height_px(dt_polys[i]))
                    except Exception:
                        pass

                if conf >= CONF_THRESHOLD:
                    norm = _normalise_text(text)
                    if norm and norm not in seen_normalised:
                        seen_normalised.add(norm)
                        all_lines.append(text)
                        rot_new += 1

        print(f"    -- rotation {angle}°: {rot_new} new high-confidence lines added --",
              flush=True)

    return all_lines, heights_px


# ------------------------------------------------------------------
# Main pipeline execution
# ------------------------------------------------------------------

def main():
    os.makedirs(REPORTS_DIR, exist_ok=True)
    ocr = PaddleOCR(use_textline_orientation=True, lang='en')

    products = discover_products(IMAGE_DIR, max_images=MAX_PANELS_PER_PRODUCT)

    if not products:
        print(f"No products or images found in {IMAGE_DIR} -- please add photos.", flush=True)
        return

    print(f"\n{'='*30} Legal Metrology AI Compliance Engine {'='*30}", flush=True)
    print(f"Discovered {len(products)} product(s) in {IMAGE_DIR} (max {MAX_PANELS_PER_PRODUCT} panels/product).\n", flush=True)

    for p_idx, prod in enumerate(products, 1):
        p_name = prod["name"]
        p_id   = prod["id"]
        p_imgs = prod["images"]

        print(f"\n{'='*25} [{p_idx}/{len(products)}] PRODUCT: {p_name} ({len(p_imgs)} panel(s)) {'='*25}", flush=True)

        product_lines: list[str] = []
        product_heights_px: list[float] = []
        product_pdp_areas: list[float] = []
        panel_names: list[str] = []
        avg_dpi = 96.0

        for img_idx, img_path in enumerate(p_imgs, 1):
            fname = os.path.basename(img_path)
            panel_names.append(fname)
            print(f"\n  -- Panel [{img_idx}/{len(p_imgs)}]: {fname} --", flush=True)

            dpi = _estimate_dpi(img_path)
            avg_dpi = dpi
            img_meta = cv2.imread(img_path)
            if img_meta is not None:
                h_px, w_px = img_meta.shape[:2]
                area = _pdp_area_cm2(w_px, h_px, dpi)
                product_pdp_areas.append(area)
                print(f"    [FONT] Dimensions: {w_px}x{h_px} px | DPI: {dpi:.0f} | Est. Area: {area:.1f} cm²", flush=True)

            lines, heights = ocr_image_all_rotations(ocr, img_path, dpi)
            for l in lines:
                norm_l = _normalise_text(l)
                if norm_l and norm_l not in [ _normalise_text(x) for x in product_lines ]:
                    product_lines.append(l)
            product_heights_px.extend(heights)

        # Unified font-height measurement across all panels
        min_font_mm = _min_declaration_font_mm(product_heights_px, avg_dpi)
        est_pdp_area = max(product_pdp_areas) if product_pdp_areas else None

        if min_font_mm is not None:
            print(f"\n  [FONT SUMMARY] Min declaration font height: {min_font_mm:.2f} mm ({len(product_heights_px)} boxes measured)", flush=True)
        else:
            print("\n  [FONT SUMMARY] Could not estimate font height (no usable boxes).", flush=True)

        # Unified extraction across all panel text
        full_text = "\n".join(product_lines)
        print(f"  -- {len(product_lines)} unique high-confidence lines merged across all {len(p_imgs)} panel(s) --\n", flush=True)

        ext = extract_fields(full_text)
        print("  Extracted Declarations:")
        print(f"    Commodity Name       : {ext.commodity_name}")
        print(f"    Manufacturer Details : {repr(ext.manufacturer_name_address)}")
        print(f"    MRP                  : Rs. {ext.mrp_value} (Tax clause: {ext.mrp_has_tax_clause})")
        print(f"    Net Quantity         : {ext.net_qty_value} {ext.net_qty_unit}")
        print(f"    State Mentioned      : {ext.state_mentioned}")
        print(f"    Pincode              : {set(ext.pincode_candidates)}")
        print(f"    Website              : {ext.website}")
        print(f"    Consumer Phone       : {set(ext.manufacturer_phone)}")
        print(f"    Consumer Email       : {set(ext.manufacturer_email)}")
        print(f"    Toll-Free            : {set(ext.toll_free_numbers)}")
        print(f"    Dates Found          : {ext.dates_found}")
        print(f"    Cross-Panel Ref      : {ext.references_other_panel}\n", flush=True)

        flags = run_compliance_checks(
            ext,
            pdp_area_cm2=est_pdp_area,
            measured_font_height_mm=min_font_mm,
        )

        print("  Compliance Findings:")
        if flags:
            for f in flags:
                print(f"    [{f.severity.upper()}] {f.rule_citation}: {f.message}", flush=True)
        else:
            print("    [COMPLIANT] All mandatory declarations present and verified.", flush=True)

        # Generate single-product compliance PDF report
        pdf_filename = f"{p_id}_compliance_report.pdf"
        pdf_path = os.path.join(REPORTS_DIR, pdf_filename)
        generate_pdf_report(
            extraction=ext,
            flags=flags,
            output_path=pdf_path,
            product_name=p_name,
            check_id=f"CHK-{p_id.upper()[:12]}",
            officer_name="Compliance Verification Officer",
            image_names=panel_names,
            font_height_mm=min_font_mm,
            pdp_area_cm2=est_pdp_area,
        )
        print(f"\n  📄 PDF Report Generated: {os.path.abspath(pdf_path)}", flush=True)

    print(f"\n{'='*25} All {len(products)} product(s) processed. PDF reports saved in {REPORTS_DIR}/ {'='*25}\n", flush=True)


if __name__ == "__main__":
    main()


