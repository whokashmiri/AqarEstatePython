import asyncio
import random
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import nodriver as uc
from config import settings
from db import MongoStore

BASE_URL = "https://sa.aqar.fm"

DETAIL_SCRAPE_JS = r"""
(() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const text = (el) => clean(el ? el.innerText || el.textContent : '');
  const attr = (el, name) => el ? el.getAttribute(name) : null;
  const abs = (href) => href ? new URL(href, location.origin).href : null;
  const unique = (arr) => [...new Set(arr.filter(Boolean))];

  const h1 = text(document.querySelector('h1'));
  const breadcrumbs = [...document.querySelectorAll('ul.breadcrumb li a, ul.breadcrumb li')].map(text).filter(Boolean);
  const breadcrumb_flat = breadcrumbs.join(' > ');

  const imageUrls = unique([...document.querySelectorAll('[class*="listingImages"] img, img[src*="images.aqar.fm"]')]
    .map(img => img.currentSrc || img.src || attr(img, 'src')));

  const videoUrls = unique([...document.querySelectorAll('video')].map(v => v.currentSrc || v.src || attr(v, 'src')))
    .filter(src => src && !src.startsWith('blob:'));
  const has_blob_video = !![...document.querySelectorAll('video')].find(v => (v.currentSrc || v.src || '').startsWith('blob:'));

  let price = '';
  const priceNode = [...document.querySelectorAll('h3, p, span')].find(el => /\d[\d,]*\s*§/.test(el.innerText || ''));
  if (priceNode) price = text(priceNode);

  const exactLocationBadge = !![...document.querySelectorAll('span, div')].find(el => text(el) === 'موقع دقيق');

  let description = '';
  const descBlocks = [...document.querySelectorAll('.surface.border.p-4.rounded-md p, div.surface p')]
    .map(el => (el.innerText || '').trim())
    .filter(s => s.length > 40);
  if (descBlocks.length) description = descBlocks.sort((a, b) => b.length - a.length)[0].replace(/\s+\n/g, '\n').trim();

  const advertiser = document.querySelector('#advertisor');
  const advertiserText = text(advertiser);
  let office_name = '';
  let advertiser_name = '';
  if (advertiser) {
    const heads = [...advertiser.querySelectorAll('h2')].map(text).filter(Boolean);
    office_name = heads[0] || '';
    advertiser_name = heads[1] || heads[0] || '';
  }

  const phoneCandidates = unique((document.body.innerText.match(/(?:\+?966|0)?5\d{8}/g) || []));

  const featureGrid = {};
  [...document.querySelectorAll('.grid.surface.rounded-md.border.p-4 > div, .grid.surface.rounded-md.border.p-4 div.grid.grid-cols-2')].forEach(row => {
    const parts = [...row.children].map(text).filter(Boolean);
    if (parts.length >= 2) featureGrid[parts[0]] = parts.slice(1).join(' ');
  });

  const tabs = {};
  [...document.querySelectorAll('[class*="tabs-module"] [class*="item"]')].forEach(item => {
    const label = text(item.querySelector('[class*="label"]'));
    if (!label) return;
    const link = item.querySelector('a[href]');
    let value = link ? abs(attr(link, 'href')) : text(item).replace(label, '').replace('نسخ', '').trim();
    tabs[label] = value;
  });

  const ad_id = tabs['رقم الإعلان'] || (location.pathname.match(/\d{5,}/) || [])[0] || '';

  const leaflet = document.querySelector('.leaflet-container');
  const map_tiles = unique([...document.querySelectorAll('.leaflet-tile-pane img')].map(img => img.src));
  const map_marker_style = attr(document.querySelector('.leaflet-marker-icon'), 'style');

  const rega_license_url = tabs['رابط رخصة الإعلان'] || null;

  return {
    ad_id,
    url: location.href,
    title: h1,
    breadcrumbs,
    breadcrumb_flat,
    image_urls: imageUrls,
    video_urls: videoUrls,
    has_blob_video,
    price,
    exact_location_badge: exactLocationBadge,
    description,
    office_name,
    advertiser_name,
    advertiser_text: advertiserText,
    phone_candidates: phoneCandidates,
    features: featureGrid,
    info_tabs: tabs,
    rega_license_url,
    map: leaflet ? { tile_urls: map_tiles, marker_style: map_marker_style } : null,
    scraped_at: new Date().toISOString()
  };
})();
"""


