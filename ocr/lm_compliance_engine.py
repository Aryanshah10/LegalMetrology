"""
Legal Metrology (Packaged Commodities) Rules, 2011 — v2 Compliance Engine
No fine-tuning required. Consumes raw OCR text blocks (with bounding boxes)
and returns extracted fields + compliance flags with rule citations.

Pipeline this plugs into:
  image -> PDP region detection -> OCR (PaddleOCR recommended) -> THIS MODULE
                                                                  -> VLM call (generic name / manufacturer grouping)
                                                                  -> ColPali-RAG (rule citation lookup)
"""
import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# 1. Second Schedule — height-of-numerals table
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

# Phone: optional +91/0 prefix, then 10 digits starting with 6-9
RE_PHONE = re.compile(
    r'(?<!\d)'
    r'(?:\+\s*91|0091|91|0)?'
    r'[\s\-.]?'
    r'([6-9]\d{1,4}[\s\-.]?\d{2,5}[\s\-.]?\d{3,5})'
    r'(?!\d)',
    re.I
)

# Website: MUST start with www.
RE_WEBSITE = re.compile(
    r'\bwww\.[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?'
    r'\.(?:com|in|co\.in|net|org|info)\b',
    re.I
)

RE_PINCODE = re.compile(r'\b\d{6}\b')
RE_MRP_LABEL = re.compile(r'\b(?:MRP|Maximum\s+Retail\s+Price)\b', re.I)

# MRP value
RE_MRP = re.compile(r'(?:MRP|₹|Rs\.?)\s*[:.]?\s*(\d[\d,]*\.?\d*)', re.I)

# Tax clause
RE_INCL_TAX = re.compile(
    r'(?:'
    r'\(?\s*(?:incl(?:usive)?|inelusive|lnclusive|inc)\.?\s*(?:of)?\s*(?:all)?\s*tax(?:es)?(?:\s*(?:&|and)\s*duties)?\s*\)?'
    r'|\(?\s*(?:all)?\s*tax(?:es)?\s*(?:included|incl(?:usive)?)\.?\s*\)?'
    r'|inclusive\s+of\s+all\s+taxes'
    r'|incl\.?\s*of\s+all\s+taxes'
    r'|incl\s+of\s+all\s+taxes'
    r'|incl\.?\s+all\s+taxes'
    r'|\(?\s*incl\.?\s*of\s+taxes\s*\)?'
    r'|\(?\s*incl\s+of\s+taxes\s*\)?'
    r'|\(?\s*inclusive\s+of\s+taxes\s*\)?'
    r'|\(?\s*incl\.?\s*taxes\s*\)?'
    r'|\(?\s*incl\s*taxes\s*\)?'
    r')',
    re.I
)

# Net quantity label anchor
RE_NET_QTY_LABEL = re.compile(
    r'\b(?:Net\s*(?:Weight|Wt\.?|Quantity|Qty\.?|Volume|Vol\.?|Content|Amount))\b',
    re.I
)

# Quantity value+unit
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

# Date formats: supports DD/MM/YYYY, DD/MM/YY, MM/YYYY, MM/YY, YYYY/MM, Mon YYYY, Mon YY, DD Mon YYYY, DD Mon YY
RE_DATE_NUM     = re.compile(r'\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b')
RE_DATE_MMYY    = re.compile(r'\b(0?[1-9]|1[0-2])[/\-](20\d{2}|\d{2})\b')
RE_DATE_YYYYMM  = re.compile(r'\b(20\d{2})[/\-](0?[1-9]|1[0-2])\b')
RE_DATE_MONYR   = re.compile(
    r'\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{2,4})\b', re.I)
RE_DATE_DDMONYR = re.compile(
    r'\b(\d{1,2})\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{2,4})\b', re.I)

RE_DATE_ROLE = re.compile(
    r'(mfg|manufactur\w*|pkd|packed|best\s*before|use\s*by|exp\w*|expiry'
    r'|date\s+of\s+pack|date\s+of\s+mfg|manufactured\s+on)',
    re.I
)

# Duration-based expiry & Best Before phrases:
# Handles "Best Before 12 Months from Mfg", "Best Before: 24 Months from the date of manufacture",
# "Use within 6 months", "EXP. DATE: 04/2027", "Best Before 12/2026", etc.
RE_BEST_BEFORE_PHRASE = re.compile(
    r'\b(?:best\s*(?:before|by)|use\s*(?:by|within)|expiry\s*(?:date)?|exp\.?\s*(?:date)?)\b'
    r'[\s:.\-]*'
    r'('
    r'(?:within\s+)?(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|eighteen|twenty[\s\-]*four|thirty[\s\-]*six)\s*(?:months?|years?|days?|weeks?)'
    r'(?:\s*(?:from|of|after)\s*(?:the\s+)?(?:date\s+of\s+)?(?:mfg|mfd|manufactur\w*|pack\w*|pkd|production))?'
    r'|'
    r'\b\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b'
    r'|'
    r'\b(?:0?[1-9]|1[0-2])[/\-](?:20\d{2}|\d{2})\b'
    r'|'
    r'\b(?:20\d{2})[/\-](?:0?[1-9]|1[0-2])\b'
    r'|'
    r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{2,4}\b'
    r'|'
    r'\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{2,4}\b'
    r')',
    re.I
)

