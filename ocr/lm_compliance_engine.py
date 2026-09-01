"""
Legal Metrology (Packaged Commodities) Rules, 2011 — v2 Compliance Engine
No fine-tuning required. Consumes raw OCR text blocks (with bounding boxes)
and returns extracted fields + compliance flags with rule citations.

Pipeline this plugs into:
  image -> PDP region detection -> OCR (PaddleOCR recommended) -> THIS MODULE
                                                                  -> VLM call (generic name / manufacturer grouping)
                                                                  -> ColPali-RAG (rule citation lookup)

v2 changes:
  - Phone  : broader regex catches "+91 812 812 2734", "08128122734", groupings with spaces/dashes
  - Website: requires www. prefix so bare domains (gmail.com, awl.in) are never reported
  - Net qty: anchored to the "Net Quantity / Net Content / Net Wt" label; never picks nutritional numbers
  - Dates  : context window widened to 80 chars; added YYYY-MM, Mon YYYY, DD Mon YYYY formats
  - MRP    : tax-clause search window extended to 150 chars (handles split OCR lines)
  - Cross  : "DATE OF PACKAGING", "BATCH NO" keyword signal also considered
"""
import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# 1. Second Schedule — height-of-numerals table (from your screenshot)
#    Rule 7(3): min height by Principal Display Panel area (A, in cm^2)
# ---------------------------------------------------------------------------
HEIGHT_TABLE = [
    # (area_min, area_max, min_height_printed_mm, min_height_molded_mm)
    (0,    50,   1.0, 2.0),
    (50,   100,  1.5, 3.0),
    (100,  500,  2.5, 4.0),
    (500,  2500, 4.0, 6.0),
    (2500, float('inf'), 6.0, 6.0),
]

def required_min_height_mm(pdp_area_cm2: float, is_molded: bool = False) -> float:
    for lo, hi, printed, molded in HEIGHT_TABLE:
        if lo < pdp_area_cm2 <= hi or (lo == 0 and pdp_area_cm2 <= hi):
            return molded if is_molded else printed
    raise ValueError("PDP area out of expected range")

# ---------------------------------------------------------------------------
# 2. Standard Indian units — anything outside this set is a violation
# ---------------------------------------------------------------------------
VALID_UNITS = {"g", "kg", "mg", "mL", "ml", "L", "l", "tonne", "cm", "m", "piece", "pieces"}
BANNED_UNITS = {"oz", "lb", "lbs", "fl.oz", "fl oz", "gallon", "pint", "pound", "ounce"}
MISLEADING_QUANTIFIERS = {"min", "minimum", "avg", "average", "approx", "approximately", "max", "maximum", "about"}

INDIAN_STATES = {
    "andhra pradesh","arunachal pradesh","assam","bihar","chhattisgarh","goa","gujarat",
    "haryana","himachal pradesh","jharkhand","karnataka","kerala","madhya pradesh",
    "maharashtra","manipur","meghalaya","mizoram","nagaland","odisha","punjab",
    "rajasthan","sikkim","tamil nadu","telangana","tripura","uttar pradesh",
    "uttarakhand","uttaranchal","west bengal","delhi","jammu and kashmir","ladakh",
    "puducherry","chandigarh","andaman and nicobar",
}

# ---------------------------------------------------------------------------
# 3. Regex extractors
# ---------------------------------------------------------------------------

RE_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')

# Phone: optional +91/0 prefix, then 10 digits starting with 6-9.
# Allows spaces, dashes, dots between digit groups (OCR often inserts them).
RE_PHONE = re.compile(
    r'(?<!\d)'
    r'(?:\+\s*91|0091|91|0)?'
    r'[\s\-.]?'
    r'([6-9]\d{1,4}[\s\-.]?\d{2,5}[\s\-.]?\d{3,5})'
    r'(?!\d)',
    re.I
)

# Website: MUST start with www. — filters out bare domains like gmail.com, awl.in
RE_WEBSITE = re.compile(
    r'\bwww\.[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?'
    r'\.(?:com|in|co\.in|net|org|info)\b',
    re.I
)

