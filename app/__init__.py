from flask import Flask, jsonify, render_template, send_from_directory

from app.db import get_connection, init_db
from app.routes_api import api_bp
from app.services.seed_demo import reset_demo_data


def create_app() -> Flask:
    app = Flask(__name__)
    init_db()

    # Auto-seed Demo Household on boot so local runs and fresh Render deploys work immediately
    with get_connection() as conn:
        if conn.execute("SELECT COUNT(*) FROM households").fetchone()[0] == 0:
            reset_demo_data(conn)

    app.register_blueprint(api_bp)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/privacy")
    def privacy():
        return render_template("legal.html", page="privacy")

    @app.get("/terms")
    def terms():
        return render_template("legal.html", page="terms")

    @app.get("/manifest.webmanifest")
    def manifest():
        return send_from_directory(
            app.static_folder, "manifest.webmanifest", mimetype="application/manifest+json"
        )

    @app.get("/sw.js")
    def service_worker():
        return send_from_directory(
            app.static_folder, "sw.js", mimetype="application/javascript"
        )

    @app.get("/api/demo/household")
    def demo_household():
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id, name, state_code FROM households WHERE is_demo = 1 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                seeded = reset_demo_data(conn)
                row = conn.execute(
                    "SELECT id, name, state_code FROM households WHERE id = ?",
                    (seeded["household_id"],),
                ).fetchone()
        return jsonify({"household_id": row["id"], "name": row["name"], "state_code": row["state_code"]})

    @app.get("/health")
    def health():
        with get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0]
            sources = {}
            for src in ("FDA", "CPSC", "USDA_FSIS"):
                row = conn.execute(
                    "SELECT status, finished_at, records_fetched, records_new, records_updated, error_summary "
                    "FROM sync_logs WHERE source = ? ORDER BY id DESC LIMIT 1",
                    (src,),
                ).fetchone()
                sources[src] = dict(row) if row else {"status": "never", "finished_at": None}
        return jsonify({"status": "ok", "total_recalls": total, "sources": sources})

    return app
