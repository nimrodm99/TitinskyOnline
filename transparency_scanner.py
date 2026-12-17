"""Turbo-mode Food Transparency (חוק המזון) price scanner for Israeli supermarkets.

Fetches official PriceFull XML/GZ feeds for Shufersal, Victory, Rami Levy,
Carrefour, and Hatzi Hinam, caches them locally per day under cache/, matches a
shopping list in seconds without opening a browser, and writes comparison JSON.
"""

from __future__ import annotations

import argparse
import gzip
import http.cookiejar
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

WORKSPACE_ROOT = Path(__file__).resolve().parent
CACHE_ROOT = WORKSPACE_ROOT / "cache"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TitinskyOnline/1.0"
DEFAULT_DELIVERY_FEE = 35.90


def fetch_bytes(url: str, opener: urllib.request.OpenerDirector | None = None, timeout: int = 25) -> bytes:
    """Download raw bytes from a URL."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if opener is not None:
        with opener.open(req, timeout=timeout) as resp:
            return resp.read()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_price_xml(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Parse an Israeli Food Transparency PriceFull XML payload into item dicts."""
    if xml_bytes[:2] == b"\x1f\x8b":
        xml_bytes = gzip.decompress(xml_bytes)

    root = ET.fromstring(xml_bytes)
    items: list[dict[str, Any]] = []
    for node in root.findall(".//Item"):
        name = (node.findtext("ItemName") or node.findtext("ItemNm") or "").strip()
        if not name:
            continue
        code = (node.findtext("ItemCode") or "").strip()
        price_raw = (node.findtext("ItemPrice") or "").strip()
        unit_qty = (node.findtext("Quantity") or "").strip()
        unit_measure = (node.findtext("UnitOfMeasure") or "").strip()
        manufacturer = (node.findtext("ManufacturerName") or "").strip()
        try:
            price = float(price_raw)
        except ValueError:
            continue
        items.append(
            {
                "code": code,
                "name": name,
                "manufacturer": manufacturer,
                "unit_qty": unit_qty,
                "unit_measure": unit_measure,
                "price": price,
            }
        )
    return items


def fetch_shufersal() -> list[dict[str, Any]]:
    """Fetch Shufersal PriceFull XML from prices.shufersal.co.il."""
    index_html = fetch_bytes("https://prices.shufersal.co.il/FileObject/UpdateCategory?catID=2&storeId=413").decode(
        "utf-8", errors="ignore"
    )
    match = re.search(r'href="(https?://[^"]*PriceFull[^"]*\.gz[^"]*)"', index_html, flags=re.IGNORECASE)
    if not match:
        index_html = fetch_bytes("https://prices.shufersal.co.il/").decode("utf-8", errors="ignore")
        match = re.search(r'href="(https?://[^"]*PriceFull[^"]*\.gz[^"]*)"', index_html, flags=re.IGNORECASE)
    if not match:
        raise RuntimeError("No Shufersal PriceFull link found")
    url = match.group(1).replace("&amp;", "&")
    return parse_price_xml(fetch_bytes(url, timeout=45))