# ---------------------------------------------------------------------------
# Human-like helpers
# ---------------------------------------------------------------------------

async def sleep_random(min_seconds: float, max_seconds: float) -> None:
    await asyncio.sleep(random.uniform(min_seconds, max_seconds))


async def sleep_micro() -> None:
    """Very short pause — simulates reaction time between actions (80–350 ms)."""
    await asyncio.sleep(random.uniform(0.08, 0.35))


async def sleep_read() -> None:
    """Simulates briefly reading content before interacting (0.4–1.2 s)."""
    await asyncio.sleep(random.uniform(0.4, 1.2))


async def js(tab: Any, script: str) -> Any:
    return await tab.evaluate(script, await_promise=True)


async def safe_select(tab: Any, selector: str, timeout: int = 10) -> Any:
    try:
        return await tab.select(selector, timeout=timeout)
    except Exception:
        return None


async def hover_element(tab: Any, element: Any) -> None:
    """Move the mouse over an element before clicking it."""
    try:
        await element.mouse_move()
        await sleep_micro()
    except Exception:
        pass


async def human_scroll(tab: Any, total_viewport_multiplier: float = 5.0) -> None:
    """
    Scroll down the page in irregular steps — like a person skimming content.
    Uses variable scroll increments and occasional short pauses.
    """
    vh_js = "window.innerHeight"
    try:
        raw_vh = await tab.evaluate(vh_js)
        vh = unwrap_js(raw_vh) or 600
    except Exception:
        vh = 600

    total_pixels = int(vh * total_viewport_multiplier)
    scrolled = 0

    while scrolled < total_pixels:
        # Irregular step: 30–90 % of viewport height
        step = int(vh * random.uniform(0.30, 0.90))
        await tab.evaluate(f"window.scrollBy(0, {step})")
        scrolled += step

        # Occasionally pause longer as if reading something interesting
        if random.random() < 0.20:
            await sleep_random(0.4, 1.1)
        else:
            await sleep_random(0.15, 0.45)

    # Small chance to scroll back up slightly — people do this
    if random.random() < 0.15:
        back = int(vh * random.uniform(0.1, 0.3))
        await tab.evaluate(f"window.scrollBy(0, -{back})")
        await sleep_micro()


async def login(browser: Any) -> Any:
    tab = await browser.get(settings.login_url)
    await asyncio.sleep(3)
    if settings.phone:
        phone_input = await safe_select(tab, 'input[inputmode="numeric"], input[placeholder="5xxxxxxxx"]', timeout=20)
        if phone_input:
            await hover_element(tab, phone_input)
            await sleep_micro()
            await phone_input.send_keys(settings.phone)
            await sleep_random(0.5, 1.3)
        submit = await safe_select(tab, 'button[type="submit"]', timeout=10)
        if submit:
            await hover_element(tab, submit)
            await sleep_read()
            await submit.click()
    print(f"Waiting {settings.login_wait_seconds}s for login/OTP completion...")
    await asyncio.sleep(settings.login_wait_seconds)
    return tab


# Set to False once we detect that the session is not logged in; after that,
# reveal_contact() is skipped for every ad instead of waiting on the login popup.
CONTACT_REVEAL_ENABLED: bool = True

# Detects the "not logged in" popup that appears after clicking اتصال:
# it shows a واتساب button but no phone number.
LOGIN_POPUP_CHECK_JS = r"""
(() => {
  const visible = (el) => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
  const wa = [...document.querySelectorAll('button')]
    .find(b => (b.innerText || '').trim() === 'واتساب' && visible(b));
  if (!wa) return { whatsapp: false, phone: false };
  const box = wa.closest('[role="dialog"], [aria-modal="true"]') || wa.parentElement?.parentElement || wa.parentElement;
  const phone = /(?:\+?966|0)?5\d{8}/.test((box && box.innerText) || '');
  return { whatsapp: true, phone };
})();
"""

CLOSE_POPUP_JS = r"""
(() => {
  const dlg = document.querySelector('[role="dialog"], [aria-modal="true"]');
  if (dlg) {
    const close = dlg.querySelector('button[aria-label*="close" i], button[aria-label*="إغلاق"], button[aria-label*="اغلاق"]');
    if (close) { close.click(); return true; }
  }
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
  return false;
})();
"""


