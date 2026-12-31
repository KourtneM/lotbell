# lotbell Brand Kit Guide (Option 2 — Finalized)

## 1. Logo System & Lockups
- **Stacked (`svg/lotbell-stacked-*.svg`):** Splash screens, GitHub README, marketing hero.
- **Horizontal (`svg/lotbell-horizontal-*.svg`):** Desktop & mobile navigation headers (recommended height `28-36px`).
- **Icon-Only Square (`png/app-icons/`):** App Store (`1024x1024` opaque RGB PNG, zero transparency) & Google Play (`512x512` PNG + adaptive foreground/background layers).
- **Simplified Favicon (`svg/favicon.svg` + `png/favicons/`):** Bell & clapper only (no brackets or text) so contours stay legible at `16x16` and `32x32`. `favicon.svg` includes automatic light/dark switching via `prefers-color-scheme`.

## 2. WCAG 2.1 Color & Contrast Rules
| Token | Foreground | Background | Contrast | Usage Rule |
| :--- | :--- | :--- | :--- | :--- |
| Deep Spruce | `#184E43` | `#FFFFFF` | **9.50:1 (AAA)** | Primary brand, headings, buttons, `bell` wordmark |
| Deep Spruce | `#184E43` | `#F5F2EC` | **8.51:1 (AAA)** | Porcelain theme text, nav, primary controls |
| Brass Ochre (Display) | `#C88A2E` | `#FFFFFF` | **2.95:1** | Logo/wordmark (`lot`), brackets, decorative accents ONLY — never small body copy |
| Brass Ochre (Display) | `#C88A2E` | `#F5F2EC` | **2.64:1** | Logo/wordmark (`lot`), brackets, decorative accents ONLY |
| Accessible Brass (Text) | `#8E5B13` | `#FFFFFF` / `#F5F2EC` | **5.74:1 / 5.14:1 (AA)** | Small body text, pill labels, inline brass links on light backgrounds |
| Spruce Dark | `#3B8E7B` | `#141817` | **4.55:1 (AA)** | Dark-mode accent (`#F2EFE9` recommended for primary logo ink on dark) |
| Brass Dark | `#DCA046` | `#141817` | **7.81:1 (AAA)** | Dark-mode `lot`, brackets, clapper, highlight text |
| Brass Dark on Spruce | `#DCA046` | `#184E43` | **4.15:1 (AA Large/UI)** | App icon brackets & clapper on `#184E43` icon ground |
| Warm Bone | `#F2EFE9` | `#141817` | **15.60:1 (AAA)** | Dark-mode headings, body copy, dark-mode logo `bell` |

## 3. Clear Space & Minimum Sizes
- **Clear space:** Maintain at least `0.5x` the bell width on all sides.
- **Horizontal navbar minimum:** `112px` wide.
- **Stacked lockup minimum:** `88px` wide.
- **Use bell-only mark below `40px` square** (`favicon.svg`, `favicon-16x16.png`, `favicon-32x32.png`).

## 4. Store Upload Checklist
- **iOS App Store (`lotbell-appicon-spruce-1024.png`):** `1024x1024` RGB PNG, zero alpha channel, full-bleed corners (let iOS mask the squircle). Optional Dark Mode icon slot: `lotbell-appicon-iron-1024.png`.
- **Google Play Store (`play-store-icon-512-spruce.png`):** `512x512` PNG, plus Android Adaptive Icon layers (`android-adaptive-foreground-1024.png` + `android-adaptive-background-1024.png`).
