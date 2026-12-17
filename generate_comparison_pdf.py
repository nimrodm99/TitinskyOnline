"""Generate an RTL Hebrew grocery basket comparison PDF across supermarkets.

Supports Shufersal, Victory, Rami Levy, Carrefour, and Yochananof (or any subset),
includes goods quality & service quality ratings from store_ratings.json, and
computes a weighted recommendation based on price + quality + service.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_STORES: list[tuple[str, str]] = [
    ("shufersal", "שופרסל"),
    ("victory", "ויקטורי"),
    ("rami_levy", "רמי לוי"),
    ("carrefour", "קרפור"),
    ("yochananof", "יוחננוף"),
    ("hatzi_hinam", "חצי חינם"),
]

DEFAULT_RATINGS_PATH = Path(__file__).resolve().parent / "store_ratings.json"
DEFAULT_COMIC_IMAGE = Path(__file__).resolve().parent / "assets" / "titinsky_comic.jpg"

EXECUTION_MODES: list[tuple[str, str, str]] = [
    ("turbo", "טורבו (שקיפות המזון)", "קבצי שקיפות חוק המזון ב-Python ללא דפדפן"),
    ("fast", "מהיר (CHP + Pricez)", "סריקה ב-CHP והשלמת חוסרים מ-Pricez"),
    ("medium", "בינוני (סריקה מקבילית)", "5 סוכנים במקביל באתרי הסופר ללא מילוי סל"),
    ("slow", "איטי / מלא (כל העגלות)", "מילוי ושמירת עגלה מלאה בכל 5 הרשתות"),
]

MODE_ALIASES: dict[str, str] = {
    "super_fast": "turbo",
    "full": "slow",
}

BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def find_browser() -> str:
    """Locate Microsoft Edge or Google Chrome executable for headless PDF rendering."""
    for candidate in BROWSER_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return candidate
    for cmd in ("msedge", "chrome", "google-chrome"):
        found = shutil.which(cmd)
        if found:
            return found
    raise FileNotFoundError(
        "Could not find Microsoft Edge or Google Chrome for PDF generation."
    )


def esc(value: Any) -> str:
    """HTML-escape any value safely."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def load_ratings(ratings_path: Path | None, data: dict[str, Any]) -> dict[str, Any]:
    """Load store ratings from file and merge any per-report overrides."""
    config: dict[str, Any] = {
        "weights": {"price": 0.5, "goods_quality": 0.25, "service_quality": 0.25},
        "stores": {},
    }
    path = ratings_path or DEFAULT_RATINGS_PATH
    if path.is_file():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded.get("weights"), dict):
            config["weights"].update(loaded["weights"])
        if isinstance(loaded.get("stores"), dict):
            config["stores"].update(loaded["stores"])

    if isinstance(data.get("weights"), dict):
        config["weights"].update(data["weights"])
    if isinstance(data.get("ratings"), dict):
        for k, v in data["ratings"].items():
            if isinstance(v, dict):
                config["stores"].setdefault(k, {}).update(v)
    return config


def resolve_stores(data: dict[str, Any]) -> list[tuple[str, str]]:
    """Resolve the ordered list of (store_key, store_label) to render."""
    explicit = data.get("stores")
    if isinstance(explicit, list) and explicit:
        result: list[tuple[str, str]] = []
        default_map = dict(DEFAULT_STORES)
        for entry in explicit:
            if isinstance(entry, dict):
                key = str(entry["key"])
                label = str(entry.get("label", default_map.get(key, key)))
                result.append((key, label))
            else:
                key = str(entry)
                result.append((key, default_map.get(key, key)))
        return result

    summary = data.get("summary", {})
    items = data.get("items", [])
    present = [
        (key, label)
        for key, label in DEFAULT_STORES
        if key in summary or any(key in item for item in items)
    ]
    return present or DEFAULT_STORES