RE_DURATION_EXPIRY = re.compile(
    r'(?:'
    r'(\d{1,3}|one|two|three|four|five|six|twelve|eighteen|twenty[\s\-]*four|thirty[\s\-]*six)\s*(months?|years?|days?|weeks?)'
    r'(?:\s*(?:from|of|after)\s*(?:the\s+)?(?:date\s+of\s+)?(?:mfg|mfd|manufactur\w*|pack\w*|pkd|production))?'
    r'|from\s+mfg\.?\s*(?:date)?|after\s+(?:mfg|manufacturing|packaging)'
    r'|best\s*(?:before|by)\s*[:.\-]?\s*(\d{1,3})\s*(months?|years?|days?|weeks?)'
    r'|use\s+(?:with)?in\s*[:.\-]?\s*(\d{1,3})\s*(months?|years?|days?|weeks?)'
    r')',
    re.I
)

# Batch / Lot Number pattern (supports inline and next-line batch codes like 6425E/01, BN-001, L12345)
RE_BATCH_FALLBACK = re.compile(
    r'\b(?:batch\s*(?:no\.?|number|code)?|lot\s*(?:no\.?|number|code)?|b\.?\s*no\.?)\s*[:.\-]?\s*(?:\n|\r\n)?\s*([A-Za-z0-9/\-_]{2,30})',
    re.I
)

# Company suffixes that should NOT appear in batch/lot numbers
_COMPANY_SUFFIXES_RE = re.compile(
    r'\b(?:Pvt|Ltd|Inc|Corp|LLC|LLP|Co\b|Company|Foods|Fragrances|Industries|Enterprises|Limited|Private)\b',
    re.I
)

def _is_valid_batch_number(text: str) -> bool:
    """Return True if text looks like a plausible batch/lot number (e.g. BN-2024-001, 6425E/01, L12345).
    Return False if it looks like a company name or pure prose."""
    if not text or len(text) > 80:
        return False
    # Reject company names
    if _COMPANY_SUFFIXES_RE.search(text):
        return False
    # Must contain at least one digit
    if not re.search(r'\d', text):
        return False
    # Reject if it's mostly alphabetic words with spaces (looks like a name/address)
    words = text.split()
    if len(words) >= 4 and all(w.isalpha() for w in words):
        return False
    return True


def _is_standalone_suitable(key_name: str, candidate: str) -> bool:
    """Check if a standalone text value is a plausible match for the given key type.
    This prevents the ordered parser from blindly consuming the wrong value
    (e.g. a company name for batch, or a quantity for MRP)."""
    if not candidate:
        return False
    if key_name in ('mfd', 'exp'):
        # Must contain a date-like pattern or duration
        has_date = (RE_DATE_MMYY.search(candidate) or RE_DATE_NUM.search(candidate)
                    or RE_DATE_MONYR.search(candidate) or RE_DATE_DDMONYR.search(candidate))
        has_duration = RE_DURATION_EXPIRY.search(candidate)
        return bool(has_date or has_duration)
    elif key_name == 'batch':
        # Must not be a known company/address indicator, but fairly permissive
        # However, to prevent stealing MRP/USP, reject values that look strictly like prices
        if re.fullmatch(r'\d[\d,]*\.\d{2}', candidate):
            return False
        return _is_valid_batch_number(candidate)
    elif key_name == 'usp':
        # USP typically has a unit (e.g. Rs 58.33/100g)
        return bool(re.search(r'\d', candidate))
    elif key_name == 'mrp':
        # Must contain a number that looks like a price, NOT a measurement unit
        if re.search(r'\b(?:g|kg|mg|mL|ml|L|l|oz|tonne|piece|pieces)\b', candidate, re.I):
            return False
        return bool(re.search(r'\d', candidate))
    elif key_name == 'net_qty':
        return bool(RE_NET_QTY_VALUE.search(candidate))
    return True


_CROSS_PANEL_KEYWORDS = re.compile(
    r'\b(?:date\s+of\s+pack(?:aging)?|use\s+by|best\s+before|batch\s+no\.?|mfg\.?\s*date|manufactured\s+on)\b',
    re.I
)