async def close_popup(tab: Any) -> None:
    try:
        await tab.send(uc.cdp.input_.dispatch_key_event("keyDown", key="Escape", code="Escape", windows_virtual_key_code=27))
        await tab.send(uc.cdp.input_.dispatch_key_event("keyUp", key="Escape", code="Escape", windows_virtual_key_code=27))
    except Exception:
        pass
    try:
        await tab.evaluate(CLOSE_POPUP_JS)
    except Exception:
        pass
    await sleep_micro()


async def reveal_contact(tab: Any) -> None:
    """Click the contact button. If the session is not logged in (the popup only offers
    a واتساب button), close the popup and disable contact reveal for all later ads."""
    global CONTACT_REVEAL_ENABLED
    if not CONTACT_REVEAL_ENABLED:
        return
    try:
        button = await tab.find('اتصال', best_match=True, timeout=5)
        if not button:
            return
        await hover_element(tab, button)
        await sleep_micro()
        await button.click()

        # Poll briefly instead of a fixed long wait.
        for _ in range(8):
            await asyncio.sleep(0.25)
            state = unwrap_js(await tab.evaluate(LOGIN_POPUP_CHECK_JS)) or {}
            if isinstance(state, dict) and state.get("whatsapp"):
                if not state.get("phone"):
                    print("Not logged in (واتساب popup shown) — skipping contact reveal from now on.")
                    CONTACT_REVEAL_ENABLED = False
                    await close_popup(tab)
                return
        await sleep_random(0.3, 0.8)
    except Exception:
        pass


def unwrap_js(raw: Any) -> Any:
    """Recursively convert nodriver's typed value format to plain Python objects."""
    if isinstance(raw, list):
        if raw and isinstance(raw[0], (list, tuple)) and len(raw[0]) == 2 and isinstance(raw[0][0], str):
            return {k: unwrap_js(v) for k, v in raw}
        return [unwrap_js(item) for item in raw]
    if isinstance(raw, dict):
        t = raw.get("type")
        v = raw.get("value")
        if t == "number":    return v
        if t == "string":    return v
        if t == "boolean":   return v
        if t == "null":      return None
        if t == "undefined": return None
        if t == "array":
            return [unwrap_js(i) for i in (v if isinstance(v, list) else [])]
        if t == "object":
            if isinstance(v, list):
                return {k: unwrap_js(i) for k, i in v}
            if isinstance(v, dict):
                return {k: unwrap_js(i) for k, i in v.items()}
            return {}
        return {k: unwrap_js(i) for k, i in raw.items()}
    return raw


async def scrape_detail(browser: Any, url: str) -> Dict[str, Any]:
    tab = await browser.get(url, new_tab=True)

    # Initial load pause — variable so not all tabs look identical
    await sleep_random(settings.ad_delay_min, settings.ad_delay_max)

    # Scroll partway through the page before interacting (human reads listing)
    await human_scroll(tab, total_viewport_multiplier=random.uniform(2.5, 4.5))

    await reveal_contact(tab)
    await sleep_random(0.5, 1.5)

    data = {}
    tab_names = ["معلومات الإعلان", "معلومات إضافية", "تفاصيل الموقع"]

    # Shuffle tab order occasionally — real users don't always go left-to-right
    if random.random() < 0.35:
        random.shuffle(tab_names)

    for tab_name in tab_names:
        try:
            btn = await tab.find(tab_name, best_match=True, timeout=5)
            if btn:
                await hover_element(tab, btn)   # hover before clicking
                await sleep_micro()
                await btn.click()
                # Variable post-click wait — content may load at different speeds
                await sleep_random(0.9, 1.8)

            raw = await js(tab, DETAIL_SCRAPE_JS)
            part = unwrap_js(raw)

            if isinstance(part, dict):
                if not data:
                    data = part

                data.setdefault("info_tabs_clicked", {})
                data["info_tabs_clicked"][tab_name] = part.get("info_tabs", {})

        except Exception as e:
            print(f"Failed clicking tab {tab_name}: {e}")

        # Small inter-tab pause — not always the same
        await sleep_random(0.2, 0.6)

    if not isinstance(data, dict) or not data:
        print(f"scrape_detail failed for {url}")
        try:
            await tab.close()
        except Exception:
            pass
        return {"url": url, "error": "tab click scrape failed"}

    flat = {}
    for section, values in data.get("info_tabs_clicked", {}).items():
        if isinstance(values, dict):
            for k, v in values.items():
                flat[f"{section} - {k}"] = v

    data["info_tabs_flat_clicked"] = flat

    # Brief pause before closing — avoid closing tabs too quickly
    await sleep_micro()
    try:
        await tab.close()
    except Exception:
        pass

    return data