RE_PINCODE = re.compile(r'\b\d{6}\b')
RE_MRP_LABEL = re.compile(r'\bMRP\b', re.I)

# MRP value: price right after MRP/Rs/rupee symbol
RE_MRP = re.compile(r'(?:MRP|₹|Rs\.?)\s*[:.]?\s*(\d[\d,]*\.?\d*)', re.I)

# Tax clause: 150-char window handles split OCR lines; includes common OCR misspellings
RE_INCL_TAX = re.compile(
    r'inclusive\s+of\s+all\s+taxes'
    r'|incl\.?\s*of\s+all\s+taxes'
    r'|\(incl\.?\s*of\s+taxes\)'
    r'|incl(?:usive)?\s*[.\-:]?\s*all\s+tax'
    r'|Inelusive\s+of\s+All\s+Taxes'
    r'|Inclusive\s+of\s+All\s+Taxes',
    re.I
)

# Net quantity label anchor
RE_NET_QTY_LABEL = re.compile(
    r'net\s*(?:quantity|content|wt\.?|weight)',
    re.I
)

# Quantity value+unit (used inside anchored window only)
RE_NET_QTY_VALUE = re.compile(
    r'(\d[\d.,]*)\s*(g|kg|mg|mL|ml|L|l|tonne|piece|pieces)\b',
    re.I
)

RE_TOLLFREE = re.compile(r'\b1[-\s]?800[-\s]?\d{3}[-\s]?\d{3,4}\b')

RE_MANUFACTURER = re.compile(
    r'\b(?:Manufactured|Marketed|Packed|Mfg|Mfd)(?:\s*(?:&|and)\s*(?:Manufactured|Marketed|Packed|Mfg|Mfd))?\s+(?:by|for)[:.\-\s]*'
    r'((?:[^\n]+\n?){1,4})', 
    re.I
)

RE_COMMODITY = re.compile(r'\b(?:Commodity|Product Name|Generic Name|Name of (?:the )?Commodity)\s*[:\-]\s*([^\n]+)', re.I)

RE_CROSS_PANEL_REF = re.compile(
    r'(?:'
    r'(?:see|refer\s+to|printed\s+on|near)\s+(?:the\s+)?(?:front|other|address)\s+panel'
    r'|see\s+printing\s+on\s+front\s+panel'
    r'|near\s+the\s+address\s+panel'
    r')',
    re.I
)

# Date formats
RE_DATE_NUM     = re.compile(r'\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b')
RE_DATE_MMYY    = re.compile(r'\b(\d{1,2})[/\-](20\d{2})\b')
RE_DATE_YYYYMM  = re.compile(r'\b(20\d{2})[/\-](0?[1-9]|1[0-2])\b')
RE_DATE_MONYR   = re.compile(
    r'\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})\b', re.I)
RE_DATE_DDMONYR = re.compile(
    r'\b(\d{1,2})\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{4})\b', re.I)

RE_DATE_ROLE = re.compile(
    r'(mfg|manufactur\w*|pkd|packed|best\s*before|use\s*by|exp\w*|expiry'
    r'|date\s+of\s+pack|date\s+of\s+mfg|manufactured\s+on)',
    re.I
)

# Standalone label keywords that imply values are on another panel (e.g. seal/lid)
# Used to detect cross-panel references even when the explicit "see front panel" text is absent
_CROSS_PANEL_KEYWORDS = re.compile(
    r'\b(?:date\s+of\s+pack(?:aging)?|use\s+by|best\s+before|batch\s+no\.?|mfg\.?\s*date|manufactured\s+on)\b',
    re.I
)

# Nutritional context keywords — used to reject false net-qty matches
_NUTRIENT_CONTEXT_WORDS = (
    'serving', 'per 100', 'nutriti', 'energy', 'fat', 'protein',
    'carb', 'sodium', 'sugar', 'vitamin', 'calcium', 'iron', 'saturated',
    'trans', 'omega', 'acid', 'kcal', 'kj',
)


