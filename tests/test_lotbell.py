from app import create_app
from app.db import get_connection, init_db
from app.services.barcode import candidate_codes, lookup_barcode
from app.services.ingest import upsert_bundle
from app.services.matcher import store_run_check
from app.services.normalizer import extract_states, normalize_fda_item, parse_date


def test_parse_date_formats():
    assert parse_date("20261216") == "2026-12-16"
    assert parse_date("12/16/2026") == "2026-12-16"
    assert parse_date("not-a-date") is None


def test_ambiguous_state_codes_ignored_in_all_caps():
    states, nationwide = extract_states("SOLD IN STORES OR ONLINE IN FL AND TX")
    assert nationwide == 0
    assert "FL" in states and "TX" in states
    assert "IN" not in states and "OR" not in states


def test_barcode_leading_zero_candidates():
    assert candidate_codes("012345678905") == ["012345678905", "0012345678905"]
    assert candidate_codes("0012345678905") == ["0012345678905", "012345678905"]


def test_open_food_facts_status_zero_handled_as_miss(tmp_path):
    db_file = tmp_path / "t.db"
    init_db(db_file)

    class FakeResp:
        def __init__(self, code, data):
            self.status_code = code
            self._data = data
        def json(self):
            return self._data

    def fake_get(url, **kwargs):
        return FakeResp(200, {"status": 0})

    with get_connection(db_file) as conn:
        res = lookup_barcode(conn, "012345678905", http_get=fake_get)
        assert res["found"] is False
        cached = lookup_barcode(conn, "012345678905", http_get=fake_get)
        assert cached["cached"] is True


def test_expanded_recall_reopens_checked_safe_match(tmp_path):
    db_file = tmp_path / "t.db"
    init_db(db_file)
    raw_v1 = {
        "recall_number": "F-100-2026",
        "recalling_firm": "Harbor Mill",
        "product_description": "Oat Cookies 12 oz",
        "reason_for_recall": "Undeclared peanuts",
        "code_info": "Lot A1",
        "classification": "Class I",
        "report_date": "20261201",
        "distribution_pattern": "FL, GA",
    }
    raw_v2 = {**raw_v1, "code_info": "Lot A1, Lot A2 (expanded)"}

    with get_connection(db_file) as conn:
        assert upsert_bundle(conn, normalize_fda_item(raw_v1, "food")) == "new"
        rec = conn.execute("SELECT id, notice_version_hash FROM recalls").fetchone()
        hh = conn.execute("INSERT INTO households (name, created_at) VALUES ('Test', '2026-12-01')").lastrowid
        si = conn.execute(
            "INSERT INTO shelf_items (household_id, zone, item_name, created_at) VALUES (?, 'Pantry', 'Cookies', '2026-12-01')",
            (hh,),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO recall_matches
                (shelf_item_id, recall_id, confidence, match_reason, matched_version_hash, status, matched_at, updated_at)
            VALUES (?, ?, 'Verify', 'test', ?, 'Checked Safe', '2026-12-01', '2026-12-01')
            """,
            (si, rec["id"], rec["notice_version_hash"]),
        )
        conn.commit()
        assert upsert_bundle(conn, normalize_fda_item(raw_v2, "food")) == "updated"
        status = conn.execute("SELECT status FROM recall_matches").fetchone()["status"]
        events = conn.execute("SELECT COUNT(*) FROM resolution_events WHERE event_type='recall_expanded'").fetchone()[0]
        assert status == "Action Needed"
        assert events == 1


def test_store_run_verdict_distinction(tmp_path):
    db_file = tmp_path / "t.db"
    init_db(db_file)
    bundle = normalize_fda_item({
        "recall_number": "F-200-2026",
        "recalling_firm": "Sunny Valley",
        "product_description": "Sunny Valley Almond Milk 64 oz UPC 0011223344556",
        "reason_for_recall": "Undeclared sesame",
        "code_info": "UPC 0011223344556",
        "classification": "Class I",
        "distribution_pattern": "FL",
    }, "food")
    with get_connection(db_file) as conn:
        upsert_bundle(conn, bundle)
        conn.commit()
        assert store_run_check(conn, {"upc_ean": "011223344556", "item_name": "Milk", "state_code": "FL"})["verdict"] == "Stop — Do Not Buy"
        assert store_run_check(conn, {"brand": "Sunny Valley", "item_name": "Orange Juice", "category": "Food", "state_code": "CA"})["verdict"] == "Likely Different Variant"
        assert store_run_check(conn, {"brand": "Unrelated Brand", "item_name": "Pasta", "category": "Food"})["verdict"] == "No Active Match Found"


def test_health_and_home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOTBELL_DB_PATH", str(tmp_path / "app.db"))
    client = create_app().test_client()
    assert client.get("/").status_code == 200
    assert client.get("/privacy").status_code == 200
    assert client.get("/terms").status_code == 200
    h = client.get("/health").get_json()
    assert h["status"] == "ok"
    assert set(h["sources"].keys()) == {"FDA", "CPSC", "USDA_FSIS"}
