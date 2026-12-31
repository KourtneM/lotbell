import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from app.db import get_connection, init_db
from app.services.normalizer import (
    normalize_cpsc_item,
    normalize_fda_item,
    normalize_usda_item,
    utc_now_iso,
)

HEADERS = {"User-Agent": "lotbell/0.1 (household safety recall tracker)"}

RECALL_COLUMNS = [
    "source", "sub_category", "external_id", "event_group_id", "notice_type",
    "title", "brand_or_firm", "product_description", "category", "status",
    "classification", "severity", "reason_summary", "code_info_raw",
    "extracted_codes_json", "pathogen_tags_json", "allergen_tags_json",
    "illness_count", "hospitalization_count", "injury_summary",
    "distribution_raw", "affected_states_json", "is_nationwide",
    "remedy_type", "remedy_summary", "estimated_price_min",
    "estimated_price_max", "no_receipt_needed", "agency_initiated_date",
    "agency_published_date", "agency_updated_date", "official_url",
    "notice_version_hash", "raw_json", "retrieved_at", "last_verified_at",
]


def upsert_bundle(conn, bundle: dict[str, Any]) -> str:
    rec = bundle["recall"]
    now = utc_now_iso()
    existing = conn.execute(
        "SELECT id, notice_version_hash FROM recalls WHERE source = ? AND external_id = ?",
        (rec["source"], rec["external_id"]),
    ).fetchone()

    if existing is None:
        cols = ", ".join(RECALL_COLUMNS)
        placeholders = ", ".join("?" for _ in RECALL_COLUMNS)
        recall_id = conn.execute(
            f"INSERT INTO recalls ({cols}) VALUES ({placeholders})",
            tuple(rec[c] for c in RECALL_COLUMNS),
        ).lastrowid
        outcome = "new"
    elif existing["notice_version_hash"] != rec["notice_version_hash"]:
        recall_id = existing["id"]
        update_cols = [c for c in RECALL_COLUMNS if c not in ("source", "external_id", "retrieved_at")]
        assignments = ", ".join(f"{c} = ?" for c in update_cols)
        conn.execute(
            f"UPDATE recalls SET {assignments} WHERE id = ?",
            tuple(rec[c] for c in update_cols) + (recall_id,),
        )
        stale = conn.execute(
            """
            SELECT id FROM recall_matches
            WHERE recall_id = ? AND status = 'Checked Safe' AND matched_version_hash != ?
            """,
            (recall_id, rec["notice_version_hash"]),
        ).fetchall()
        for row in stale:
            conn.execute(
                "UPDATE recall_matches SET status = 'Action Needed', matched_version_hash = ?, updated_at = ? WHERE id = ?",
                (rec["notice_version_hash"], now, row["id"]),
            )
            conn.execute(
                "INSERT INTO resolution_events (match_id, event_type, note, created_at) VALUES (?, 'recall_expanded', ?, ?)",
                (row["id"], "Recall notice expanded or amended; re-check unit lot/date.", now),
            )
        conn.execute("DELETE FROM recall_images WHERE recall_id = ?", (recall_id,))
        conn.execute("DELETE FROM recall_retailers WHERE recall_id = ?", (recall_id,))
        outcome = "updated"
    else:
        conn.execute("UPDATE recalls SET last_verified_at = ? WHERE id = ?", (now, existing["id"]))
        return "unchanged"

    for img in bundle["images"]:
        conn.execute(
            "INSERT INTO recall_images (recall_id, image_url, caption, is_primary, source_note) VALUES (?, ?, ?, ?, ?)",
            (recall_id, img["image_url"], img["caption"], img["is_primary"], img["source_note"]),
        )
    for ret in bundle["retailers"]:
        conn.execute(
            "INSERT INTO recall_retailers (recall_id, retailer_name, raw_detail) VALUES (?, ?, ?)",
            (recall_id, ret["retailer_name"], ret["raw_detail"]),
        )
    return outcome