def _normalise_phone(raw: str) -> str:
    """Strip spaces/dashes/dots/+, drop leading country code, return 10-digit string or ''."""
    digits = re.sub(r'[\s\-.()+]', '', raw)
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in '6789':
        return digits
    return ''


_NUTRIENT_LINE_RE = re.compile(
    r'^(?:'
    r'[\d.,\s]+(?:g|mg|kcal|kj|ml|%)[\s,.]*'   # lines that are purely numbers+units
    r'|\d+\.?\d*\s*'                              # or purely a number
    r')$',
    re.I
)
_NUTRIENT_WORD_RE = re.compile(
    r'\b(?:carbohydrate|carb|protein|fat|fiber|fibre|sugar|sodium|energy|'
    r'calcium|vitamin|cholesterol|trans|saturated|omega|kcal|rda)\b',
    re.I
)
# Catch lines with a nutritional quantity (e.g. '9.13 g', '125 mg') that are NOT addresses
_NUTRIENT_QTY_RE  = re.compile(r'\d+\.?\d*\s*(?:g|mg|kcal|kj)\b', re.I)
_ADDRESS_KW_RE    = re.compile(
    r'\b(?:plot|no\.|road|street|area|nagar|colony|village|phase|'
    r'sector|block|floor|flat|building|industrial|pvt|ltd|limited|foods|'
    r'house|corp|enterprises|works|mills|india|gujarat|maharashtra|delhi|'
    r'rajkot|pune|mumbai|bangalore|anand|ahmedabad|gandhinagar)\b',
    re.I
)


def _clean_mfg_snippet(snippet: str) -> str:
    """Remove nutritional-looking lines and OCR noise from the manufacturer address snippet.
    
    Multi-column OCR often interleaves nutrient table lines (from the left column)
    with the address lines (from the right column). This strips those contaminants.
    """
    cleaned = []
    for line in snippet.split('\n'):
        s = line.strip()
        if not s:
            continue
        # Pure numbers / punctuation / spaces (e.g. '0 359', '144.1', '100')
        if re.match(r'^[\d\s.,\-/#:;()]+$', s):
            continue
        # Very short noise or lines with < 3 letters (e.g. 'oA', 'ru', 'f@', 'N')
        if sum(c.isalpha() for c in s) < 3 and not _ADDRESS_KW_RE.search(s):
            continue
        # Nutritional words
        if _NUTRIENT_WORD_RE.search(s):
            continue
        # Nutritional quantity not part of an address
        if _NUTRIENT_QTY_RE.search(s) and not _ADDRESS_KW_RE.search(s):
            continue
        cleaned.append(s)
    return '\n'.join(cleaned)


def _collect_dates(full_text: str) -> list:
    """Find all date matches across multiple patterns; deduplicate by text."""
    results = []
    seen = set()
    for pattern in (RE_DATE_NUM, RE_DATE_MMYY, RE_DATE_YYYYMM, RE_DATE_MONYR, RE_DATE_DDMONYR):
        for m in pattern.finditer(full_text):
            txt = m.group(0)
            if txt in seen:
                continue
            seen.add(txt)
            # Widen role-context to 80 chars before match
            role_window = full_text[max(0, m.start() - 80): m.start()]
            role = RE_DATE_ROLE.search(role_window)
            results.append((txt, role.group(0) if role else None))
    return results


@dataclass
class ExtractionResult:
    manufacturer_name_address: Optional[str] = None
    commodity_name: Optional[str] = None
    manufacturer_email: list = field(default_factory=list)
    manufacturer_phone: list = field(default_factory=list)
    website: list = field(default_factory=list)
    pincode_candidates: list = field(default_factory=list)
    state_mentioned: Optional[str] = None
    mrp_value: Optional[float] = None
    mrp_has_tax_clause: bool = False
    net_qty_value: Optional[float] = None
    net_qty_unit: Optional[str] = None
    banned_unit_found: Optional[str] = None
    misleading_quantifier_found: Optional[str] = None
    dates_found: list = field(default_factory=list)  # [(text, nearby_role)]
    toll_free_numbers: list = field(default_factory=list)
    mrp_label_present_but_blank: bool = False
    net_qty_label_present_but_blank: bool = False
    references_other_panel: bool = False


