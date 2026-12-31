import json
import re
from typing import Any

from app.services.normalizer import utc_now_iso


def normalize_gtin(code: str | None) -> str:
    digits = re.sub(r"\D", "", code or "")
    if len(digits) == 12:
        return "0" + digits
    return digits


def _tokenize(text: str | None) -> set[str]:
    stop = {"the", "and", "for", "with", "from", "pack", "oz", "lb", "ct", "count", "size", "organic", "brand"}
    return {w for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if w not in stop}


def _state_applies(recall: dict[str, Any], user_state: str | None) -> bool:
    if not user_state or recall.get("is_nationwide"):
        return True
    states = json.loads(recall.get("affected_states_json") or "[]")
    return (not states) or ("ALL" in states) or (user_state.upper() in states)


def evaluate_item_against_recall(
    item: dict[str, Any],
    recall: dict[str, Any],
    user_state: str | None = None,
    allergen_watch: list[str] | None = None,
) -> dict[str, Any] | None:
    item_upc = normalize_gtin(item.get("upc_ean"))
    code_blob = f"{recall.get('code_info_raw') or ''} {recall.get('product_description') or ''}"
    digits_in_recall = re.findall(r"\b\d{12,13}\b", code_blob)
    normalized_recall_upcs = {normalize_gtin(d) for d in digits_in_recall}

    if item_upc and item_upc in normalized_recall_upcs:
        return {
            "verdict": "Stop — Do Not Buy",
            "confidence": "High",
            "reason": f"Exact UPC/EAN match ({item_upc}) inside active {recall['source']} notice.",
            "recall_id": recall["id"],
        }

    item_brand = (item.get("brand") or "").strip().lower()
    recall_brand = f"{recall.get('brand_or_firm') or ''} {recall.get('title') or ''}".lower()
    brand_hit = bool(item_brand and item_brand in recall_brand)

    item_tokens = _tokenize(f"{item.get('item_name') or ''} {item.get('keywords') or ''}")
    recall_tokens = _tokenize(f"{recall.get('title') or ''} {recall.get('product_description') or ''}")
    overlap = sorted(item_tokens & recall_tokens)

    same_category = (
        not item.get("category")
        or not recall.get("category")
        or item["category"].lower() == recall["category"].lower()
    )

    state_hit = _state_applies(recall, user_state)
    allergens = set(json.loads(recall.get("allergen_tags_json") or "[]"))
    watch_hit = sorted(allergens & {a.lower() for a in (allergen_watch or [])})

    if not same_category and not brand_hit:
        return None

    lot = (item.get("lot_or_model") or "").strip().lower()
    est = (item.get("est_number") or "").strip().lower()
    lot_hit = bool((lot and lot in code_blob.lower()) or (est and est in code_blob.lower()))

    if brand_hit and lot_hit and state_hit:
        return {
            "verdict": "Stop — Do Not Buy",
            "confidence": "High",
            "reason": f"Brand + lot/EST code match in affected region ({recall['source']}).",
            "recall_id": recall["id"],
        }

    if brand_hit and overlap and state_hit:
        extra = f" Flagged allergen: {', '.join(watch_hit)}." if watch_hit else ""
        return {
            "verdict": "Verify Lot / State",
            "confidence": "Verify",
            "reason": f"Brand + keyword match ({', '.join(overlap[:3])}); compare lot/date/model.{extra}",
            "recall_id": recall["id"],
        }

    if brand_hit and (not overlap or not state_hit):
        why = "outside selected state" if not state_hit else "different product variant/keywords"
        return {
            "verdict": "Likely Different Variant",
            "confidence": "Low",
            "reason": f"Brand has an active notice, but this item looks {why}.",
            "recall_id": recall["id"],
        }

    if same_category and len(overlap) >= 2 and state_hit:
        return {
            "verdict": "Verify Lot / State",
            "confidence": "Verify",
            "reason": f"Strong product keyword match ({', '.join(overlap[:3])}); verify brand and lot code.",
            "recall_id": recall["id"],
        }

    return None


def store_run_check(conn, payload: dict[str, Any]) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT * FROM recalls WHERE COALESCE(status, 'Ongoing') NOT IN ('Closed', 'Terminated')"
    ).fetchall()
    hits = []
    for r in rows:
        rec = dict(r)
        result = evaluate_item_against_recall(
            payload,
            rec,
            user_state=payload.get("state_code"),
            allergen_watch=payload.get("allergen_watch") or [],
        )
        if result:
            hits.append((result, rec))

    priority = {"Stop — Do Not Buy": 3, "Verify Lot / State": 2, "Likely Different Variant": 1}
    if not hits:
        return {
            "verdict": "No Active Match Found",
            "reason": "No matching active FDA, USDA FSIS, or CPSC notices in the current snapshot.",
            "safety_notice": "No active match is not a safety guarantee. Check official agency notices for newly announced recalls.",
            "matches": [],
        }

    hits.sort(key=lambda pair: priority.get(pair[0]["verdict"], 0), reverse=True)
    top_result, _ = hits[0]
    return {
        "verdict": top_result["verdict"],
        "confidence": top_result["confidence"],
        "reason": top_result["reason"],
        "safety_notice": "Informational only — verify directly against the official agency notice.",
        "matches": [
            {
                "recall_id": rec["id"],
                "source": rec["source"],
                "title": rec["title"],
                "severity": rec["severity"],
                "official_url": rec["official_url"],
                "no_receipt_needed": rec["no_receipt_needed"],
                "verdict": res["verdict"],
                "reason": res["reason"],
            }
            for res, rec in hits[:5]
        ],
    }


def scan_household_shelf(conn, household_id: int) -> int:
    hh = conn.execute("SELECT * FROM households WHERE id = ?", (household_id,)).fetchone()
    if not hh:
        return 0
    state_code = hh["state_code"]
    allergens = json.loads(hh["allergen_watch_json"] or "[]")
    items = [dict(r) for r in conn.execute("SELECT * FROM shelf_items WHERE household_id = ?", (household_id,)).fetchall()]
    recalls = [dict(r) for r in conn.execute("SELECT * FROM recalls WHERE COALESCE(status, 'Ongoing') NOT IN ('Closed', 'Terminated')").fetchall()]
    now = utc_now_iso()
    created = 0

    for item in items:
        for rec in recalls:
            res = evaluate_item_against_recall(item, rec, state_code, allergens)
            if not res or res["confidence"] == "Low":
                continue
            exists = conn.execute(
                "SELECT id FROM recall_matches WHERE shelf_item_id = ? AND recall_id = ?",
                (item["id"], rec["id"]),
            ).fetchone()
            if exists:
                continue
            no_resell = 1 if rec["source"] == "CPSC" else 0
            conn.execute(
                """
                INSERT INTO recall_matches
                    (shelf_item_id, recall_id, confidence, match_reason, matched_version_hash,
                     status, estimated_refund, no_resell_lock, matched_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'Action Needed', ?, ?, ?, ?)
                """,
                (
                    item["id"], rec["id"], res["confidence"], res["reason"],
                    rec["notice_version_hash"], rec["estimated_price_min"], no_resell, now, now,
                ),
            )
            created += 1
    conn.commit()
    return created