def _record_sync(source: str, started_at: str, fetched: int, new: int, updated: int, status: str, err: str | None) -> dict[str, Any]:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO sync_logs
                (source, started_at, finished_at, records_fetched, records_new, records_updated, status, error_summary)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (source, started_at, utc_now_iso(), fetched, new, updated, status, err),
        )
        conn.commit()
    return {"source": source, "fetched": fetched, "new": new, "updated": updated, "status": status, "error": err}


def sync_openfda(limit_per_type: int = 25, timeout: int = 20) -> dict[str, Any]:
    started_at = utc_now_iso()
    api_key = os.getenv("OPENFDA_API_KEY")
    fetched = new = updated = 0
    errors: list[str] = []

    with get_connection() as conn:
        for sub in ("food", "drug", "device"):
            params: dict[str, Any] = {"sort": "report_date:desc", "limit": limit_per_type}
            if api_key:
                params["api_key"] = api_key
            try:
                resp = requests.get(f"https://api.fda.gov/{sub}/enforcement.json", params=params, headers=HEADERS, timeout=timeout)
                if resp.status_code == 404:
                    continue
                resp.raise_for_status()
                for raw in resp.json().get("results", []):
                    bundle = normalize_fda_item(raw, sub)
                    if not bundle["recall"]["external_id"]:
                        continue
                    fetched += 1
                    res = upsert_bundle(conn, bundle)
                    new += int(res == "new")
                    updated += int(res == "updated")
            except Exception as exc:
                errors.append(f"{sub}:{type(exc).__name__}")
        conn.commit()

    status = "ok" if not errors else ("partial" if fetched > 0 else "error")
    return _record_sync("FDA", started_at, fetched, new, updated, status, "; ".join(errors) or None)


def sync_cpsc(days_back: int = 90, limit: int = 40, timeout: int = 20) -> dict[str, Any]:
    started_at = utc_now_iso()
    start_date = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%d")
    fetched = new = updated = 0
    try:
        resp = requests.get(
            "https://www.saferproducts.gov/RestWebServices/Recall",
            params={"format": "json", "LastPublishDateStart": start_date},
            headers=HEADERS,
            timeout=timeout,
        )
        resp.raise_for_status()
        items = resp.json()[:limit]
        with get_connection() as conn:
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                bundle = normalize_cpsc_item(raw)
                if not bundle["recall"]["external_id"]:
                    continue
                fetched += 1
                res = upsert_bundle(conn, bundle)
                new += int(res == "new")
                updated += int(res == "updated")
            conn.commit()
        return _record_sync("CPSC", started_at, fetched, new, updated, "ok", None)
    except Exception as exc:
        return _record_sync("CPSC", started_at, fetched, new, updated, "error", type(exc).__name__)


def sync_usda_fsis(limit: int = 40, timeout: int = 20) -> dict[str, Any]:
    started_at = utc_now_iso()
    fetched = new = updated = 0
    try:
        resp = requests.get("https://www.fsis.usda.gov/fsis/api/recall/v/1", headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        items = resp.json()[:limit]
        with get_connection() as conn:
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                bundle = normalize_usda_item(raw)
                fetched += 1
                res = upsert_bundle(conn, bundle)
                new += int(res == "new")
                updated += int(res == "updated")
            conn.commit()
        return _record_sync("USDA_FSIS", started_at, fetched, new, updated, "ok", None)
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "HTTP"
        return _record_sync("USDA_FSIS", started_at, fetched, new, updated, "error", f"HTTP_{code}")
    except Exception as exc:
        return _record_sync("USDA_FSIS", started_at, fetched, new, updated, "error", type(exc).__name__)


def sync_all(quick: bool = False) -> list[dict[str, Any]]:
    init_db()
    if quick:
        return [
            sync_openfda(limit_per_type=12, timeout=8),
            sync_cpsc(days_back=90, limit=25, timeout=8),
            sync_usda_fsis(limit=25, timeout=8),
        ]
    return [sync_openfda(), sync_cpsc(), sync_usda_fsis()]


if __name__ == "__main__":
    for r in sync_all():
        print(f"{r['source']:<10} status={r['status']:<7} fetched={r['fetched']} new={r['new']} updated={r['updated']} err={r['error'] or '-'}")