def fetch_cerberus(
    username: str,
    password: str = "",
    base_url: str = "https://url.publishedprices.co.il",
) -> list[dict[str, Any]]:
    """Fetch PriceFull XML from Cerberus PublishedPrices portal."""
    cj = http.cookiejar.CookieJar()
    ctx = ssl._create_unverified_context()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cj),
        urllib.request.HTTPSHandler(context=ctx),
    )
    login_page = opener.open(
        urllib.request.Request(f"{base_url}/login", headers={"User-Agent": USER_AGENT}),
        timeout=25,
    ).read().decode("utf-8", errors="ignore")
    csrf_m = re.search(r'name="csrftoken"[^>]*content="([^"]+)"', login_page, flags=re.IGNORECASE)
    tok = csrf_m.group(1) if csrf_m else ""

    login_data = urllib.parse.urlencode(
        {"r": "", "username": username, "password": password, "csrftoken": tok}
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/login/user",
        data=login_data,
        headers={"User-Agent": USER_AGENT, "Referer": f"{base_url}/login"},
    )
    file_page = opener.open(req, timeout=25).read().decode("utf-8", errors="ignore")
    csrf_m2 = re.search(r'name="csrftoken"[^>]*content="([^"]+)"', file_page, flags=re.IGNORECASE)
    tok2 = csrf_m2.group(1) if csrf_m2 else tok

    dir_data = urllib.parse.urlencode(
        {"csrftoken": tok2, "iDisplayLength": "100", "sSearch": "PriceFull"}
    ).encode("utf-8")
    dir_req = urllib.request.Request(
        f"{base_url}/file/json/dir",
        data=dir_data,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": f"{base_url}/file",
            "X-CSRFToken": tok2,
        },
    )
    listing = opener.open(dir_req, timeout=25).read().decode("utf-8", errors="ignore")
    entries = json.loads(listing).get("aaData", [])
    price_files = [
        e.get("fname", "")
        for e in entries
        if "PriceFull" in e.get("fname", "") and e.get("fname", "").endswith(".gz")
    ]
    if not price_files:
        raise RuntimeError(f"No PriceFull files found for {username}")
    target = sorted(price_files)[-1]
    dl_url = f"{base_url}/file/d/{urllib.parse.quote(target)}"
    return parse_price_xml(fetch_bytes(dl_url, opener=opener, timeout=45))


def fetch_carrefour() -> list[dict[str, Any]]:
    """Fetch Carrefour PriceFull XML from prices.carrefour.co.il."""
    ctx = ssl._create_unverified_context()
    req = urllib.request.Request("https://prices.carrefour.co.il/", headers={"User-Agent": USER_AGENT})
    html_text = urllib.request.urlopen(req, context=ctx, timeout=25).read().decode("utf-8", errors="ignore")
    matches = re.findall(
        r'"name":"(PriceFull\d+-\d+-\d+-(\d{8})-\d+\.gz)","size":(\d+)',
        html_text,
    )
    if not matches:
        raise RuntimeError("No Carrefour PriceFull entries found")
    # Pick the largest PriceFull file (full store catalog)
    best_fname, best_date, _ = max(matches, key=lambda m: int(m[2]))
    dl_url = f"https://prices.carrefour.co.il/{best_date}/{best_fname}"
    dl_req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
    raw = urllib.request.urlopen(dl_req, context=ctx, timeout=45).read()
    return parse_price_xml(raw)


def fetch_victory() -> list[dict[str, Any]]:
    """Fetch Victory PriceFull XML from laibcatalog.co.il webapi."""
    chain_id = "7290696200003"
    listing_url = f"https://laibcatalog.co.il/webapi/api/getfiles?edi={chain_id}"
    data = json.loads(fetch_bytes(listing_url, timeout=35).decode("utf-8", errors="ignore"))
    price_full = [
        e for e in data
        if str(e.get("fileType", "")).lower() == "pricefull" or "PriceFull" in str(e.get("fileName", ""))
    ]
    if not price_full:
        raise RuntimeError("No Victory PriceFull entries found on laibcatalog webapi")
    # Prefer online branch 097 if available, otherwise latest PriceFull
    online = [e for e in price_full if "-097-" in str(e.get("fileName", ""))]
    chosen = sorted(online or price_full, key=lambda e: str(e.get("fileName", "")))[-1]
    fname = chosen["fileName"]
    dl_url = f"https://laibcatalog.co.il/webapi/{chain_id}/{urllib.parse.quote(fname)}"
    return parse_price_xml(fetch_bytes(dl_url, timeout=45))


