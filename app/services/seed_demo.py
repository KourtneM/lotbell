import json
from app.services.matcher import scan_household_shelf
from app.services.normalizer import compute_version_hash, utc_now_iso


def reset_demo_data(conn) -> dict:
    now = utc_now_iso()
    conn.execute("DELETE FROM households WHERE is_demo = 1")
    hh_id = conn.execute(
        """
        INSERT INTO households (name, state_code, allergen_watch_json, watched_retailers_json, is_demo, created_at)
        VALUES ('Demo Household', 'FL', ?, ?, 1, ?)
        """,
        (json.dumps(["peanut", "sesame"]), json.dumps(["Costco", "Target", "Amazon"]), now),
    ).lastrowid

    demo_recalls = [
        {
            "source": "FDA", "sub_category": "food", "external_id": "DEMO-FDA-001",
            "title": "Harbor Mill Creamy Almond & Oat Spread (16 oz)",
            "brand_or_firm": "Harbor Mill Foods",
            "product_description": "Harbor Mill Creamy Almond & Oat Spread, 16 oz jar, UPC 0012345678905, Lot HM2610A.",
            "category": "Food", "classification": "Class I", "severity": "High",
            "reason_summary": "Undeclared peanut residue; do not consume if peanut-allergic.",
            "code_info_raw": "Lot HM2610A, Best By 06/2027, UPC 0012345678905",
            "allergens": ["peanut", "tree_nut"], "pathogens": [],
            "remedy_type": "Refund", "price_min": 8.99, "no_receipt": 1,
            "url": "https://www.accessdata.fda.gov/scripts/ires/index.cfm",
        },
        {
            "source": "CPSC", "sub_category": "consumer", "external_id": "DEMO-CPSC-002",
            "title": "LittleOak Folding Travel Bassinet",
            "brand_or_firm": "LittleOak Baby Gear",
            "product_description": "LittleOak Folding Travel Bassinet model LO-22 sold nationwide.",
            "category": "Baby & Kids", "classification": None, "severity": "High",
            "reason_summary": "Side-rail latch may unlock unexpectedly, posing an infant fall hazard.",
            "code_info_raw": "Model LO-22, Serials 2025-0400 to 2026-0190",
            "allergens": [], "pathogens": [],
            "remedy_type": "Refund", "price_min": 149.00, "no_receipt": 1,
            "url": "https://www.cpsc.gov/Recalls",
        },
        {
            "source": "USDA_FSIS", "sub_category": "meat_poultry_egg", "external_id": "DEMO-USDA-003",
            "title": "Oakridge Ready-to-Eat Turkey Strips (9 oz)",
            "brand_or_firm": "Oakridge Provision Co.",
            "product_description": "9 oz pouches bearing EST. 44120, Best By 02/14/2027.",
            "category": "Food", "classification": "Class I", "severity": "High",
            "reason_summary": "Possible Listeria monocytogenes contamination.",
            "code_info_raw": "EST. 44120, Best By 02/14/2027",
            "allergens": [], "pathogens": ["Listeria monocytogenes"],
            "remedy_type": "Dispose", "price_min": None, "no_receipt": None,
            "url": "https://www.fsis.usda.gov/recalls-alerts",
        },
    ]

    for d in demo_recalls:
        v_hash = compute_version_hash({"id": d["external_id"], "code": d["code_info_raw"]})
        conn.execute(
            """
            INSERT OR IGNORE INTO recalls (
                source, sub_category, external_id, title, brand_or_firm, product_description,
                category, status, classification, severity, reason_summary, code_info_raw,
                allergen_tags_json, pathogen_tags_json, affected_states_json, is_nationwide,
                remedy_type, estimated_price_min, no_receipt_needed, agency_published_date,
                official_url, notice_version_hash, raw_json, retrieved_at, last_verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Ongoing', ?, ?, ?, ?, ?, ?, '["ALL"]', 1, ?, ?, ?, '2026-12-28', ?, ?, ?, ?, ?)
            """,
            (
                d["source"], d["sub_category"], d["external_id"], d["title"], d["brand_or_firm"],
                d["product_description"], d["category"], d["classification"], d["severity"],
                d["reason_summary"], d["code_info_raw"], json.dumps(d["allergens"]),
                json.dumps(d["pathogens"]), d["remedy_type"], d["price_min"], d["no_receipt"],
                d["url"], v_hash, json.dumps(d), now, now,
            ),
        )

    items = [
        ("Pantry", "Creamy Almond & Oat Spread", "Harbor Mill Foods", "Food", "012345678905", "HM2610A", None),
        ("Nursery", "Folding Travel Bassinet", "LittleOak Baby Gear", "Baby & Kids", None, "LO-22", None),
        ("Pantry", "Turkey Strips", "Oakridge Provision Co.", "Food", None, None, "EST. 44120"),
    ]
    for zone, name, brand, cat, upc, lot, est in items:
        conn.execute(
            """
            INSERT INTO shelf_items (household_id, zone, item_name, brand, category, upc_ean, lot_or_model, est_number, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (hh_id, zone, name, brand, cat, upc, lot, est, now),
        )
    conn.commit()
    matches_created = scan_household_shelf(conn, hh_id)
    return {"household_id": hh_id, "items_seeded": len(items), "matches_created": matches_created}