_NUTRIENT_CONTEXT_WORDS = (
    'serving', 'per 100', 'nutriti', 'energy', 'fat', 'protein',
    'carb', 'sodium', 'sugar', 'vitamin', 'calcium', 'iron', 'saturated',
    'trans', 'omega', 'acid', 'kcal', 'kj', 'cholesterol', 'dietary',
    'potassium', 'zinc', 'mineral', 'rda', 'added sugar', 'approx value',
    'typical value', 'guideline daily',
)


def _clean_ocr_text_for_mrp(raw_text: str) -> str:
    """Preprocess OCR text to resolve common OCR misreadings of ₹ (Rupee symbol misrecognized as 7, z, ?, T)
    and normalize MRP label spacing."""
    text = raw_text
    text = re.sub(r'\bMRP\s*[₹7zT\?]\b(?:\s*[:.\-])?', 'MRP Rs. ', text, flags=re.I)
    text = re.sub(r'\(?\s*[₹7zT\?]\s*\)?\s*/\s*(?:ml|g|kg|l)', '(Rs.)/', text, flags=re.I)
    text = re.sub(r'\bUSP\s*\(?\s*[₹7zT\?]\s*\)?', 'USP (Rs.)', text, flags=re.I)
    return text


def _normalise_phone(raw: str) -> str:
    digits = re.sub(r'[\s\-.()+]', '', raw)
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in '6789':
        return digits
    return ''


_NUTRIENT_WORD_RE = re.compile(
    r'\b(?:carbohydrate|carb|protein|fat|fiber|fibre|sugar|sodium|energy|'
    r'calcium|vitamin|cholesterol|trans|saturated|omega|kcal|rda)\b',
    re.I
)
_NUTRIENT_QTY_RE  = re.compile(r'\d+\.?\d*\s*(?:g|mg|kcal|kj)\b', re.I)
_ADDRESS_KW_RE    = re.compile(
    r'\b(?:plot|no\.|road|street|area|nagar|colony|village|phase|'
    r'sector|block|floor|flat|building|industrial|pvt|ltd|limited|foods|'
    r'house|corp|enterprises|works|mills|india|gujarat|maharashtra|delhi|'
    r'rajkot|pune|mumbai|bangalore|anand|ahmedabad|gandhinagar)\b',
    re.I
)


def _clean_mfg_snippet(snippet: str) -> str:
    cleaned = []
    for line in snippet.split('\n'):
        s = line.strip()
        if not s:
            continue
        if re.match(r'^[\d\s.,\-/#:;()]+$', s):
            continue
        if sum(c.isalpha() for c in s) < 3 and not _ADDRESS_KW_RE.search(s):
            continue
        if _NUTRIENT_WORD_RE.search(s):
            continue
        if _NUTRIENT_QTY_RE.search(s) and not _ADDRESS_KW_RE.search(s):
            continue
        cleaned.append(s)
    return '\n'.join(cleaned)


def _detect_misleading_quantifier_in_qty_context(context_snippet: str) -> Optional[str]:
    if not context_snippet:
        return None

    cleaned_lines = []
    for line in context_snippet.split('\n'):
        low_line = line.lower()
        if any(kw in low_line for kw in _NUTRIENT_CONTEXT_WORDS):
            continue
        if re.search(r'\b(?:cook|boil|bake|heat|steep|ready\s+in|minutes?)\b', low_line):
            continue
        cleaned_lines.append(line)

    check_text = " ".join(cleaned_lines)

    m = re.search(
        r'(?:'
        r'\b(min(?:imum)?|max(?:imum)?|avg|average|approx(?:imately)?|about|not\s+less\s+than|nlt)\b\.?\s*[:\-]?\s*(?:\([^\)]*\)\s*)?\d[\d.,]*\s*(?:g|kg|mg|ml|l|piece|pieces)\b'
        r'|\b\d[\d.,]*\s*(?:g|kg|mg|ml|l|piece|pieces)\b\s*\(?\s*\b(min(?:imum)?|max(?:imum)?|avg|average|approx(?:imately)?|about|not\s+less\s+than|nlt)\b'
        r'|net\s*(?:quantity|content|wt\.?|weight|volume|vol\.?)\s*[:.\-]?\s*\(?\s*\b(min(?:imum)?|max(?:imum)?|avg|average|approx(?:imately)?|about|not\s+less\s+than|nlt)\b'
        r'|\b(min(?:imum)?|max(?:imum)?|avg|average|approx(?:imately)?|about|not\s+less\s+than|nlt)\b[\s\S]{1,20}?net\s*(?:quantity|content|wt\.?|weight|volume|vol\.?)'
        r'|([~±])\s*\d[\d.,]*\s*(?:g|kg|mg|ml|l|piece|pieces)\b'
        r'|net\s*(?:quantity|content|wt\.?|weight|volume|vol\.?)\s*[:.\-]?\s*([~±])'
        r')',
        check_text,
        re.I
    )
    if m:
        for g in m.groups():
            if g:
                return g.strip().lower()
    return None


