import os
import json
from datetime import datetime, timezone
from flask import Blueprint, jsonify, request

from app.db import get_connection
from app.services.barcode import lookup_barcode
from app.services.ingest import sync_all
from app.services.matcher import scan_household_shelf, store_run_check
from app.services.normalizer import utc_now_iso
from app.services.seed_demo import reset_demo_data

api_bp = Blueprint("api", __name__, url_prefix="/api")

ALLOWED_STATUSES = {
    "Action Needed", "Checked Safe", "Proof Saved",
    "Claim Pending", "Refunded", "Disposed", "False Positive",
}
SYNC_COOLDOWN_SECONDS = 180


def _clean_recall(row) -> dict:
    item = dict(row)
    for k in ("extracted_codes_json", "pathogen_tags_json", "allergen_tags_json", "affected_states_json"):
        try:
            item[k.removesuffix("_json")] = json.loads(item.pop(k) or "[]")
        except json.JSONDecodeError:
            item[k.removesuffix("_json")] = []
    item.pop("raw_json", None)
    return item


@api_bp.get("/recalls")
def list_recalls():
    source = request.args.get("source")
    severity = request.args.get("severity")
    no_receipt = request.args.get("no_receipt")
    q = (request.args.get("q") or "").strip()
    try:
        limit = max(1, min(int(request.args.get("limit", 30)), 100))
    except ValueError:
        limit = 30

    clauses, params = [], []
    if source:
        clauses.append("source = ?")
        params.append(source.upper())
    if severity:
        clauses.append("severity = ?")
        params.append(severity.title())
    if no_receipt == "1":
        clauses.append("no_receipt_needed = 1")
    if q:
        like = f"%{q}%"
        clauses.append("(title LIKE ? OR brand_or_firm LIKE ? OR product_description LIKE ?)")
        params.extend([like, like, like])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM recalls {where} ORDER BY COALESCE(agency_published_date, retrieved_at) DESC, id DESC LIMIT ?",
            tuple(params),
        ).fetchall()

    return jsonify({
        "count": len(rows),
        "recalls": [_clean_recall(r) for r in rows],
        "disclaimer": "Informational only; not medical advice. No active match is not a safety guarantee.",
        "attributions": {
            "openFDA": "Data provided by the U.S. Food and Drug Administration (https://open.fda.gov)",
            "CPSC": "U.S. Consumer Product Safety Commission (https://www.cpsc.gov)",
            "USDA_FSIS": "USDA Food Safety and Inspection Service (https://www.fsis.usda.gov)",
            "OpenFoodFacts": "Barcode food data from Open Food Facts (ODbL)",
        },
    })


@api_bp.get("/barcode/<upc>")
def get_barcode(upc: str):
    with get_connection() as conn:
        return jsonify(lookup_barcode(conn, upc))


@api_bp.post("/store-run/check")
def check_store_run():
    payload = request.get_json(silent=True) or {}
    with get_connection() as conn:
        return jsonify(store_run_check(conn, payload))


@api_bp.get("/households/<int:household_id>/shelf")
def get_shelf(household_id: int):
    with get_connection() as conn:
        items = [dict(r) for r in conn.execute(
            "SELECT * FROM shelf_items WHERE household_id = ? ORDER BY id DESC", (household_id,)
        ).fetchall()]
    return jsonify({"household_id": household_id, "items": items})


@api_bp.post("/households/<int:household_id>/shelf")
def add_shelf_item(household_id: int):
    data = request.get_json(silent=True) or {}
    item_name = (data.get("item_name") or "").strip()
    zone = data.get("zone") or "Pantry"
    if not item_name or zone not in {"Pantry", "Medicine Cabinet", "Nursery", "Pets", "Garage"}:
        return jsonify({"error": "Valid item_name and zone are required."}), 400
    with get_connection() as conn:
        exists = conn.execute("SELECT id FROM households WHERE id = ?", (household_id,)).fetchone()
        if not exists:
            return jsonify({"error": "Household not found."}), 404
        item_id = conn.execute(
            """
            INSERT INTO shelf_items (household_id, zone, item_name, brand, category, upc_ean, lot_or_model, est_number, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (household_id, zone, item_name, data.get("brand"), data.get("category"),
             data.get("upc_ean"), data.get("lot_or_model"), data.get("est_number"), utc_now_iso()),
        ).lastrowid
        conn.commit()
        new_matches = scan_household_shelf(conn, household_id)
    return jsonify({"id": item_id, "new_matches": new_matches}), 201


@api_bp.get("/households/<int:household_id>/matches")
def get_matches(household_id: int):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*, s.item_name, s.zone, r.title, r.source, r.severity,
                   r.official_url, r.remedy_type, r.no_receipt_needed
            FROM recall_matches m
            JOIN shelf_items s ON s.id = m.shelf_item_id
            JOIN recalls r ON r.id = m.recall_id
            WHERE s.household_id = ?
            ORDER BY m.updated_at DESC
            """,
            (household_id,),
        ).fetchall()
    return jsonify({"matches": [dict(r) for r in rows]})


@api_bp.patch("/matches/<int:match_id>/status")
def update_match_status(match_id: int):
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in ALLOWED_STATUSES:
        return jsonify({"error": "Invalid status value."}), 400
    now = utc_now_iso()
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM recall_matches WHERE id = ?", (match_id,)).fetchone()
        if not row:
            return jsonify({"error": "Match not found."}), 404
        conn.execute(
            "UPDATE recall_matches SET status = ?, updated_at = ?, claim_confirmation = COALESCE(?, claim_confirmation) WHERE id = ?",
            (new_status, now, data.get("claim_confirmation"), match_id),
        )
        conn.execute(
            "INSERT INTO resolution_events (match_id, event_type, note, created_at) VALUES (?, 'status_change', ?, ?)",
            (match_id, data.get("note") or f"Updated to {new_status}", now),
        )
        conn.commit()
    return jsonify({"match_id": match_id, "status": new_status, "updated_at": now})


@api_bp.post("/demo/reset")
def demo_reset():
    with get_connection() as conn:
        return jsonify(reset_demo_data(conn))


@api_bp.post("/sync")
def sync_live_now():
    """Rate-limited browser sync; supports X-Sync-Secret header for scheduled cron jobs."""
    expected_secret = (os.getenv("SYNC_SECRET") or "").strip()
    provided_secret = (request.headers.get("X-Sync-Secret") or "").strip()
    bypass_cooldown = bool(expected_secret and provided_secret == expected_secret)

    if not bypass_cooldown:
        with get_connection() as conn:
            last = conn.execute("SELECT finished_at FROM sync_logs ORDER BY id DESC LIMIT 1").fetchone()
            if last and last["finished_at"]:
                try:
                    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(last["finished_at"])).total_seconds()
                    if elapsed < SYNC_COOLDOWN_SECONDS:
                        wait_s = int(SYNC_COOLDOWN_SECONDS - elapsed)
                        return jsonify({"status": "cooldown", "retry_after_seconds": wait_s, "results": []})
                except ValueError:
                    pass
    results = sync_all(quick=True)
    with get_connection() as conn:
        demo_hh = conn.execute("SELECT id FROM households WHERE is_demo = 1 ORDER BY id DESC LIMIT 1").fetchone()
        if demo_hh:
            scan_household_shelf(conn, demo_hh["id"])
    return jsonify({"status": "synced", "results": results})
