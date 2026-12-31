CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT UNIQUE NOT NULL,
    display_name    TEXT NOT NULL,
    password_hash   TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS households (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    name                    TEXT NOT NULL,
    state_code              TEXT,
    allergen_watch_json     TEXT DEFAULT '[]',
    watched_retailers_json  TEXT DEFAULT '[]',
    is_demo                 INTEGER DEFAULT 0,
    created_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS household_members (
    household_id    INTEGER NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('Owner', 'Member', 'Viewer')),
    joined_at       TEXT NOT NULL,
    PRIMARY KEY (household_id, user_id)
);

CREATE TABLE IF NOT EXISTS recalls (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    source                  TEXT NOT NULL CHECK (source IN ('FDA', 'USDA_FSIS', 'CPSC', 'NHTSA')),
    sub_category            TEXT,
    external_id             TEXT NOT NULL,
    event_group_id          TEXT,
    notice_type             TEXT DEFAULT 'Recall',
    title                   TEXT NOT NULL,
    brand_or_firm           TEXT,
    product_description     TEXT,
    category                TEXT,
    status                  TEXT,
    classification          TEXT,
    severity                TEXT NOT NULL CHECK (severity IN ('High', 'Medium', 'Low')),
    reason_summary          TEXT,
    code_info_raw           TEXT,
    extracted_codes_json    TEXT DEFAULT '[]',
    pathogen_tags_json      TEXT DEFAULT '[]',
    allergen_tags_json      TEXT DEFAULT '[]',
    illness_count           INTEGER,
    hospitalization_count   INTEGER,
    injury_summary          TEXT,
    distribution_raw        TEXT,
    affected_states_json    TEXT DEFAULT '[]',
    is_nationwide           INTEGER DEFAULT 0,
    remedy_type             TEXT,
    remedy_summary          TEXT,
    estimated_price_min     REAL,
    estimated_price_max     REAL,
    no_receipt_needed       INTEGER,
    agency_initiated_date   TEXT,
    agency_published_date   TEXT,
    agency_updated_date     TEXT,
    official_url            TEXT NOT NULL,
    notice_version_hash     TEXT NOT NULL,
    raw_json                TEXT NOT NULL,
    retrieved_at            TEXT NOT NULL,
    last_verified_at        TEXT NOT NULL,
    UNIQUE(source, external_id)
);

CREATE INDEX IF NOT EXISTS idx_recalls_source_date ON recalls (source, agency_published_date DESC);
CREATE INDEX IF NOT EXISTS idx_recalls_severity ON recalls (severity);
CREATE INDEX IF NOT EXISTS idx_recalls_event_group ON recalls (event_group_id);

CREATE TABLE IF NOT EXISTS recall_images (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    recall_id   INTEGER NOT NULL REFERENCES recalls(id) ON DELETE CASCADE,
    image_url   TEXT NOT NULL,
    caption     TEXT,
    is_primary  INTEGER DEFAULT 0,
    source_note TEXT
);

CREATE TABLE IF NOT EXISTS recall_retailers (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    recall_id       INTEGER NOT NULL REFERENCES recalls(id) ON DELETE CASCADE,
    retailer_name   TEXT NOT NULL,
    raw_detail      TEXT
);

CREATE TABLE IF NOT EXISTS outbreaks (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    source                  TEXT NOT NULL CHECK (source IN ('FDA_CORE', 'CDC')),
    external_id             TEXT NOT NULL,
    title                   TEXT NOT NULL,
    status                  TEXT,
    pathogen                TEXT,
    suspected_food          TEXT,
    total_cases             INTEGER,
    hospitalization_count   INTEGER,
    death_count             INTEGER,
    states_affected_json    TEXT DEFAULT '[]',
    linked_recall_id        INTEGER REFERENCES recalls(id) ON DELETE SET NULL,
    last_update_date        TEXT,
    official_url            TEXT NOT NULL,
    UNIQUE(source, external_id)
);

CREATE TABLE IF NOT EXISTS shelf_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    household_id    INTEGER NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    zone            TEXT NOT NULL CHECK (zone IN ('Pantry', 'Medicine Cabinet', 'Nursery', 'Pets', 'Garage')),
    item_name       TEXT NOT NULL,
    brand           TEXT,
    category        TEXT,
    upc_ean         TEXT,
    lot_or_model    TEXT,
    est_number      TEXT,
    best_by_date    TEXT,
    keywords        TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS barcode_cache (
    upc_ean         TEXT PRIMARY KEY,
    product_name    TEXT,
    brand           TEXT,
    category        TEXT,
    image_url       TEXT,
    lookup_source   TEXT,
    found           INTEGER NOT NULL,
    fetched_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recall_matches (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    shelf_item_id        INTEGER NOT NULL REFERENCES shelf_items(id) ON DELETE CASCADE,
    recall_id            INTEGER NOT NULL REFERENCES recalls(id) ON DELETE CASCADE,
    confidence           TEXT NOT NULL CHECK (confidence IN ('High', 'Verify', 'Low')),
    match_reason         TEXT NOT NULL,
    matched_version_hash TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'Action Needed' CHECK (
        status IN (
            'Action Needed', 'Checked Safe', 'Proof Saved',
            'Claim Pending', 'Refunded', 'Disposed', 'False Positive'
        )
    ),
    estimated_refund     REAL,
    claim_confirmation   TEXT,
    no_resell_lock       INTEGER DEFAULT 0,
    matched_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    UNIQUE(shelf_item_id, recall_id)
);

CREATE TABLE IF NOT EXISTS resolution_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id            INTEGER NOT NULL REFERENCES recall_matches(id) ON DELETE CASCADE,
    event_type          TEXT NOT NULL,
    note                TEXT,
    proof_object_key    TEXT,
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source          TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    records_fetched INTEGER DEFAULT 0,
    records_new     INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    status          TEXT NOT NULL,
    error_summary   TEXT
);
