# Aqar Scraper - Authorized Browser Workflow

This project uses `nodriver` to open a normal browser session, log in with a phone number from `.env`, scan Aqar listing pages, open listing detail pages concurrently, and save scraped records to MongoDB.

It intentionally does **not** include Cloudflare/CAPTCHA bypass, stealth evasion, proxy rotation, or fake human mouse movement. Use it only where you have authorization and where your collection complies with the website terms and applicable law.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```env
AQAR_PHONE=5xxxxxxxx
MONGO_URI=mongodb://localhost:27017
MONGO_DB=aqar_scraper
MONGO_COLLECTION=ads
CONCURRENT_ADS=3
SLEEP_HOURS=24
STOP_AFTER_EXISTING_STREAK=10
HEADLESS=false
```

## Run

```bash
python scraper.py
```

The script:

1. Opens `https://sa.aqar.fm/login`.
2. Enters `AQAR_PHONE`.
3. Clicks the submit button.
4. Waits `LOGIN_WAIT_SECONDS` so you can complete OTP/login manually if required.
5. Opens listing pages starting from `START_URL`.
6. Opens up to `CONCURRENT_ADS` listing detail tabs at a time.
7. Scrapes:
   - ad ID
   - URL
   - flat breadcrumbs and breadcrumb array
   - title
   - image URLs
   - non-blob video URLs, plus `has_blob_video` when only blob video is visible
   - price and exact-location badge
   - description
   - advertiser/office name
   - phone candidates after clicking the visible contact button
   - features grid
   - all visible info-tab key/value rows
   - REG A license link when present
   - Leaflet tile URLs and marker style metadata
8. Saves records in MongoDB with a unique index on `ad_id`.
9. Stops a cycle when no ads are found, or when it sees `STOP_AFTER_EXISTING_STREAK` consecutive existing ads.
10. Sleeps for `SLEEP_HOURS`, then checks again for new ads.

## Notes

- Blob video URLs are browser-local object URLs and cannot normally be reused outside the page. The scraper records `has_blob_video=true` when a blob video is detected, and captures real video URLs only when the DOM exposes them.
- Website CSS classes can change. Most selectors are intentionally broad and text-based where possible.
- Keep request volumes conservative and respect access restrictions.
