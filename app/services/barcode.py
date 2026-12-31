import os
import re
from typing import Any

import requests

from app.services.normalizer import utc_now_iso

HEADERS = {"User-Agent": "lotbell/0.1 (household safety lookup)"}
TIMEOUT = 10


def candidate_codes(raw_code: str) -> list[str]:
    digits = re.sub(r"\D", "", raw_code or "")
    if not digits:
        return []
    codes = [digits]
    if len(digits) == 12:
        codes.append("0" + digits)
    elif len(digits) == 13 and digits.startswith("0"):
        codes.append(digits[1:])
    return codes


def _lookup_open_food_family(code: str, http_get=requests.get) -> dict[str, Any] | None:
    endpoints = [
        ("OpenFoodFacts", f"https://world.openfoodfacts.org/api/v3/product/{code}.json"),
        ("OpenPetFoodFacts", f"https://world.openpetfoodfacts.org/api/v2/product/{code}.json"),
        ("OpenProductsFacts", f"https://world.openproductsfacts.org/api/v2/product/{code}.json"),
        ("OpenBeautyFacts", f"https://world.openbeautyfacts.org/api/v2/product/{code}.json"),
    ]
    for source_name, url in endpoints:
        resp = http_get(url, headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code != 200:
            continue
        data = resp.json()
        if data.get("status") == 0 or not data.get("product"):
            continue
        p = data["product"]
        name = p.get("product_name") or p.get("generic_name")
        if name:
            return {
                "upc_ean": code,
                "product_name": name.strip(),
                "brand": (p.get("brands") or "").split(",")[0].strip() or None,
                "category": "Pets" if "Pet" in source_name else ("Food" if "Food" in source_name else "Home & Kitchen"),
                "image_url": p.get("image_front_small_url") or p.get("image_url"),
                "lookup_source": source_name,
            }
    return None


def _lookup_usda_fdc(code: str, http_get=requests.get) -> dict[str, Any] | None:
    api_key = os.getenv("DATA_GOV_API_KEY")
    if not api_key:
        return None
    resp = http_get(
        "https://api.nal.usda.gov/fdc/v1/foods/search",
        params={"query": code, "dataType": "Branded", "pageSize": 3, "api_key": api_key},
        headers=HEADERS,
        timeout=TIMEOUT,
    )
    if resp.status_code != 200:
        return None
    for food in resp.json().get("foods", []):
        if food.get("gtinUpc") == code or food.get("description"):
            return {
                "upc_ean": code,
                "product_name": food.get("description"),
                "brand": food.get("brandOwner") or food.get("brandName"),
                "category": "Food",
                "image_url": None,
                "lookup_source": "USDA_FDC",
            }
    return None


def _lookup_upcitemdb(code: str, http_get=requests.get) -> dict[str, Any] | None:
    resp = http_get(
        "https://api.upcitemdb.com/prod/trial/lookup",
        params={"upc": code},
        headers=HEADERS,
        timeout=TIMEOUT,
    )
    if resp.status_code != 200:
        return None
    items = resp.json().get("items") or []
    if not items:
        return None
    first = items[0]
    images = first.get("images") or []
    return {
        "upc_ean": code,
        "product_name": first.get("title"),
        "brand": first.get("brand") or None,
        "category": "Home & Kitchen",
        "image_url": images[0] if images else None,
        "lookup_source": "UPCitemdb",
    }


def lookup_barcode(conn, raw_code: str, http_get=requests.get) -> dict[str, Any]:
    codes = candidate_codes(raw_code)
    if not codes:
        return {"found": False, "error": "Invalid barcode digits."}

    for c in codes:
        cached = conn.execute("SELECT * FROM barcode_cache WHERE upc_ean = ?", (c,)).fetchone()
        if cached:
            row = dict(cached)
            row["cached"] = True
            row["found"] = bool(row["found"])
            return row

    for c in codes:
        for fn in (_lookup_open_food_family, _lookup_usda_fdc, _lookup_upcitemdb):
            try:
                hit = fn(c, http_get=http_get)
            except Exception:
                hit = None
            if hit:
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT OR REPLACE INTO barcode_cache
                        (upc_ean, product_name, brand, category, image_url, lookup_source, found, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (hit["upc_ean"], hit["product_name"], hit["brand"], hit["category"],
                     hit["image_url"], hit["lookup_source"], now),
                )
                conn.commit()
                return {**hit, "found": True, "cached": False, "fetched_at": now}

    primary = codes[0]
    now = utc_now_iso()
    conn.execute(
        "INSERT OR REPLACE INTO barcode_cache (upc_ean, lookup_source, found, fetched_at) VALUES (?, 'none', 0, ?)",
        (primary, now),
    )
    conn.commit()
    return {"upc_ean": primary, "found": False, "cached": False, "fetched_at": now}