async def get_listing_urls(tab: Any, page_url: str) -> List[str]:
    await tab.get(page_url)
    await sleep_random(settings.page_delay_min, settings.page_delay_max)

    # Human-like scrolling through the listing page
    await human_scroll(tab, total_viewport_multiplier=random.uniform(4.0, 6.0))

    raw = await js(tab, r"""
(() => {
  const abs = href => { try { return href ? new URL(href, location.origin).href : null; } catch { return null; } };
  const container = document.querySelector('div[data-pending="false"].flex.flex-col.gap-2') || document.body;
  const anchors = [...container.querySelectorAll('a[href]')];
  const out = [];
  for (const a of anchors) {
    try {
      const href = a.getAttribute('href');
      if (!href) continue;
      let decoded; try { decoded = decodeURIComponent(href); } catch { decoded = href; }
      if (/\-\d{5,}$/.test(decoded)) { const full = abs(href); if (full) out.push(full); }
    } catch { continue; }
  }
  return { anchor_count: anchors.length, matched: out.length, sample: out.slice(0, 3), urls: [...new Set(out)] };
})();
""")

    data = unwrap_js(raw)

    if not isinstance(data, dict):
        print(f"Unexpected result after unwrap: {type(data).__name__}")
        return []

    print(f"Debug: anchors={data.get('anchor_count')} matched={data.get('matched')} sample={data.get('sample')}")

    urls = data.get("urls", [])
    cleaned: List[str] = [u for u in urls if isinstance(u, str) and u.startswith("http")]
    print(f"Found {len(cleaned)} ad URLs")
    return list(dict.fromkeys(cleaned))


def next_page_url(page: int) -> str:
    return re.sub(r'/\d+(?:\?.*)?$', f'/{page}', settings.start_url.rstrip('/'))


async def scrape_cycle(browser: Any, store: MongoStore) -> None:
    page_tab = await browser.get(settings.start_url)
    page_num = 1
    existing_streak = 0
    total_new = 0

    while True:
        page_url = next_page_url(page_num)
        print(f"Scanning page {page_num}: {page_url}")
        urls = await get_listing_urls(page_tab, page_url)
        if not urls:
            print("No ads found on page. Cycle complete.")
            break

        batch: List[str] = []
        for url in urls:
            id_match = re.search(r'-(\d{5,})(?:\?|#|$)', url)
            possible_id = id_match.group(1) if id_match else ''
            if possible_id and store.exists(possible_id):
                existing_streak += 1
                print(f"Existing ad {possible_id}; streak={existing_streak}")
                if existing_streak >= settings.stop_after_existing_streak:
                    print("Existing-ad streak reached. Cycle complete.")
                    return
                continue

            existing_streak = 0
            batch.append(url)
            if len(batch) >= max(1, settings.concurrent_ads):
                total_new += await scrape_batch(browser, store, batch)
                batch = []

        if batch:
            total_new += await scrape_batch(browser, store, batch)

        page_num += 1
        # Randomised inter-page delay — avoids a fixed cadence fingerprint
        await sleep_random(settings.page_delay_min, settings.page_delay_max)

    print(f"Cycle complete. New/updated ads processed: {total_new}")


async def scrape_batch(browser: Any, store: MongoStore, urls: List[str]) -> int:
    print(f"Scraping batch of {len(urls)} ads")
    results = await asyncio.gather(*(scrape_detail(browser, url) for url in urls), return_exceptions=True)
    saved = 0
    for result in results:
        if isinstance(result, Exception):
            print(f"Detail scrape failed: {result}")
            continue
        ad_id = result.get("ad_id")
        if not ad_id:
            print(f"Skipped ad without ad_id: {result.get('url')}")
            continue
        inserted = store.upsert_ad(result)
        saved += 1
        print(("Inserted" if inserted else "Updated") + f" ad {ad_id}")
    return saved


async def main() -> None:
    store = MongoStore()
    browser = await uc.start(headless=settings.headless)
    try:
        await login(browser)
        while True:
            await scrape_cycle(browser, store)
            seconds = max(0, settings.sleep_hours) * 3600
            print(f"Sleeping for {settings.sleep_hours} hours before next cycle...")
            await asyncio.sleep(seconds)
    finally:
        try:
            browser.stop()
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())