def extract_numeric_price(store_summary: dict[str, Any]) -> float | None:
    """Extract numeric total price from total_numeric or total_payable string."""
    if "total_numeric" in store_summary and store_summary["total_numeric"] is not None:
        try:
            return float(store_summary["total_numeric"])
        except (TypeError, ValueError):
            pass

    text = str(store_summary.get("total_payable", ""))
    match = re.search(r"(\d+(?:[.,]\d+)?)", text)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def compute_recommendation(
    stores: list[tuple[str, str]],
    items: list[dict[str, Any]],
    summary: dict[str, Any],
    ratings_cfg: dict[str, Any],
    explicit_rec: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compute weighted store scores from price, goods quality, service quality, and completeness."""
    weights = ratings_cfg.get("weights", {})
    w_price = float(weights.get("price", 0.5))
    w_goods = float(weights.get("goods_quality", 0.25))
    w_service = float(weights.get("service_quality", 0.25))
    missing_penalty_per_item = 0.35

    total_items = len(items)
    found_counts: dict[str, int] = {}
    for key, _ in stores:
        found_counts[key] = sum(
            1 for item in items if isinstance(item.get(key), dict) and item[key].get("status") == "in_stock"
        )

    prices: dict[str, float] = {}
    eligible_prices: dict[str, float] = {}
    for key, _ in stores:
        val = extract_numeric_price(summary.get(key, {}))
        if val is not None and val > 0:
            prices[key] = val
            if total_items == 0 or found_counts[key] >= 0.75 * total_items:
                eligible_prices[key] = val

    min_price = min(eligible_prices.values()) if eligible_prices else (min(prices.values()) if prices else None)
    store_ratings = ratings_cfg.get("stores", {})

    rows: list[dict[str, Any]] = []
    for key, label in stores:
        r = store_ratings.get(key, {})
        goods = float(r.get("goods_quality", 7.0))
        service = float(r.get("service_quality", 7.0))
        source = str(r.get("source", "ללא מקור"))

        store_summary = summary.get(key, {})
        delivery_fee = str(store_summary.get("delivery_fee", "לא צוין"))
        pickup_only = bool(store_summary.get("pickup_only", False))

        found = found_counts[key]
        missing = max(0, total_items - found)
        completeness = (found / total_items) if total_items > 0 else 1.0

        price_val = prices.get(key)
        if price_val is not None and min_price is not None:
            if total_items > 0 and found < 0.75 * total_items:
                price_score = min(10.0, 10.0 * (min_price / price_val)) * (completeness ** 2)
            else:
                price_score = min(10.0, 10.0 * (min_price / price_val))
        else:
            price_score = 0.0

        raw_score = (w_price * price_score) + (w_goods * goods) + (w_service * service)
        penalty = missing * missing_penalty_per_item
        total_score = max(0.0, raw_score - penalty)
        rows.append(
            {
                "key": key,
                "label": label,
                "found": found,
                "total_items": total_items,
                "missing": missing,
                "penalty": penalty,
                "price": price_val,
                "delivery_fee": delivery_fee,
                "pickup_only": pickup_only,
                "price_score": price_score,
                "goods_quality": goods,
                "service_quality": service,
                "source": source,
                "total_score": total_score,
            }
        )

    rows_sorted = sorted(
        rows,
        key=lambda x: (1 if x["pickup_only"] else 0, -x["total_score"]),
    )
    winner = rows_sorted[0] if rows_sorted else None

    return {
        "weights": {"price": w_price, "goods": w_goods, "service": w_service, "penalty": missing_penalty_per_item},
        "rows": rows_sorted,
        "winner": winner,
        "custom_text": explicit_rec.get("summary_text") if isinstance(explicit_rec, dict) else None,
    }


def render_store_cell(entry: dict[str, Any] | None) -> str:
    """Render a single store's product cell in the comparison table."""
    if not entry:
        return '<div class="status-missing">לא מופיע ברשימה</div>'

    status = entry.get("status", "in_stock")
    qty_note = esc(entry.get("quantity_note", ""))
    promo_note = esc(entry.get("promo_note", ""))
    price_text = esc(entry.get("price_text", ""))

    lines: list[str] = []
    if status == "out_of_stock":
        label = price_text or "חסר במלאי (0.00 ₪)"
        lines.append(f'<div class="status-missing">{label}</div>')
    elif status == "not_found":
        label = price_text or "לא מופיע ברשימה"
        lines.append(f'<div class="status-missing">{label}</div>')
    else:
        lines.append(f'<div class="price-main">{price_text}</div>')

    if qty_note:
        lines.append(f'<div class="cell-sub">{qty_note}</div>')
    if promo_note:
        lines.append(f'<div class="cell-promo">{promo_note}</div>')

    return "\n".join(lines)


def build_html(data: dict[str, Any], ratings_cfg: dict[str, Any]) -> str:
    """Build the full RTL HTML document from structured comparison data."""
    stores = resolve_stores(data)
    store_names_str = ", ".join(label for _, label in stores)
    is_wide = len(stores) >= 4
    page_size = "A4 landscape" if is_wide else "A4 portrait"

    title = esc(data.get("title", f"השוואת סל קניות בין {len(stores)} רשתות שיווק"))
    items: list[dict[str, Any]] = data.get("items", [])
    subtitle = esc(
        data.get(
            "subtitle",
            f"פירוט מלא של {len(items)} פריטים, כמויות, מחירים, חוסרים במלאי, עלויות משלוח ודירוגי איכות ושירות: {store_names_str}",
        )
    )
    footer_label = esc(data.get("footer_label", f"השוואת סל קניות — {store_names_str}"))

    # Mode cards & runtime duration badge in header
    raw_mode = str(data.get("execution_mode", "slow"))
    active_mode = MODE_ALIASES.get(raw_mode, raw_mode)
    mode_cards_html = "".join(
        f'<div class="mode-card {"mode-card-active" if key == active_mode else "mode-card-inactive"}">'
        f'<div class="mode-card-title">{"● " if key == active_mode else ""}{esc(label)}</div>'
        f'<div class="mode-card-desc">{esc(desc)}</div>'
        f"</div>"
        for key, label, desc in EXECUTION_MODES
    )
    duration_text = data.get("execution_duration")
    if not duration_text and data.get("duration_seconds") is not None:
        secs = float(data["duration_seconds"])
        if secs >= 60:
            mins = int(secs // 60)
            rem = int(round(secs % 60))
            duration_text = f"{mins} דק' ו-{rem} שנ'"
        else:
            duration_text = f"{secs:.1f} שניות"
    duration_badge = (
        f'<span class="duration-badge">⏱ משך ריצה והפקת דוח: <strong>{esc(duration_text)}</strong></span>'
        if duration_text
        else ""
    )
    mode_bar_html = (
        f'<div class="mode-header-row">'
        f'<span class="mode-title">מצב הרצה:</span>'
        f"{duration_badge}"
        f"</div>"
        f'<div class="mode-grid">{mode_cards_html}</div>'
    )

    store_headers_html = "".join(f"<th>{esc(label)}</th>" for _, label in stores)

    # 1. Item comparison rows
    item_rows_html: list[str] = []
    for idx, item in enumerate(items, start=1):
        row_num = esc(item.get("index", idx))
        name = esc(item.get("name", ""))
        name_note = esc(item.get("name_note", ""))
        name_html = f'<div class="item-name">{name}</div>'
        if name_note:
            name_html += f'<div class="item-name-note">{name_note}</div>'

        store_cells = [f"<td>{render_store_cell(item.get(key))}</td>" for key, _ in stores]
        item_rows_html.append(
            f"<tr>\n"
            f'  <td class="col-idx">{row_num}</td>\n'
            f'  <td class="col-name">{name_html}</td>\n'
            f"  {''.join(store_cells)}\n"
            f"</tr>"
        )

    # 2. Summary rows (including ratings)
    summary: dict[str, Any] = data.get("summary", {})
    store_ratings = ratings_cfg.get("stores", {})
    summary_specs = [
        ("available_items", "פריטים זמינים בסל", False),
        ("products_subtotal", 'סה"כ מוצרים (לפני משלוח)', False),
        ("delivery_fee", "דמי משלוח", False),
        ("promo_savings", "חיסכון ממבצעים שדווח", False),
        ("total_payable", 'סה"כ לתשלום', True),
    ]

    summary_rows_html: list[str] = []
    for field_key, label, is_total in summary_specs:
        row_cls = ' class="summary-total"' if is_total else ""
        cells = [
            f"<td>{esc(summary.get(key, {}).get(field_key, 'לא צוין'))}</td>"
            for key, _ in stores
        ]
        summary_rows_html.append(
            f"<tr{row_cls}>\n"
            f'  <td class="summary-label">{esc(label)}</td>\n'
            f"  {''.join(cells)}\n"
            f"</tr>"
        )

    # Append Goods Quality & Service Quality rows
    goods_cells: list[str] = []
    service_cells: list[str] = []
    for key, _ in stores:
        r = store_ratings.get(key, {})
        g_val = r.get("goods_quality", "-")
        s_val = r.get("service_quality", "-")
        src = esc(r.get("source", ""))
        src_html = f'<div class="cell-sub">{src}</div>' if src else ""
        goods_cells.append(f'<td><div class="price-main">{esc(g_val)} / 10</div>{src_html}</td>')
        service_cells.append(f'<td><div class="price-main">{esc(s_val)} / 10</div>{src_html}</td>')

    summary_rows_html.append(
        f'<tr>\n  <td class="summary-label">מדד איכות סחורה (1–10)</td>\n  {"".join(goods_cells)}\n</tr>'
    )
    summary_rows_html.append(
        f'<tr>\n  <td class="summary-label">מדד איכות שירות (1–10)</td>\n  {"".join(service_cells)}\n</tr>'
    )

    # 3. Key notes
    notes: list[dict[str, str] | str] = data.get("key_notes", [])
    notes_html_parts: list[str] = []
    for note in notes:
        if isinstance(note, dict):
            heading = esc(note.get("title", ""))
            body = esc(note.get("body", ""))
            notes_html_parts.append(
                f"<li><strong>{heading}:</strong> {body}</li>" if heading else f"<li>{body}</li>"
            )
        else:
            notes_html_parts.append(f"<li>{esc(note)}</li>")

    notes_section = ""
    if notes_html_parts:
        notes_section = f"""
  <section class="section">
    <h2>3. נקודות מפתח להשוואה הוגנת</h2>
    <ul class="notes-list">
      {''.join(notes_html_parts)}
    </ul>
  </section>"""

    # 1. Weighted Recommendation (at top of document)
    rec = compute_recommendation(stores, items, summary, ratings_cfg, data.get("recommendation"))
    w = rec["weights"]
    w_pct_price = int(round(w["price"] * 100))
    w_pct_goods = int(round(w["goods"] * 100))
    w_pct_service = int(round(w["service"] * 100))

    rec_rows_html = []
    for rank, row in enumerate(rec["rows"], start=1):
        price_str = f'{row["price"]:.2f} ₪' if row["price"] is not None else "לא זמין"
        row_cls = ' class="rec-winner"' if rank == 1 else ""
        found_cls = "status-missing" if row["missing"] >= 3 else ""
        penalty_note = f'<div class="cell-sub">קנס חוסרים: -{row["penalty"]:.2f}</div>' if row["missing"] > 0 else ""
        rec_rows_html.append(
            f"<tr{row_cls}>"
            f'<td class="col-idx">{rank}</td>'
            f'<td class="summary-label">{esc(row["label"])}</td>'
            f'<td class="{found_cls}"><strong>{row["found"]}/{row["total_items"]}</strong>{penalty_note}</td>'
            f'<td><div class="cell-sub">{esc(row["delivery_fee"])}</div></td>'
            f'<td><div class="rec-price">{price_str}</div><div class="cell-sub">ציון מחיר: {row["price_score"]:.1f} / 10</div></td>'
            f"<td>{row['goods_quality']:.1f} / 10</td>"
            f"<td>{row['service_quality']:.1f} / 10</td>"
            f'<td class="price-main">{row["total_score"]:.2f} / 10</td>'
            f"</tr>"
        )

    winner = rec["winner"]
    if rec["custom_text"]:
        winner_banner = esc(rec["custom_text"])
    elif winner:
        price_part = f'בעלות {winner["price"]:.2f} ₪' if winner["price"] is not None else ""
        winner_banner = (
            f'המלצת טיטנסקי: <strong>{esc(winner["label"])}</strong> '
            f'(ציון משוקלל {winner["total_score"]:.2f} מתוך 10 — {price_part}, '
            f'איכות סחורה {winner["goods_quality"]:.1f}/10, איכות שירות {winner["service_quality"]:.1f}/10).'
        )
    else:
        winner_banner = "אין מספיק נתונים לחישוב המלצה."

    items_sec_num = "4" if notes_section else "3"

    # Optional Titinsky comic speech bubble
    comic_html = ""
    comic_path_str = data.get("comic_image")
    comic_path = Path(comic_path_str) if comic_path_str else DEFAULT_COMIC_IMAGE
    if comic_path.is_file():
        comic_uri = comic_path.resolve().as_uri()
        custom_quote = data.get("comic_quote")
        if custom_quote:
            quote_text = esc(custom_quote)
        elif winner:
            price_str = f'{winner["price"]:.2f} ₪' if winner["price"] is not None else ""
            quote_text = (
                f'תראו, בדקתי אגורה-אגורה! אצל {esc(winner["label"])} יוצא '
                f'{price_str} עם ציון משוקלל {winner["total_score"]:.2f}/10. '
                f'רק אל תשכחו לבדוק את החשבון בקופה, שלא ידחפו לנו עוד שקית בתשלום!'
            )
        else:
            quote_text = "בדקתי הכול אגורה-אגורה! עכשיו רק נשאר לבחור ולשמור על הארנק."

        comic_html = f"""
    <div class="comic-strip">
      <div class="comic-avatar-wrap">
        <img class="comic-avatar" src="{esc(comic_uri)}" alt="טיטנסקי" />
      </div>
      <div class="comic-bubble">
        <div class="comic-speaker">טיטנסקי אומר:</div>
        <div class="comic-text">״{quote_text}״</div>
      </div>
    </div>"""

    rec_section = f"""
  <section class="section">
    <h2>1. המלצת טיטנסקי לבחירה</h2>
    <div class="rec-box">
      <div class="rec-banner">{winner_banner}</div>
      <div class="rec-weights">משקולות חישוב: {w_pct_price}% מחיר סל, {w_pct_goods}% איכות סחורה, {w_pct_service}% איכות שירות (קנס של {w["penalty"]:.2f} נק' לכל פריט חסר).</div>
    </div>
    <table class="rec-table">
      <thead>
        <tr>
          <th class="col-idx">דירוג טיטנסקי</th>
          <th>רשת</th>
          <th>פריטים שנמצאו</th>
          <th>עלות משלוח</th>
          <th>סה"כ מחיר (כולל משלוח)</th>
          <th>איכות סחורה</th>
          <th>איכות שירות</th>
          <th>ציון משוקלל</th>
        </tr>
      </thead>
      <tbody>
        {''.join(rec_rows_html)}
      </tbody>
    </table>
    {comic_html}
  </section>"""

    idx_width = "4%" if len(stores) >= 6 else ("4.5%" if is_wide else "6%")
    name_width = "16%" if len(stores) >= 6 else ("19.5%" if is_wide else "24%")
    font_size = "8.0pt" if len(stores) >= 6 else ("8.5pt" if is_wide else "9.2pt")

    return f"""<!DOCTYPE html>
<html lang="he" dir="rtl">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  @page {{
    size: {page_size};
    margin: 12mm 11mm 15mm 11mm;
    @bottom-right {{
      content: "{footer_label}";
      font-family: "Segoe UI", "Arial", "Tahoma", sans-serif;
      font-size: 8.5pt;
      color: #6b7280;
    }}
    @bottom-left {{
      content: "Page " counter(page) " of " counter(pages);
      font-family: "Segoe UI", "Arial", "Tahoma", sans-serif;
      font-size: 8.5pt;
      color: #6b7280;
      direction: ltr;
    }}
  }}

  * {{ box-sizing: border-box; }}

  body {{
    font-family: "Segoe UI", "Arial", "Tahoma", sans-serif;
    font-size: {font_size};
    line-height: 1.35;
    color: #1f2937;
    margin: 0;
    padding: 0;
    direction: rtl;
  }}

  .doc-header {{
    border-bottom: 2px solid #0f6b5c;
    padding-bottom: 7px;
    margin-bottom: 12px;
  }}

  .doc-header h1 {{
    margin: 0 0 3px 0;
    font-size: 17pt;
    font-weight: 700;
    color: #0f6b5c;
  }}

  .doc-header .subtitle {{
    margin: 0;
    font-size: 9pt;
    color: #4b5563;
  }}

  .section {{
    margin-top: 13px;
    break-inside: avoid-page;
  }}

  .section-table {{ margin-top: 8px; }}

  h2 {{
    margin: 0 0 7px 0;
    font-size: 11.5pt;
    font-weight: 700;
    color: #0f6b5c;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }}

  thead {{ display: table-header-group; }}

  tr {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  th {{
    background-color: #0f6b5c;
    color: #ffffff;
    font-weight: 700;
    font-size: 8.8pt;
    padding: 5.5px 6px;
    border: 1px solid #0f6b5c;
    text-align: right;
  }}

  th.col-idx {{ width: {idx_width}; text-align: center; }}
  th.col-name {{ width: {name_width}; }}

  td {{
    padding: 5px 6px;
    border: 1px solid #d1d9db;
    vertical-align: top;
    text-align: right;
    word-wrap: break-word;
  }}

  tbody tr:nth-child(even) {{ background-color: #f6f9f9; }}

  td.col-idx {{
    text-align: center;
    color: #374151;
    font-weight: 600;
  }}

  .item-name {{ font-weight: 700; color: #111827; }}
  .item-name-note {{ font-weight: 700; color: #111827; font-size: 8.4pt; }}
  .price-main {{ font-weight: 700; color: #111827; }}
  .status-missing {{ font-weight: 700; color: #b91c1c; }}
  .cell-sub {{ font-size: 7.8pt; color: #4b5563; margin-top: 1px; }}
  .cell-promo {{ font-size: 7.8pt; color: #374151; margin-top: 1px; }}

  .summary-table th:first-child {{ width: {name_width}; }}
  .summary-label {{ font-weight: 700; color: #111827; }}

  .summary-total td {{
    background-color: #eaf2f0 !important;
    font-weight: 700;
    color: #111827;
  }}

  .notes-list {{
    margin: 4px 0 0 0;
    padding-right: 18px;
    font-size: 8.8pt;
    color: #1f2937;
  }}

  .notes-list li {{ margin-bottom: 4px; line-height: 1.4; }}

  .rec-box {{
    background-color: #eaf2f0;
    border-right: 4px solid #0f6b5c;
    padding: 8px 10px;
    margin-bottom: 8px;
  }}

  .rec-banner {{
    font-size: 9.8pt;
    color: #111827;
    margin-bottom: 2px;
  }}

  .rec-weights {{
    font-size: 8.2pt;
    color: #4b5563;
  }}

  .rec-table th.col-idx {{ width: 9.5%; }}
  .rec-price {{
    font-size: 10pt;
    font-weight: 700;
    color: #0f6b5c;
  }}
  .rec-winner td {{
    background-color: #eaf2f0 !important;
    font-weight: 600;
  }}

  .mode-header-row {{
    margin-top: 6px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }}

  .mode-title {{
    font-size: 8.5pt;
    font-weight: 700;
    color: #374151;
  }}

  .duration-badge {{
    font-size: 8.2pt;
    background-color: #f0fdf4;
    color: #0f6b5c;
    border: 1px solid #86efac;
    border-radius: 12px;
    padding: 2px 10px;
  }}

  .mode-grid {{
    margin-top: 5px;
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
  }}

  .mode-card {{
    border-radius: 6px;
    padding: 4px 7px;
    border: 1px solid #d1d5db;
  }}

  .mode-card-active {{
    background-color: #0f6b5c;
    color: #ffffff;
    border-color: #0f6b5c;
    box-shadow: 0 1px 3px rgba(15, 107, 92, 0.25);
  }}

  .mode-card-inactive {{
    background-color: #f8fafc;
    color: #64748b;
  }}

  .mode-card-title {{
    font-size: 8.1pt;
    font-weight: 700;
    margin-bottom: 1px;
  }}

  .mode-card-desc {{
    font-size: 7.1pt;
    line-height: 1.25;
    opacity: 0.92;
  }}

  .comic-strip {{
    margin-top: 12px;
    display: flex;
    align-items: center;
    gap: 14px;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .comic-avatar-wrap {{
    flex: 0 0 88px;
  }}

  .comic-avatar {{
    width: 88px;
    height: 108px;
    object-fit: cover;
    object-position: top center;
    border-radius: 10px;
    border: 2.5px solid #1f2937;
    background: #ffffff;
  }}

  .comic-bubble {{
    position: relative;
    flex: 1;
    background: #fffbeb;
    border: 2.5px solid #1f2937;
    border-radius: 14px;
    padding: 9px 13px;
    box-shadow: 3px 3px 0 #1f2937;
  }}

  .comic-speaker {{
    font-size: 8.5pt;
    font-weight: 700;
    color: #0f6b5c;
    margin-bottom: 2px;
  }}

  .comic-text {{
    font-size: 9.6pt;
    font-weight: 600;
    color: #111827;
    line-height: 1.4;
  }}
</style>
</head>
<body>
  <header class="doc-header">
    <h1>{title}</h1>
    <p class="subtitle">{subtitle}</p>
    {mode_bar_html}
  </header>
  {rec_section}

  <section class="section">
    <h2>2. סיכום עלויות הסל, המשלוח ומדדי האיכות</h2>
    <table class="summary-table">
      <thead>
        <tr>
          <th>רכיב / מדד</th>
          {store_headers_html}
        </tr>
      </thead>
      <tbody>
        {''.join(summary_rows_html)}
      </tbody>
    </table>
  </section>
  {notes_section}

  <section class="section-table">
    <h2>{items_sec_num}. טבלת השוואת מוצרים מפורטת (מחירים בש"ח)</h2>
    <table>
      <thead>
        <tr>
          <th class="col-idx">#</th>
          <th class="col-name">קטגוריה / מוצר</th>
          {store_headers_html}
        </tr>
      </thead>
      <tbody>
        {''.join(item_rows_html)}
      </tbody>
    </table>
  </section>
</body>
</html>
"""


def generate_pdf(
    input_json: Path,
    output_pdf: Path,
    ratings_path: Path | None = None,
    save_html: Path | None = None,
) -> None:
    """Convert comparison JSON to an RTL PDF via headless Edge/Chrome."""
    data = json.loads(input_json.read_text(encoding="utf-8"))
    ratings_cfg = load_ratings(ratings_path, data)
    html_content = build_html(data, ratings_cfg)

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    browser_exe = find_browser()

    if save_html is not None:
        save_html.parent.mkdir(parents=True, exist_ok=True)
        save_html.write_text(html_content, encoding="utf-8")
        html_path = save_html
        cleanup_html = False
    else:
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", encoding="utf-8", delete=False
        )
        tmp.write(html_content)
        tmp.close()
        html_path = Path(tmp.name)
        cleanup_html = True

    try:
        file_url = html_path.resolve().as_uri()
        cmd = [
            browser_exe,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output_pdf.resolve()}",
            file_url,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not output_pdf.exists():
            raise RuntimeError(
                f"Browser PDF rendering failed (exit={result.returncode}): {result.stderr}"
            )
    finally:
        if cleanup_html and html_path.exists():
            html_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate RTL grocery comparison PDF across supermarkets."
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to comparison JSON file.")
    parser.add_argument("--output", required=True, type=Path, help="Path to output PDF file.")
    parser.add_argument(
        "--ratings",
        type=Path,
        default=None,
        help="Optional path to store_ratings.json (defaults to script directory).",
    )
    parser.add_argument(
        "--save-html",
        type=Path,
        default=None,
        help="Optional path to save the intermediate HTML file.",
    )
    args = parser.parse_args()
    generate_pdf(args.input, args.output, args.ratings, args.save_html)
    print(f"PDF generated: {args.output.resolve()}")


if __name__ == "__main__":
    main()