def fetch_hatzi_hinam() -> list[dict[str, Any]]:
    """Fetch Hatzi Hinam PriceFull XML from shop.hazi-hinam.co.il/Prices."""
    from datetime import timedelta
    for delta in (0, 1):
        d_str = (datetime.now() - timedelta(days=delta)).strftime("%Y-%m-%d")
        best_url: str | None = None
        best_kb = -1.0
        for page in (1, 2, 3):
            page_url = f"https://shop.hazi-hinam.co.il/Prices?d={d_str}&t=1&f=null&p={page}"
            html_text = fetch_bytes(page_url, timeout=30).decode("utf-8", errors="ignore")
            rows = re.findall(r"<tr[^>]*>.*?</tr>", html_text, flags=re.DOTALL | re.IGNORECASE)
            found_any = False
            for row in rows:
                if "PriceFull" not in row:
                    continue
                found_any = True
                m_href = re.search(r'href="([^"]+)"', row, flags=re.IGNORECASE)
                if not m_href:
                    continue
                # Extract size in KB/MB if shown in row, else default 1.0
                m_size = re.search(r"([\d,.]+)\s*(KB|MB)", row, flags=re.IGNORECASE)
                kb = 1.0
                if m_size:
                    val = float(m_size.group(1).replace(",", ""))
                    kb = val * 1024.0 if m_size.group(2).upper() == "MB" else val
                if kb > best_kb:
                    best_kb = kb
                    best_url = urllib.parse.urljoin(
                        "https://shop.hazi-hinam.co.il", m_href.group(1).replace("&amp;", "&")
                    )
            if not found_any and page > 1:
                break
        if best_url:
            return parse_price_xml(fetch_bytes(best_url, timeout=45))
    raise RuntimeError("No Hatzi Hinam PriceFull link found on shop.hazi-hinam.co.il/Prices")


STORE_FETCHERS = {
    "shufersal": ("שופרסל", fetch_shufersal),
    "victory": ("ויקטורי", fetch_victory),
    "rami_levy": ("רמי לוי", lambda: fetch_cerberus("RamiLevi", base_url="https://url.publishedprices.co.il")),
    "carrefour": ("קרפור", fetch_carrefour),
    "hatzi_hinam": ("חצי חינם", fetch_hatzi_hinam),
}


def get_store_catalog(store_key: str, date_str: str, force_refresh: bool = False) -> tuple[list[dict[str, Any]], str | None]:
    """Load store catalog from daily cache or fetch from transparency portal."""
    cache_dir = CACHE_ROOT / date_str
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{store_key}.json"

    if cache_file.is_file() and not force_refresh:
        return json.loads(cache_file.read_text(encoding="utf-8")), None

    _, fetcher = STORE_FETCHERS[store_key]
    try:
        items = fetcher()
        cache_file.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        return items, None
    except Exception as exc:  # noqa: BLE001
        return [], str(exc)


def tokenize_hebrew(text: str) -> list[str]:
    """Extract normalized search tokens from Hebrew/numeric product text."""
    cleaned = re.sub(r"[^\w\u0590-\u05FF.%]+", " ", text.lower())
    return [tok for tok in cleaned.split() if len(tok) > 1 or tok.isdigit()]


EXCLUDE_IF_UNREQUESTED = {
    "סטיק", "דאו", "דאב", "דאודורנט", "שמפו", "סבון", "קרם", "ג'ל", "רביולי", "ציפס", "צ'יפס", "חטיף",
}


def match_item(catalog: list[dict[str, Any]], query: str, barcode: str | None = None) -> dict[str, Any] | None:
    """Find best matching catalog item by barcode or precision-penalized token overlap."""
    if not catalog:
        return None
    if barcode:
        for entry in catalog:
            if entry.get("code") == barcode:
                return entry

    q_tokens = set(tokenize_hebrew(query))
    if not q_tokens:
        return None

    best_entry: dict[str, Any] | None = None
    best_score = 0.0
    for entry in catalog:
        name_text = entry.get("name", "")
        haystack = f"{name_text} {entry.get('manufacturer', '')}"
        e_tokens = set(tokenize_hebrew(haystack))
        if (e_tokens & EXCLUDE_IF_UNREQUESTED) - q_tokens:
            continue
        overlap = len(q_tokens & e_tokens)
        if overlap == 0:
            continue
        extra_tokens = len(set(tokenize_hebrew(name_text)) - q_tokens)
        score = overlap / (len(q_tokens) + 0.35 * extra_tokens)
        if len(q_tokens) <= 2 and "ק\"ג" in entry.get("unit_measure", ""):
            score += 0.15
        if score > best_score:
            best_score = score
            best_entry = entry

    return best_entry if best_score >= 0.45 else None


