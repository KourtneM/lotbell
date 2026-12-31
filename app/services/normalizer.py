import hashlib
import html
import json
import re
from datetime import datetime, timezone
from typing import Any

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IA": "Iowa", "IN": "Indiana", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

AMBIGUOUS_CODES = {"IN", "OR", "ME", "OK", "HI", "ID", "DE", "OH", "LA", "MA", "PA"}

ALLERGEN_PATTERNS = {
    "milk": r"\b(milk|dairy|whey|casein|lactose)\b",
    "egg": r"\beggs?\b",
    "peanut": r"\bpeanuts?\b",
    "tree_nut": r"\b(tree nuts?|almonds?|cashews?|walnuts?|pecans?|pistachios?|hazelnuts?|macadamia|brazil nuts?)\b",
    "soy": r"\b(soy|soya|soybeans?)\b",
    "wheat": r"\b(wheat|gluten)\b",
    "fish": r"\b(fish|salmon|tuna|cod|anchov(?:y|ies))\b",
    "shellfish": r"\b(shellfish|crustacean|shrimp|crab|lobster|crawfish|prawn)\b",
    "sesame": r"\bsesame\b",
}

PATHOGEN_PATTERNS = {
    "Listeria monocytogenes": r"\blisteria\b",
    "Salmonella": r"\bsalmonella\b",
    "E. coli": r"\be\.?\s*coli\b|\bescherichia coli\b",
    "Clostridium botulinum": r"\bbotulism\b|\bbotulinum\b",
    "Campylobacter": r"\bcampylobacter\b",
    "Shigella": r"\bshigella\b",
    "Cyclospora": r"\bcyclospora\b",
    "Cronobacter": r"\bcronobacter\b",
    "Hepatitis A": r"\bhepatitis\s+a\b",
    "Norovirus": r"\bnorovirus\b",
}