_MONTH_MAP = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
}


def _parse_date_to_sortable_key(date_str: str) -> tuple:
    """Converts diverse date formats into a sortable (year, month, day) tuple."""
    if not date_str:
        return (0, 0, 0)
    s = date_str.strip()

    m = re.match(r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{2,4})', s, re.I)
    if m:
        month = _MONTH_MAP.get(m.group(1).lower()[:3], 1)
        yr = int(m.group(2))
        if yr < 100:
            yr += 2000
        return (yr, month, 1)

    m = re.match(r'(\d{1,2})\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{2,4})', s, re.I)
    if m:
        day = int(m.group(1))
        month = _MONTH_MAP.get(m.group(2).lower()[:3], 1)
        yr = int(m.group(3))
        if yr < 100:
            yr += 2000
        return (yr, month, day)

    m = re.match(r'(20\d{2})[/\-](0?[1-9]|1[0-2])\b', s)
    if m:
        return (int(m.group(1)), int(m.group(2)), 1)

    m = re.match(r'(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b', s)
    if m:
        day, month, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if yr < 100:
            yr += 2000
        if day > 12 and month <= 12:
            return (yr, month, day)
        elif month > 12 and day <= 12:
            return (yr, day, month)
        return (yr, month, day)

    m = re.match(r'(0?[1-9]|1[0-2])[/\-](20\d{2}|\d{2})\b', s)
    if m:
        month = int(m.group(1))
        yr = int(m.group(2))
        if yr < 100:
            yr += 2000
        return (yr, month, 1)

    return (0, 0, 0)


def _assign_mfg_and_exp_dates(dates_found: list) -> tuple[Optional[str], Optional[str]]:
    """
    Given detected dates, resolves:
    - mfg_date (Date of Manufacture / Packaging)
    - exp_date (Date of Expiry / Best Before / Use By)
    
    If 2 dates are found:
      - The lower (earlier) date is Manufacturing Date.
      - The higher (later) date is Expiry Date.
    If 1 date is found:
      - If tagged with exp/expiry/use by/best before, assign to exp_date.
      - Otherwise assign to mfg_date.
    """
    if not dates_found:
        return None, None

    unique_dates = []
    seen = set()
    for d_str, role in dates_found:
        if d_str not in seen:
            seen.add(d_str)
            unique_dates.append((d_str, role))

    if len(unique_dates) == 1:
        d_str, role = unique_dates[0]
        if role and re.search(r'exp\w*|expiry|use\s*by|best\s*before', role, re.I):
            return None, d_str
        return d_str, None

    # Sort dates chronologically: lower is MFD, higher is EXP
    sorted_dates = sorted(unique_dates, key=lambda x: _parse_date_to_sortable_key(x[0]))
    mfg_date = sorted_dates[0][0]
    exp_date = sorted_dates[-1][0]
    return mfg_date, exp_date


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
            role_window = full_text[max(0, m.start() - 80): m.start()]
            role = RE_DATE_ROLE.search(role_window)
            results.append((txt, role.group(0) if role else None))
    return results