def extract_fields(full_text: str) -> ExtractionResult:
    r = ExtractionResult()

    # --- Manufacturer / Marketer ---
    mfg_match = RE_MANUFACTURER.search(full_text)
    if mfg_match:
        snippet = mfg_match.group(1).strip()
        # Truncate at first stop word (phone, email, next section header, etc.)
        stop_match = re.search(r'\b(Ph(?:one)?|Tel|Email|Website|Customer|Toll|FSSAI|Lic|Batch|MRP|Net|Ingredients|Date)\b', snippet, re.I)
        if stop_match:
            snippet = snippet[:stop_match.start()].strip()
        # Remove nutritional-looking lines interleaved by multi-column OCR
        snippet = _clean_mfg_snippet(snippet)
        r.manufacturer_name_address = snippet if snippet else None

    # --- Commodity / Generic Name ---
    comm_match = RE_COMMODITY.search(full_text)
    if comm_match:
        r.commodity_name = comm_match.group(1).strip()

    # --- Email ---
    r.manufacturer_email = RE_EMAIL.findall(full_text)

    # --- Phone (deduplicated, normalised to 10-digit) ---
    seen_phones: set = set()
    for m in RE_PHONE.finditer(full_text):
        normalised = _normalise_phone(m.group(0))
        if normalised and normalised not in seen_phones:
            seen_phones.add(normalised)
            r.manufacturer_phone.append(normalised)

    # --- Toll-free ---
    r.toll_free_numbers = RE_TOLLFREE.findall(full_text)

    # --- Website (www. prefix required, deduplicated) ---
    r.website = list(dict.fromkeys(RE_WEBSITE.findall(full_text)))

    # --- Pincode ---
    r.pincode_candidates = RE_PINCODE.findall(full_text)

    # --- Cross-panel reference ---
    r.references_other_panel = bool(RE_CROSS_PANEL_REF.search(full_text))
    
    # If not found yet, check for standalone indicators (e.g. "DATE OF PACKAGING")
    if not r.references_other_panel:
        for kw_match in _CROSS_PANEL_KEYWORDS.finditer(full_text):
            # If there's no actual value (like a date or batch string) within 30 chars,
            # it implies the value is stamped elsewhere on the product (a cross-panel reference)
            window = full_text[kw_match.end(): kw_match.end() + 30]
            if not re.search(r'\d{2,}', window):
                r.references_other_panel = True
                break

    # --- State ---
    low = full_text.lower()
    for state in INDIAN_STATES:
        if state in low:
            r.state_mentioned = state
            break

    # --- MRP ---
    # Walk through all MRP matches and pick the first one with a sane value (>= 1.0).
    # Values < 1 are almost certainly false matches (e.g. a stray '0' after the MRP label).
    for mrp_match in RE_MRP.finditer(full_text):
        raw_val = float(mrp_match.group(1).replace(',', ''))
        if raw_val < 1.0:
            continue  # Reject: looks like OCR noise or a stray digit, not a real price
        # Also reject if the digit is preceded by '/' (batch-code fraction like '840/870')
        pre_char = full_text[mrp_match.start(1) - 1] if mrp_match.start(1) > 0 else ''
        if pre_char == '/':
            continue
        # Reject if followed immediately by a dash and digit (e.g. 2025-00647 batch code)
        post_context = full_text[mrp_match.end(1):mrp_match.end(1)+2]
        if re.match(r'-\d', post_context):
            continue

        r.mrp_value = raw_val
        window = full_text[max(0, mrp_match.start() - 10): mrp_match.end() + 150]
        r.mrp_has_tax_clause = bool(RE_INCL_TAX.search(window))
        break
    if r.mrp_value is None and RE_MRP_LABEL.search(full_text):
        r.mrp_label_present_but_blank = True

    # --- Net Quantity: anchored to label, 150-char window after it ---
    label_match = RE_NET_QTY_LABEL.search(full_text)
    if label_match:
        window = full_text[label_match.end(): label_match.end() + 150]
        r.net_qty_value = None  # reset before scanning window
        for qty_match in RE_NET_QTY_VALUE.finditer(window):
            val = float(qty_match.group(1).replace(',', '').replace(' ', ''))
            unit = qty_match.group(2)
            # Reject batch-code fractions like "840/870g" — preceded by '/'
            pre_char = window[qty_match.start(1) - 1] if qty_match.start(1) > 0 else ''
            if pre_char == '/':
                continue
            # Reject slash-separated ratio strings (e.g. "2500/750", "34125/102.38")
            # by checking if the matched text sits inside a word with no spaces
            surrounding = window[max(0, qty_match.start() - 10): qty_match.end() + 5]
            if re.search(r'\d+[/\\]\d', surrounding):
                continue
            # Reject nutritional-table context
            ctx = window[max(0, qty_match.start() - 80): qty_match.start()].lower()
            if any(kw in ctx for kw in _NUTRIENT_CONTEXT_WORDS):
                continue
            r.net_qty_value = val
            r.net_qty_unit = unit
            break
        if r.net_qty_value is None:
            r.net_qty_label_present_but_blank = True
    else:
        # Fallback: scan whole text but reject nutritional context, tiny values,
        # and batch-code fractions
        for qty_match in RE_NET_QTY_VALUE.finditer(full_text):
            val = float(qty_match.group(1).replace(',', '').replace(' ', ''))
            unit = qty_match.group(2)
            # Reject batch-code fractions
            pre_char = full_text[qty_match.start(1) - 1] if qty_match.start(1) > 0 else ''
            if pre_char == '/':
                continue
            surrounding = full_text[max(0, qty_match.start() - 10): qty_match.end() + 5]
            if re.search(r'\d+[/\\]\d', surrounding):
                continue
            ctx = full_text[max(0, qty_match.start() - 80): qty_match.start()].lower()
            if any(kw in ctx for kw in _NUTRIENT_CONTEXT_WORDS):
                continue
            if unit.lower() in ('g', 'mg') and val <= 30:
                continue  # almost certainly a nutrient table value
            r.net_qty_value = val
            r.net_qty_unit = unit
            break

    # --- Banned units ---
    for banned in BANNED_UNITS:
        if re.search(rf'\b{re.escape(banned)}\b', low):
            r.banned_unit_found = banned
            break

    # --- Misleading quantifiers ---
    for word in MISLEADING_QUANTIFIERS:
        if re.search(rf'\b{word}\b', low):
            r.misleading_quantifier_found = word
            break

    # --- Dates ---
    r.dates_found = _collect_dates(full_text)

    # --- Cross-panel Reference Fallback ---
    # If we found MRP or Net Qty labels but no actual values next to them,
    # the values are almost certainly stamped on another panel (e.g. the lid or seal).
    if r.mrp_label_present_but_blank or r.net_qty_label_present_but_blank:
        r.references_other_panel = True

    return r