def run_scan(
    items_input: list[dict[str, Any]],
    stores: list[str],
    output_json: Path,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Run turbo transparency scan across requested stores and save comparison JSON."""
    t0 = time.perf_counter()
    date_str = datetime.now().strftime("%Y_%m_%d")

    catalogs: dict[str, list[dict[str, Any]]] = {}
    errors: dict[str, str] = {}

    with ThreadPoolExecutor(max_workers=len(stores)) as pool:
        futures = {pool.submit(get_store_catalog, s, date_str, force_refresh): s for s in stores}
        for fut in as_completed(futures):
            s = futures[fut]
            cat, err = fut.result()
            catalogs[s] = cat
            if err:
                errors[s] = err

    comp_items: list[dict[str, Any]] = []
    totals: dict[str, float] = {s: 0.0 for s in stores}
    found_counts: dict[str, int] = {s: 0 for s in stores}

    for idx, req in enumerate(items_input, start=1):
        name = str(req["name"])
        qty = float(req.get("qty", 1))
        query = str(req.get("query", name))
        barcode = req.get("barcode")

        row: dict[str, Any] = {"index": idx, "name": name}
        for s in stores:
            match = match_item(catalogs.get(s, []), query, barcode)
            if match is None:
                row[s] = {"status": "not_found", "price_text": "לא נמצא בקובץ"}
            else:
                line_price = round(match["price"] * qty, 2)
                totals[s] += line_price
                found_counts[s] += 1
                qty_label = f"{qty:g} × {match['name'][:26]}"
                row[s] = {
                    "status": "in_stock",
                    "price_text": f"{line_price:.2f}",
                    "quantity_note": qty_label,
                }
        comp_items.append(row)

    summary: dict[str, Any] = {}
    for s in stores:
        sub = round(totals[s], 2)
        total = round(sub + DEFAULT_DELIVERY_FEE, 2) if found_counts[s] > 0 else 0.0
        err_note = f" (שגיאת משיכה: {errors[s]})" if s in errors else ""
        summary[s] = {
            "available_items": f"{found_counts[s]} מתוך {len(items_input)}{err_note}",
            "products_subtotal": f"{sub:.2f} ₪",
            "delivery_fee": f"{DEFAULT_DELIVERY_FEE:.2f} ₪ (הערכת אונליין)",
            "promo_savings": "לא משוקלל בטורבו",
            "total_payable": f"{total:.2f} ₪ (כולל משלוח משוער)",
            "total_numeric": total,
        }

    elapsed = round(time.perf_counter() - t0, 2)
    result = {
        "title": f"השוואת סל קניות בין {len(stores)} רשתות — מצב טורבו (שקיפות המזון)",
        "subtitle": f"סריקת {len(items_input)} פריטים מקבצי השקיפות הרשמיים (מחירים בש\"ח, ללא דפדפן)",
        "execution_mode": "turbo",
        "duration_seconds": elapsed,
        "stores": [{"key": s, "label": STORE_FETCHERS[s][0]} for s in stores],
        "items": comp_items,
        "summary": summary,
        "key_notes": [
            {
                "title": "מצב טורבו (קבצי שקיפות חוק המזון)",
                "body": "המחירים נשלפו מקבצי PriceFull הרשמיים של הרשתות. ייתכנו פערי התאמת מוצר או חוסרי מלאי בזמן אמת — מומלץ לאמת בעגלת הרשת המנצחת.",
            }
        ],
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Turbo Food Transparency price scanner.")
    parser.add_argument("--list", required=True, type=Path, help="JSON shopping list file.")
    parser.add_argument("--output", required=True, type=Path, help="Output comparison JSON path.")
    parser.add_argument(
        "--stores",
        nargs="+",
        default=["shufersal", "victory", "rami_levy", "carrefour", "hatzi_hinam"],
        help="Store keys to scan.",
    )
    parser.add_argument("--refresh", action="store_true", help="Ignore daily cache and re-download.")
    args = parser.parse_args()

    items_input = json.loads(args.list.read_text(encoding="utf-8"))
    res = run_scan(items_input, args.stores, args.output, force_refresh=args.refresh)
    print(f"Turbo scan complete in {res['duration_seconds']}s -> {args.output}")


if __name__ == "__main__":
    main()