KNOWN_RETAILERS = [
    "Amazon", "Costco", "Target", "Walmart", "Etsy", "eBay",
    "Home Depot", "Lowe's", "Sam's Club", "Whole Foods", "Trader Joe's",
    "Kroger", "Publix", "Aldi", "CVS", "Walgreens", "Wayfair", "Best Buy",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(as_text(v) for v in value if v is not None).strip()
    if isinstance(value, dict):
        return " ".join(as_text(v) for v in value.values() if v is not None).strip()
    return str(value).strip()


def clean_html(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    stripped = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", stripped).strip()


def parse_date(value: Any) -> str | None:
    raw = as_text(value)
    if not raw:
        return None
    digits = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", raw)
    if digits:
        return f"{digits.group(1)}-{digits.group(2)}-{digits.group(3)}"
    iso = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    if iso:
        return iso.group(1)
    for fmt in ("%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def compute_version_hash(material_fields: dict[str, Any]) -> str:
    canonical = json.dumps(material_fields, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def extract_allergens(text: str) -> list[str]:
    lowered = text.lower()
    return [name for name, pat in ALLERGEN_PATTERNS.items() if re.search(pat, lowered)]


def extract_pathogens(text: str) -> list[str]:
    lowered = text.lower()
    return [name for name, pat in PATHOGEN_PATTERNS.items() if re.search(pat, lowered)]


def extract_states(text: str) -> tuple[list[str], int]:
    if not text:
        return [], 0
    if re.search(r"\bnationwide\b|\ball\s+50\s+states\b|\ball\s+states\b", text, re.I):
        return ["ALL"], 1

    found: set[str] = set()
    for code, full_name in US_STATES.items():
        if re.search(rf"\b{re.escape(full_name)}\b", text, re.I):
            found.add(code)

    alpha = [c for c in text if c.isalpha()]
    mostly_upper = bool(alpha) and (sum(1 for c in alpha if c.isupper()) / len(alpha)) > 0.70

    for code in US_STATES:
        if mostly_upper and code in AMBIGUOUS_CODES:
            continue
        if re.search(rf"(?<![A-Za-z]){code}(?![A-Za-z])", text):
            found.add(code)

    return sorted(found), 0


def extract_price_range(text: str) -> tuple[float | None, float | None]:
    matches = re.findall(r"\$([0-9,]+(?:\.[0-9]{1,2})?)", text or "")
    prices: list[float] = []
    for raw in matches:
        try:
            prices.append(float(raw.replace(",", "")))
        except ValueError:
            continue
    return (min(prices), max(prices)) if prices else (None, None)


def extract_no_receipt(text: str) -> int | None:
    lowered = (text or "").lower()
    if any(p in lowered for p in (
        "no receipt", "without a receipt", "receipt is not required",
        "proof of purchase is not required",
    )):
        return 1
    if any(p in lowered for p in (
        "receipt required", "receipt is required", "proof of purchase required",
    )):
        return 0
    return None


def extract_remedy_type(text: str) -> str:
    lowered = (text or "").lower()
    if "refund" in lowered:
        return "Refund"
    if "repair" in lowered:
        return "Repair"
    if "replace" in lowered or "replacement" in lowered:
        return "Replace"
    if any(w in lowered for w in ("dispose", "discard", "destroy", "throw away")):
        return "Dispose"
    return "Unknown"


def extract_code_hints(text: str) -> list[str]:
    if not text:
        return []
    patterns = [
        r"(?:lot|batch|upc|model|serial)\s*(?:#|no\.?|number|code)?[:\s]*[A-Z0-9][A-Z0-9\-/]{3,20}",
        r"\b(?:EST\.?|P-?)\s*\d{1,6}[A-Z]?\b",
        r"\bbest\s*(?:if\s*used\s*)?by[:\s]*[A-Za-z0-9/\-\s]{4,18}",
    ]
    hints: list[str] = []
    for pat in patterns:
        for m in re.findall(pat, text, re.I):
            cleaned = re.sub(r"\s+", " ", m).strip(" ,;.")
            if cleaned and cleaned not in hints:
                hints.append(cleaned)
    return hints[:10]


def normalize_fda_item(item: dict[str, Any], sub_category: str) -> dict[str, Any]:
    now = utc_now_iso()
    external_id = as_text(item.get("recall_number")) or as_text(item.get("event_id"))
    firm = as_text(item.get("recalling_firm"))
    product = as_text(item.get("product_description"))
    reason = as_text(item.get("reason_for_recall"))
    code_info = as_text(item.get("code_info"))
    distribution = as_text(item.get("distribution_pattern"))
    classification = as_text(item.get("classification"))
    status = as_text(item.get("status")) or "Ongoing"
    states, is_nationwide = extract_states(distribution)
    combined = f"{product} {reason}"
    cls_low = classification.lower()
    severity = "High" if ("class i" in cls_low and "ii" not in cls_low) else (
        "Low" if "class iii" in cls_low else "Medium"
    )
    category = {"food": "Food", "drug": "Medicine", "device": "Medicine"}.get(sub_category, "Food")
    if sub_category == "food" and re.search(r"\b(pet|dog|cat)\b", combined, re.I):
        category = "Pets"

    title = (product[:120].rsplit(" ", 1)[0] if len(product) > 120 else product) or f"{firm} {sub_category.title()} Recall".strip()
    material = {
        "source": "FDA", "external_id": external_id, "status": status,
        "classification": classification, "product_description": product,
        "reason_summary": reason, "code_info_raw": code_info, "distribution_raw": distribution,
    }
    return {
        "recall": {
            "source": "FDA", "sub_category": sub_category, "external_id": external_id,
            "event_group_id": as_text(item.get("event_id")) or None, "notice_type": "Recall",
            "title": title, "brand_or_firm": firm or None, "product_description": product or None,
            "category": category, "status": status, "classification": classification or None,
            "severity": severity, "reason_summary": reason or None, "code_info_raw": code_info or None,
            "extracted_codes_json": json.dumps(extract_code_hints(code_info)),
            "pathogen_tags_json": json.dumps(extract_pathogens(combined)),
            "allergen_tags_json": json.dumps(extract_allergens(combined)),
            "illness_count": None, "hospitalization_count": None, "injury_summary": None,
            "distribution_raw": distribution or None, "affected_states_json": json.dumps(states),
            "is_nationwide": is_nationwide, "remedy_type": extract_remedy_type(reason),
            "remedy_summary": None, "estimated_price_min": None, "estimated_price_max": None,
            "no_receipt_needed": extract_no_receipt(reason),
            "agency_initiated_date": parse_date(item.get("recall_initiation_date")),
            "agency_published_date": parse_date(item.get("report_date")),
            "agency_updated_date": parse_date(item.get("termination_date")) or parse_date(item.get("report_date")),
            "official_url": "https://www.accessdata.fda.gov/scripts/ires/index.cfm",
            "notice_version_hash": compute_version_hash(material),
            "raw_json": json.dumps(item, ensure_ascii=False),
            "retrieved_at": now, "last_verified_at": now,
        },
        "images": [],
        "retailers": [],
    }


def normalize_cpsc_item(item: dict[str, Any]) -> dict[str, Any]:
    now = utc_now_iso()
    external_id = as_text(item.get("RecallNumber")) or as_text(item.get("RecallID"))
    title = as_text(item.get("Title"))
    desc = as_text(item.get("Description"))
    products = item.get("Products") if isinstance(item.get("Products"), list) else []
    hazards = item.get("Hazards") if isinstance(item.get("Hazards"), list) else []
    remedies = item.get("Remedies") if isinstance(item.get("Remedies"), list) else []
    injuries = item.get("Injuries") if isinstance(item.get("Injuries"), list) else []
    manufacturers = item.get("Manufacturers") if isinstance(item.get("Manufacturers"), list) else []
    retailers_raw = item.get("Retailers") if isinstance(item.get("Retailers"), list) else []
    images_raw = item.get("Images") if isinstance(item.get("Images"), list) else []

    product_text = " ".join(as_text(p.get("Name") or p.get("Description")) for p in products if isinstance(p, dict))
    hazard_text = " ".join(as_text(h.get("Name")) for h in hazards if isinstance(h, dict))
    remedy_text = " ".join(as_text(r.get("Name")) for r in remedies if isinstance(r, dict))
    injury_text = " ".join(as_text(i.get("Name")) for i in injuries if isinstance(i, dict))
    firm = ", ".join(dict.fromkeys(as_text(m.get("Name")) for m in manufacturers if isinstance(m, dict) and m.get("Name")))

    retailer_rows, retailer_blob_parts = [], []
    for r in retailers_raw:
        if isinstance(r, dict) and r.get("Name"):
            raw_detail = as_text(r.get("Name"))
            retailer_blob_parts.append(raw_detail)
            matched = next((n for n in KNOWN_RETAILERS if n.lower() in raw_detail.lower()), raw_detail[:40].strip(" .,-"))
            retailer_rows.append({"retailer_name": matched or "Retailer", "raw_detail": raw_detail})
    retailer_blob = " ".join(retailer_blob_parts)
    price_min, price_max = extract_price_range(retailer_blob)

    cat_text = f"{title} {product_text} {desc}".lower()
    category = "Baby & Kids" if any(w in cat_text for w in ("baby", "infant", "crib", "stroller", "toddler", "toy", "high chair")) else (
        "Pets" if any(w in cat_text for w in ("pet", "dog", "cat")) else "Home & Kitchen"
    )
    upc_raw = as_text(item.get("UPC"))
    code_info = f"UPC: {upc_raw}".strip() if upc_raw else ""

    images = [
        {"image_url": as_text(img.get("URL")), "caption": as_text(img.get("Caption")) or None,
         "is_primary": 1 if idx == 0 else 0, "source_note": "CPSC"}
        for idx, img in enumerate(images_raw)
        if isinstance(img, dict) and as_text(img.get("URL")).startswith(("https://", "http://"))
    ]
    hazard_low = f"{hazard_text} {injury_text}".lower()
    severity = "High" if any(w in hazard_low for w in (
        "death", "fire", "burn", "chok", "strangul", "suffocat", "poison", "electrocution", "lacerat", "tip-over"
    )) else "Medium"

    material = {
        "source": "CPSC", "external_id": external_id, "title": title, "description": desc,
        "hazard_text": hazard_text, "remedy_text": remedy_text, "upc_raw": upc_raw,
        "last_publish": as_text(item.get("LastPublishDate")),
    }
    return {
        "recall": {
            "source": "CPSC", "sub_category": "consumer", "external_id": external_id,
            "event_group_id": None, "notice_type": "Recall",
            "title": title or product_text[:120] or f"CPSC Recall {external_id}",
            "brand_or_firm": firm or None, "product_description": f"{product_text} {desc}".strip() or None,
            "category": category, "status": "Ongoing", "classification": None, "severity": severity,
            "reason_summary": hazard_text or None, "code_info_raw": code_info or None,
            "extracted_codes_json": json.dumps(extract_code_hints(f"{code_info} {desc}")),
            "pathogen_tags_json": "[]", "allergen_tags_json": "[]",
            "illness_count": None, "hospitalization_count": None, "injury_summary": injury_text or None,
            "distribution_raw": retailer_blob or None, "affected_states_json": json.dumps(["ALL"]),
            "is_nationwide": 1, "remedy_type": extract_remedy_type(remedy_text),
            "remedy_summary": remedy_text or None, "estimated_price_min": price_min,
            "estimated_price_max": price_max, "no_receipt_needed": extract_no_receipt(remedy_text),
            "agency_initiated_date": parse_date(item.get("RecallDate")),
            "agency_published_date": parse_date(item.get("RecallDate")),
            "agency_updated_date": parse_date(item.get("LastPublishDate")) or parse_date(item.get("RecallDate")),
            "official_url": as_text(item.get("URL")) or as_text(item.get("RecallURL")) or "https://www.cpsc.gov/Recalls",
            "notice_version_hash": compute_version_hash(material),
            "raw_json": json.dumps(item, ensure_ascii=False),
            "retrieved_at": now, "last_verified_at": now,
        },
        "images": images,
        "retailers": retailer_rows,
    }


def normalize_usda_item(item: dict[str, Any]) -> dict[str, Any]:
    now = utc_now_iso()
    title = clean_html(as_text(item.get("field_title")))
    raw_id = (
        as_text(item.get("field_recall_number"))
        or as_text(item.get("field_recall_number_export"))
        or as_text(item.get("field_id"))
        or as_text(item.get("id"))
        or hashlib.sha1(f"{title}|{as_text(item.get('field_recall_date'))}".encode("utf-8")).hexdigest()[:16]
    )
    risk_level = clean_html(as_text(item.get("field_risk_level")))
    recall_type = clean_html(as_text(item.get("field_recall_type")))
    products = clean_html(as_text(item.get("field_product_items")))
    reason = clean_html(as_text(item.get("field_recall_reason")) or as_text(item.get("field_summary")))
    states_raw = clean_html(as_text(item.get("field_states")))
    establishment = clean_html(as_text(item.get("field_establishment")))
    archived = as_text(item.get("field_archive_recall")).lower() in ("true", "1", "yes")
    notice_type = "Public Health Alert" if "alert" in f"{recall_type} {title}".lower() else "Recall"
    states, is_nationwide = extract_states(states_raw)
    combined = f"{title} {products} {reason}"
    risk_low = risk_level.lower()
    severity = "High" if ("high" in risk_low or ("class i" in risk_low and "ii" not in risk_low)) else (
        "Low" if ("low" in risk_low or "class iii" in risk_low) else "Medium"
    )
    material = {
        "source": "USDA_FSIS", "external_id": raw_id, "title": title, "risk_level": risk_level,
        "products": products, "reason": reason, "states": states_raw, "archived": archived,
    }
    return {
        "recall": {
            "source": "USDA_FSIS", "sub_category": "meat_poultry_egg", "external_id": raw_id,
            "event_group_id": None, "notice_type": notice_type,
            "title": title or f"USDA FSIS Notice {raw_id}", "brand_or_firm": establishment or None,
            "product_description": products or None, "category": "Food",
            "status": "Closed" if archived else "Ongoing", "classification": risk_level or None,
            "severity": severity, "reason_summary": reason or None, "code_info_raw": products or None,
            "extracted_codes_json": json.dumps(extract_code_hints(products)),
            "pathogen_tags_json": json.dumps(extract_pathogens(combined)),
            "allergen_tags_json": json.dumps(extract_allergens(combined)),
            "illness_count": None, "hospitalization_count": None, "injury_summary": None,
            "distribution_raw": states_raw or None, "affected_states_json": json.dumps(states),
            "is_nationwide": is_nationwide, "remedy_type": extract_remedy_type(combined),
            "remedy_summary": None, "estimated_price_min": None, "estimated_price_max": None,
            "no_receipt_needed": extract_no_receipt(combined),
            "agency_initiated_date": parse_date(item.get("field_recall_date")),
            "agency_published_date": parse_date(item.get("field_recall_date")),
            "agency_updated_date": parse_date(item.get("field_recall_date")),
            "official_url": as_text(item.get("field_recall_url")) or "https://www.fsis.usda.gov/recalls-alerts",
            "notice_version_hash": compute_version_hash(material),
            "raw_json": json.dumps(item, ensure_ascii=False),
            "retrieved_at": now, "last_verified_at": now,
        },
        "images": [],
        "retailers": [],
    }