# ---------------------------------------------------------------------------
# 4. Rule engine — turns extraction into pass/fail flags with a citation key
# ---------------------------------------------------------------------------
@dataclass
class ComplianceFlag:
    rule_citation: str
    severity: str  # "violation" | "warning" | "info"
    message: str


def run_compliance_checks(extraction: ExtractionResult, pdp_area_cm2: Optional[float] = None,
                           measured_font_height_mm: Optional[float] = None,
                           is_molded: bool = False) -> list[ComplianceFlag]:
    flags = []

    if extraction.mrp_value is not None and not extraction.mrp_has_tax_clause:
        flags.append(ComplianceFlag(
            "Rule 6(1)(e) / Rule 18", "violation",
            "MRP is declared but 'inclusive of all taxes' is missing or not adjacent to the price."))

    if extraction.mrp_label_present_but_blank and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(e)", "violation",
            "'MRP' label is printed but no price value follows it on this panel — mandatory declaration missing."))

    if extraction.net_qty_label_present_but_blank and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(b)", "violation",
            "Net quantity label is printed but no value/unit follows it — mandatory declaration missing."))

    if extraction.mrp_value is None and not extraction.mrp_label_present_but_blank \
            and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(e)", "info",
            "No MRP detected on this panel and no cross-reference to another panel found — "
            "confirm this is not the Principal Display Panel before treating as a violation."))

    if extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "N/A", "info",
            "Label references another panel for MRP/date/batch — capture all panels "
            "(front + back) before running a compliance verdict on this product."))

    if extraction.banned_unit_found:
        flags.append(ComplianceFlag(
            "Rule 6(1)(c), Standards of Weights and Measures", "violation",
            f"Non-standard unit '{extraction.banned_unit_found}' used — only metric/Indian standard units are permitted."))

    if extraction.misleading_quantifier_found:
        flags.append(ComplianceFlag(
            "Rule 8", "violation",
            f"Quantity qualified with '{extraction.misleading_quantifier_found}' — "
            "minimum/average/approx/maximum declarations are not permitted; an exact net quantity is required."))

    if not extraction.dates_found:
        flags.append(ComplianceFlag(
            "Rule 6(1)(d)/(f)", "warning",
            "No manufacture/packing or expiry date pattern detected — verify manually or re-scan."))

    if not extraction.manufacturer_email and not extraction.manufacturer_phone \
            and not extraction.toll_free_numbers:
        flags.append(ComplianceFlag(
            "Rule 6(1)(a)/consumer care", "warning",
            "No consumer-care phone, toll-free number, or email detected on this panel."))

    if extraction.manufacturer_name_address:
        snippet = extraction.manufacturer_name_address.replace('\n', ' ')
        flags.append(ComplianceFlag(
            "Rule 6(1)(a)", "info",
            f"Manufacturer/Marketer details detected: {snippet[:100]}..."))
    elif extraction.state_mentioned or extraction.pincode_candidates:
        flags.append(ComplianceFlag(
            "Rule 6(1)(a)", "info",
            "Partial address detected (state/pincode) but explicit 'Manufactured/Marketed By' label missing."))
    else:
        flags.append(ComplianceFlag(
            "Rule 6(1)(a)", "warning",
            "Name and address of manufacturer not explicitly detected."))

    if extraction.commodity_name:
        flags.append(ComplianceFlag(
            "Rule 6(1)(b)", "info",
            f"Commodity name explicitly labeled as: {extraction.commodity_name}"))
    else:
        flags.append(ComplianceFlag(
            "Rule 6(1)(b)", "warning",
            "Common/generic name of commodity not explicitly labeled (often requires manual verification or VLM)."))

    if pdp_area_cm2 is not None and measured_font_height_mm is not None:
        required = required_min_height_mm(pdp_area_cm2, is_molded)
        if measured_font_height_mm < required:
            flags.append(ComplianceFlag(
                "Rule 7(3), Second Schedule",
                "violation",
                f"Declaration height {measured_font_height_mm}mm is below the required "
                f"{required}mm for a {pdp_area_cm2}cm² panel."))

    return flags


if __name__ == "__main__":
    sample_ocr_text = """
    Manufactured by: ABC Foods Pvt Ltd, MIDC Industrial Area, Pune, Maharashtra 411018
    Consumer Care: care@abcfoods.co.in  +91 98123 45678  www.abcfoods.com
    Net Wt. 500 g
    MRP Rs. 120.00 (Inclusive of All Taxes)
    Mfg: 03/2026   Best Before 12 Months from Mfg
    """
    ext = extract_fields(sample_ocr_text)
    print(ext)
    print()
    for f in run_compliance_checks(ext, pdp_area_cm2=80, measured_font_height_mm=1.2):
        print(f"[{f.severity.upper()}] {f.rule_citation}: {f.message}")