def _parse_ordered_key_value_block(text: str) -> dict:
    """
    Detects two-column or sequentially ordered label blocks where keys are listed
    on the left in a specific order (e.g. MFD, Batch No, MRP, USP)
    and values are printed either:
      A) INLINE on the same line after ':' (e.g. 'MRP Rs. : 1495.00')
      B) In the exact same sequence on separate lines below/to the right
    Handles both layouts and mixtures of both.
    """
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    if not lines:
        return {}

    key_patterns = [
        ('mfd', re.compile(r'^(?:mfd|mfg|pkd|packed|date\s+of\s+mfg|date\s+of\s+pack(?:aging)?)\b', re.I)),
        ('exp', re.compile(r'^(?:exp(?:iry)?(?:\s+date)?|use\s*by|best\s+before|bb)\b', re.I)),
        ('batch', re.compile(r'^(?:batch\s*no\.?|batch|lot\s*no\.?|lot|b\.?\s*no\.?)\b', re.I)),
        ('mrp', re.compile(r'^(?:mrp|max\.?\s*retail\s*price|maximum\s*retail\s*price)\b', re.I)),
        ('tax', re.compile(r'^\(?\s*(?:incl|inclusive)\b', re.I)),
        ('usp', re.compile(r'^(?:usp|unit\s*sale\s*price)\b', re.I)),
        ('net_qty', re.compile(r'^(?:net\s*qty|net\s*quantity|net\s*wt\.?|net\s*content)\b', re.I)),
    ]

    # Phase 1: Classify each line into (key_name, inline_value_or_None) or standalone_value
    ordered_keys = []       # [(key_name, inline_value_or_None), ...]
    standalone_values = []  # non-key, non-qty lines available for sequential mapping

    for l in lines:
        matched_key = None
        matched_re = None
        for k_name, k_re in key_patterns:
            if k_re.search(l):
                matched_key = k_name
                matched_re = k_re
                break

        if matched_key:
            # Try to extract inline value (text after ':')
            inline_val = None
            if ':' in l:
                after_colon = l.split(':', 1)[1].strip()
                # Strip leading noise chars like '-', '.', spaces
                after_colon = re.sub(r'^[\s\-\.]+', '', after_colon).strip()
                # Remove currency identifiers if present right after colon
                after_colon = re.sub(r'^(?:rs\.?|inr|₹)\s*', '', after_colon, flags=re.I).strip()
                if after_colon:
                    inline_val = after_colon
            else:
                # If no colon, extract space-separated inline value by removing the key and prefixes (e.g. MRP Rs 1495.00)
                l_without_key = matched_re.sub('', l).strip()
                l_val = re.sub(r'^(?:rs\.?|inr|₹|-|\.)\s*', '', l_without_key, flags=re.I).strip()
                if l_val:
                    inline_val = l_val
            ordered_keys.append((matched_key, inline_val))
        else:
            standalone_values.append(l)

    # Phase 2: Determine tax clause
    has_tax_clause = any(k == 'tax' for k, _ in ordered_keys)
    result = {}
    if has_tax_clause:
        result['mrp_has_tax_clause'] = True

    # Phase 3: For each value-bearing key, use inline value if available,
    # otherwise consume next standalone value sequentially
    standalone_idx = 0
    for key_name, inline_val in ordered_keys:
        if key_name == 'tax':
            continue  # tax is a modifier, not a value-bearing key

        val_str = inline_val
        if val_str is None and standalone_idx < len(standalone_values):
            candidate = standalone_values[standalone_idx]
            if _is_standalone_suitable(key_name, candidate):
                val_str = candidate
                standalone_idx += 1
            # else: skip this standalone value for this key, don't consume it

        if val_str is None:
            continue

        if key_name == 'mfd':
            date_m = RE_DATE_MMYY.search(val_str) or RE_DATE_NUM.search(val_str) or RE_DATE_MONYR.search(val_str)
            if date_m:
                result['mfg_date'] = date_m.group(0)
                result.setdefault('dates_found', []).append((date_m.group(0), 'mfd'))
        elif key_name == 'exp':
            date_m = RE_DATE_MMYY.search(val_str) or RE_DATE_NUM.search(val_str) or RE_DATE_MONYR.search(val_str)
            if date_m:
                result['exp_date'] = date_m.group(0)
                result.setdefault('dates_found', []).append((date_m.group(0), 'exp'))
            else:
                # Check for duration declarations like "12 Months from Mfg"
                duration_m = RE_DURATION_EXPIRY.search(val_str)
                if duration_m:
                    result['exp_date'] = val_str.strip()
        elif key_name == 'batch':
            if _is_valid_batch_number(val_str):
                result['batch_number'] = val_str
        elif key_name == 'mrp':
            # Reject if value contains a measurement unit (it's a quantity, not a price)
            if re.search(r'\b(?:g|kg|mg|mL|ml|L|l|oz|fl\.?\s*oz|lb|lbs|tonne|piece|pieces)\b', val_str, re.I):
                continue
            m = re.search(r'(\d[\d,]*\.\d{2}|\d{2,6})', val_str)
            if m:
                try:
                    result['mrp_value'] = float(m.group(1).replace(',', ''))
                except ValueError:
                    pass
        elif key_name == 'usp':
            # USP can have units
            m = re.search(r'(\d[\d,]*\.\d+|\d+)', val_str)
            if m:
                try:
                    result['usp_value'] = float(m.group(1).replace(',', ''))
                except ValueError:
                    pass
        elif key_name == 'net_qty':
            m = RE_NET_QTY_VALUE.search(val_str)
            if m:
                try:
                    result['net_qty_value'] = float(m.group(1).replace(',', ''))
                    result['net_qty_unit'] = m.group(2)
                except ValueError:
                    pass

    return result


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
    valid_unit_also_present: bool = False  # True when both banned + valid metric units are declared
    misleading_quantifier_found: Optional[str] = None
    dates_found: list = field(default_factory=list)  # [(text, nearby_role)]
    mfg_date: Optional[str] = None
    exp_date: Optional[str] = None
    batch_number: Optional[str] = None
    usp_value: Optional[float] = None
    toll_free_numbers: list = field(default_factory=list)
    mrp_label_present_but_blank: bool = False
    net_qty_label_present_but_blank: bool = False
    references_other_panel: bool = False


