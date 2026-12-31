# lotbell

![lotbell logo](app/static/brand/lotbell-horizontal-light.svg)

Calm, unified U.S. household recall protection across **openFDA** (food, drugs, devices), **CPSC** (nursery, toys, home goods), and **USDA FSIS** (meat, poultry, eggs).

> **Safety Notice:** lotbell aggregates public U.S. federal recall notices for informational use only. It is not medical advice, and "no active match" is not a safety guarantee. Always verify directly against official agency notices.

## Features
- **Zero-Login Demo Household** with instant **Reset Demo Data** button
- **My Shelf** organized by zone (Pantry, Medicine Cabinet, Nursery, Pets, Garage) with UPC/EAN lookup cache
- **Live Recall Feed** with source/severity/No-Receipt filters, pathogen & allergen tags
- **Store-Run Mode** 4-verdict pre-checkout cards (`Stop`, `Verify Lot / State`, `Likely Different Variant`, `No Active Match Found`)
- **Kitchen Porcelain & Iron Cast** Light/Dark theme with WCAG-audited tokens
- **Expansion Re-Alerts** powered by SHA-256 `notice_version_hash`

## Key Engineering Decisions
1. **SHA-256 `notice_version_hash`:** Automatically re-opens previously cleared `Checked Safe` matches whenever an agency expands or amends a recall notice.
2. **Idempotent multi-agency sync:** `UNIQUE(source, external_id)` prevents duplicates; safe cooldown-protected `POST /api/sync` lets visitors refresh live recalls safely from the UI.
3. **UPC-A ↔ EAN-13 retry & negative caching:** Handles Open Food Facts HTTP 200 `status: 0` misses and caches misses to protect free quotas.
4. **Privacy-by-default uploads (`app/services/storage.py`):** Validates image formats, transposes orientation before stripping EXIF/GPS metadata, and supports Cloudflare R2 private presigned URLs in production.

## Deploy on Render (No Local Setup Needed)
- **Language:** Python 3 (`.python-version` pins `3.12`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn wsgi:app --workers 1 --timeout 90`

## Data Attributions
- **openFDA:** Data provided by the U.S. Food and Drug Administration (https://open.fda.gov) — CC0 1.0
- **CPSC:** U.S. Consumer Product Safety Commission (https://www.cpsc.gov)
- **USDA FSIS:** Food Safety and Inspection Service (https://www.fsis.usda.gov)
- **Open Food Facts:** Product barcode metadata licensed under ODbL