def extract_fields(full_text: str) -> ExtractionResult:
    r = ExtractionResult()
    cleaned_full_text = _clean_ocr_text_for_mrp(full_text)

    # 0. Check for sequential/ordered label layout (e.g. MFD, Batch No, MRP, USP)
    ordered_info = _parse_ordered_key_value_block(cleaned_full_text)
    if ordered_info.get('mrp_value'):
        r.mrp_value = ordered_info['mrp_value']
    if ordered_info.get('mrp_has_tax_clause'):
        r.mrp_has_tax_clause = True
    if ordered_info.get('mfg_date'):
        r.mfg_date = ordered_info['mfg_date']
    if ordered_info.get('exp_date'):
        r.exp_date = ordered_info['exp_date']
    if ordered_info.get('batch_number'):
        r.batch_number = ordered_info['batch_number']
    if ordered_info.get('usp_value'):
        r.usp_value = ordered_info['usp_value']
    if ordered_info.get('net_qty_value'):
        r.net_qty_value = ordered_info['net_qty_value']
        r.net_qty_unit = ordered_info.get('net_qty_unit')
    if ordered_info.get('dates_found'):
        r.dates_found.extend(ordered_info['dates_found'])

    # --- Batch / Lot Number Fallback ---
    if not r.batch_number:
        for bm in RE_BATCH_FALLBACK.finditer(cleaned_full_text):
            cand = bm.group(1).strip()
            if _is_valid_batch_number(cand):
                r.batch_number = cand
                break

    # --- Manufacturer / Marketer ---
    mfg_match = RE_MANUFACTURER.search(cleaned_full_text)
    if mfg_match:
        snippet = mfg_match.group(1).strip()
        stop_match = re.search(r'\b(Ph(?:one)?|Tel|Email|Website|Customer|Toll|FSSAI|Lic|Batch|MRP|Net|Ingredients|Date|Mfg\.?\s*$|Mfd\.?\s*$)\b', snippet, re.I)
        if stop_match:
            snippet = snippet[:stop_match.start()].strip()
        snippet = _clean_mfg_snippet(snippet)
        # Strip trailing "Mfg." / "Mfd." that may be left over from adjacent fields
        snippet = re.sub(r'\s*\b(?:Mfg|Mfd)\.?\s*$', '', snippet, flags=re.I).strip()
        r.manufacturer_name_address = snippet if snippet else None

    # --- Commodity / Generic Name ---
    comm_match = RE_COMMODITY.search(cleaned_full_text)
    if comm_match:
        r.commodity_name = comm_match.group(1).strip()

    # --- Email ---
    r.manufacturer_email = RE_EMAIL.findall(cleaned_full_text)

    # --- Phone (deduplicated, normalised to 10-digit) ---
    seen_phones: set = set()
    for m in RE_PHONE.finditer(cleaned_full_text):
        normalised = _normalise_phone(m.group(0))
        if normalised and normalised not in seen_phones:
            seen_phones.add(normalised)
            r.manufacturer_phone.append(normalised)

    # --- Toll-free ---
    r.toll_free_numbers = RE_TOLLFREE.findall(cleaned_full_text)

    # --- Website (www. prefix required, deduplicated) ---
    r.website = list(dict.fromkeys(RE_WEBSITE.findall(cleaned_full_text)))

    # --- Pincode ---
    r.pincode_candidates = RE_PINCODE.findall(cleaned_full_text)

    # --- Cross-panel reference ---
    r.references_other_panel = bool(RE_CROSS_PANEL_REF.search(cleaned_full_text))
    if not r.references_other_panel:
        for kw_match in _CROSS_PANEL_KEYWORDS.finditer(cleaned_full_text):
            window = cleaned_full_text[kw_match.end(): kw_match.end() + 30]
            if not re.search(r'\d{2,}', window):
                r.references_other_panel = True
                break

    # --- State ---
    low = cleaned_full_text.lower()
    for state in INDIAN_STATES:
        if state in low:
            r.state_mentioned = state
            break

    # --- MRP Extraction (Fallback if not already parsed via sequential block) ---
    if r.mrp_value is None:
        for mrp_match in RE_MRP.finditer(cleaned_full_text):
            raw_val = float(mrp_match.group(1).replace(',', ''))
            if raw_val < 1.0:
                continue
            pre_char = cleaned_full_text[mrp_match.start(1) - 1] if mrp_match.start(1) > 0 else ''
            if pre_char == '/':
                continue
            post_context = cleaned_full_text[mrp_match.end(1):mrp_match.end(1)+2]
            if re.match(r'-\d', post_context):
                continue

            r.mrp_value = raw_val
            break

    # Wide-window MRP extraction
    mrp_label_match = RE_MRP_LABEL.search(cleaned_full_text)
    if mrp_label_match:
        window_start = mrp_label_match.start()
        window_end = min(len(cleaned_full_text), mrp_label_match.end() + 300)
        window = cleaned_full_text[window_start:window_end]

        if r.mrp_value is None:
            candidates = []
            for num_m in re.finditer(r'\b(\d[\d,]*\.\d{2}|\d{2,6})\b', window):
                val_str = num_m.group(1).replace(',', '')
                try:
                    val = float(val_str)
                except ValueError:
                    continue
                if val < 1.0:
                    continue

                # Reject exact 6 digit integers without decimals (highly likely to be an Indian pincode)
                if '.' not in val_str and re.fullmatch(r'[1-9]\d{5}', val_str):
                    continue

                pre_c = window[num_m.start() - 1] if num_m.start() > 0 else ''
                post_c = window[num_m.end(): num_m.end() + 2]
                if pre_c in ('/', '-') or post_c.startswith('/') or re.match(r'-\d', post_c):
                    continue

                # Ensure the number is directly attached to a unit, OR explicitly preceded by USP
                # to prevent MRP values from being incorrectly marked as USP candidates
                pre_ctx = window[max(0, num_m.start() - 30): num_m.start()].lower()
                post_ctx = window[num_m.end(): min(len(window), num_m.end() + 15)].lower()
                
                is_usp = False
                if re.search(r'\busp\b\s*[:.\-]?\s*(?:rs\.?|inr|₹)?\s*$', pre_ctx):
                    is_usp = True
                elif re.search(r'^\s*/\s*(?:\d+\s*)?(?:ml|g|kg|l|mg|pc|pcs)\b', post_ctx):
                    is_usp = True
                elif re.search(r'^\s*per\s*(?:\d+\s*)?(?:ml|g|kg|l|mg|pc|pcs)\b', post_ctx):
                    is_usp = True
                candidates.append((val, is_usp, num_m.start()))

            non_usp = [c for c in candidates if not c[1]]
            usp_cands = [c for c in candidates if c[1]]
            
            if non_usp:
                r.mrp_value = max(c[0] for c in non_usp)
            elif candidates:
                r.mrp_value = max(c[0] for c in candidates)

        # If USP wasn't found by the ordered parser, try to find it near MRP
        if r.usp_value is None and 'usp_cands' in locals() and usp_cands:
            r.usp_value = max(c[0] for c in usp_cands)

        if r.mrp_value is None:
            r.mrp_label_present_but_blank = True

        if not r.mrp_has_tax_clause:
            r.mrp_has_tax_clause = bool(RE_INCL_TAX.search(window))

    # --- Net Quantity: anchored to label, 150-char window after it ---
    label_match = RE_NET_QTY_LABEL.search(full_text)
    if label_match:
        window_start = max(0, label_match.start() - 30)
        window_end = min(len(full_text), label_match.end() + 150)
        window = full_text[label_match.end(): window_end]
        surrounding_qty_context = full_text[window_start: window_end]

        fallback_net_qty_value = None
        fallback_net_qty_unit = None
        for qty_match in RE_NET_QTY_VALUE.finditer(window):
            val = float(qty_match.group(1).replace(',', '').replace(' ', ''))
            unit = qty_match.group(2)
            pre_char = window[qty_match.start(1) - 1] if qty_match.start(1) > 0 else ''
            if pre_char == '/':
                continue
            surrounding = window[max(0, qty_match.start() - 10): qty_match.end() + 5]
            if re.search(r'\d+[/\\]\d', surrounding):
                continue
            ctx = window[max(0, qty_match.start() - 80): qty_match.start()].lower()
            if any(kw in ctx for kw in _NUTRIENT_CONTEXT_WORDS):
                continue
            fallback_net_qty_value = val
            fallback_net_qty_unit = unit
            break
            
        if fallback_net_qty_value is None:
            r.net_qty_label_present_but_blank = True
        else:
            r.net_qty_value = fallback_net_qty_value
            r.net_qty_unit = fallback_net_qty_unit
            r.misleading_quantifier_found = _detect_misleading_quantifier_in_qty_context(surrounding_qty_context)
            r.misleading_quantifier_found = _detect_misleading_quantifier_in_qty_context(surrounding_qty_context)
    else:
        # Fallback: scan whole text but reject nutritional context, tiny values,
        # and batch-code fractions
        for qty_match in RE_NET_QTY_VALUE.finditer(full_text):
            val = float(qty_match.group(1).replace(',', '').replace(' ', ''))
            unit = qty_match.group(2)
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
                continue
            r.net_qty_value = val
            r.net_qty_unit = unit

            match_ctx = full_text[max(0, qty_match.start() - 30): min(len(full_text), qty_match.end() + 30)]
            r.misleading_quantifier_found = _detect_misleading_quantifier_in_qty_context(match_ctx)
            break

    # --- Banned units ---
    # Only flag a banned unit violation if NO valid metric unit is also present.
    # Many products list dual declarations (e.g. '30 ml / 1 oz') which is acceptable.
    for banned in BANNED_UNITS:
        if re.search(rf'\b{re.escape(banned)}\b', low):
            r.banned_unit_found = banned
            break
    if r.banned_unit_found:
        # Check if any valid metric/SI unit is also present in the text
        for valid_u in VALID_UNITS:
            if re.search(rf'\b{re.escape(valid_u)}\b', low):
                r.valid_unit_also_present = True
                break

    # --- Dates ---
    collected_dates = _collect_dates(full_text)
    if collected_dates:
        r.dates_found.extend(collected_dates)

    # Assign mfg_date (lower date) and exp_date (higher date)
    if r.dates_found:
        m_date, e_date = _assign_mfg_and_exp_dates(r.dates_found)
        if not r.mfg_date and m_date:
            r.mfg_date = m_date
        if not r.exp_date and e_date:
            r.exp_date = e_date

    # --- Best Before / Duration-based expiry fallback ---
    if not r.exp_date:
        bb_m = RE_BEST_BEFORE_PHRASE.search(full_text)
        if bb_m:
            r.exp_date = bb_m.group(0).strip().replace("\n", " ")
        else:
            dur_match = RE_DURATION_EXPIRY.search(full_text)
            if dur_match:
                r.exp_date = dur_match.group(0).strip()

    # --- Batch / Lot Number Final Fallback ---
    if not r.batch_number:
        for bm in RE_BATCH_FALLBACK.finditer(full_text):
            cand = bm.group(1).strip()
            if _is_valid_batch_number(cand):
                r.batch_number = cand
                break

    # --- Cross-panel Reference Fallback ---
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
            "MRP is declared but 'inclusive of all taxes' (or equivalent tax clause) is missing or not adjacent to the price."))

    if extraction.mrp_label_present_but_blank and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(e)", "violation",
            "'MRP' label is printed but no price value follows it on this panel — mandatory declaration missing."))

    if extraction.net_qty_label_present_but_blank and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(b)", "violation",
            "Net quantity label is printed but no value/unit follows it — mandatory declaration missing."))

    if extraction.banned_unit_found and not extraction.valid_unit_also_present:
        flags.append(ComplianceFlag(
            "Rule 6(1)(c), Standards of Weights and Measures", "violation",
            f"Non-standard unit '{extraction.banned_unit_found}' used — only metric/Indian standard units are permitted."))

    if extraction.misleading_quantifier_found:
        flags.append(ComplianceFlag(
            "Rule 8", "violation",
            f"Net quantity is qualified with '{extraction.misleading_quantifier_found}' — "
            "minimum/maximum/average/approximate declarations are not permitted on net weight under Rule 8; an exact net quantity is required."))

    # Missing mandatory MRP
    if extraction.mrp_value is None and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(e)", "violation",
            "Maximum Retail Price (MRP) declaration is missing — mandatory declaration under Rule 6(1)(e)."))

    # Missing mandatory Net Quantity
    if extraction.net_qty_value is None and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(b)", "violation",
            "Net quantity declaration is missing — mandatory declaration under Rule 6(1)(b)."))

    # Missing mandatory Expiry Date / Best Before
    if not extraction.exp_date and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(f)", "violation",
            "Expiry date / use-by date / best-before declaration is missing — mandatory declaration under Rule 6(1)(f)."))

    # Missing mandatory Date of Manufacture / Pkg
    if not extraction.mfg_date and not extraction.dates_found and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(d)", "violation",
            "Month and year of manufacture or pre-packaging is missing — mandatory declaration under Rule 6(1)(d)."))

    # Missing mandatory Consumer Care details
    if not extraction.manufacturer_email and not extraction.manufacturer_phone \
            and not extraction.toll_free_numbers and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(a) / Consumer Care", "violation",
            "Consumer care contact details (phone, email, or helpline) are missing — mandatory under Rule 6(1)(a)."))

    # Missing mandatory Manufacturer Name and Address
    if not extraction.manufacturer_name_address and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(a)", "violation",
            "Name and complete address of the manufacturer/packer/importer is missing — mandatory declaration under Rule 6(1)(a)."))

    # Missing Batch / Lot Number
    if not extraction.batch_number and not extraction.references_other_panel:
        flags.append(ComplianceFlag(
            "Rule 6(1)(c)", "violation",
            "Batch, lot, or code number declaration is missing — mandatory declaration under Rule 6(1)(c)."))

    if pdp_area_cm2 is not None and measured_font_height_mm is not None:
        required = required_min_height_mm(pdp_area_cm2, is_molded)
        if measured_font_height_mm < required:
            flags.append(ComplianceFlag(
                "Rule 7(3), Second Schedule",
                "violation",
                f"Declaration height {measured_font_height_mm:.2f}mm is below the required "
                f"{required:.2f}mm for a {pdp_area_cm2:.1f}cm² panel."))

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
