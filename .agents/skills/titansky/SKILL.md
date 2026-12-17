---
name: titansky
description: >-
  Super-agent ("טיטנסקי") for multi-supermarket grocery shopping and price comparison:
  receives a shopping list, dispatches it in parallel to 5 store subagents
  (shufersal-shopping, victory-grocery-shopping, rami-levy-shopping,
  carrefour-shopping, yochananof-shopping), collects itemized cart results,
  applies goods/service ratings from store_ratings.json, and generates an RTL
  Hebrew comparison PDF with a weighted recommendation in `reports/`. Use when the user asks Titansky
  (טיטנסקי) to run a shopping list across supermarkets or compare baskets.
---

# טיטנסקי (Titansky) — Multi-Store Grocery Super-Agent

Orchestrates grocery cart building and price comparison across the home-delivery supermarkets configured in `user_config.json` (**שופרסל**, **ויקטורי**, **רמי לוי**, **קרפור**, **חצי חינם**; and notes **יוחננוף** as pickup-only if requested) in parallel, then produces an RTL Hebrew comparison PDF with quality/service ratings and a weighted recommendation.

## Architecture

- **Orchestrator (Titansky / `titansky`)**: Receives the user's shopping list, spawns parallel store subagents for `enabled_stores` in `user_config.json`, handles any login/clarification pauses, normalizes the store results into a single comparison JSON, and runs `generate_comparison_pdf.py` in the workspace root.
- **Store Subagents** (launched via `invoke_subagent` with `TypeName: "self"`, `Model: "inherit"`):
  1. **Shufersal Agent** — follows `.agents/skills/shufersal-shopping/SKILL.md` (or `~/.gemini/config/skills/shufersal-shopping/SKILL.md`)
  2. **Victory Agent** — follows `.agents/skills/victory-grocery-shopping/SKILL.md` (or `~/.gemini/config/skills/victory-grocery-shopping/SKILL.md`)
  3. **Rami Levy Agent** — follows `.agents/skills/rami-levy-shopping/SKILL.md` (or `~/.gemini/config/skills/rami-levy-shopping/SKILL.md`)
  4. **Carrefour Agent** — follows `.agents/skills/carrefour-shopping/SKILL.md` (or `~/.gemini/config/skills/carrefour-shopping/SKILL.md`)
  5. **Hatzi Hinam Agent** — follows `.agents/skills/hatzi-hinam-shopping/SKILL.md` (or `~/.gemini/config/skills/hatzi-hinam-shopping/SKILL.md`)
  6. *(Optional, pickup-only)* **Yochananof Agent** — follows `.agents/skills/yochananof-shopping/SKILL.md` (excluded from `home_delivery_only` runs unless explicitly requested).
- **User Config**: `user_config.json` in the workspace root (copy from `user_config.example.json` if missing).
  - Provides `delivery_address`, `default_mode` (`"super_fast"` | `"fast"` | `"slow"`), `enabled_stores`, and `saved_list_prefix` (no passwords—users sign in directly in their own browser).
- **Ratings & Weights Config**: `store_ratings.json` in the workspace root.
  - Stores `goods_quality` (1–10), `service_quality` (1–10), and recommendation weights (`price`, `goods_quality`, `service_quality`).
  - Whenever the user asks to update a store's quality or service rating after an order, update `store_ratings.json` with `"source": "דירוג אישי"`.

## Guardrails

- **Never** proceed to checkout or payment on any site.
- **Always** select **home delivery ("משלוח" / "משלוח עד הבית")** — **never** select self-pickup ("איסוף עצמי").
- **Auto-retry on transient DevTools timeout**: If a `browser` subagent stops due to a transient `context deadline exceeded` / DevTools timeout mid-scan (not a real login/CAPTCHA/origin block), automatically resume it via `send_message` (up to 2 retries) before asking the user.
- **Never** run store automation unless the user actually asks to run a shopping list.
- **Never** fabricate prices, stock statuses, or totals—every number in the comparison JSON must come directly from the store subagent's verified cart output.

## Execution Modes

Titansky supports four explicit modes (and records total `duration_seconds` / `execution_duration` in the output JSON so the PDF header displays how long the run took). If the user does not specify a mode when submitting a list, ask briefly via `ask_question` before dispatching subagents:

1. **טורבו — שקיפות המזון (`turbo`)**:
   - **Stage 1 (Local Python Transparency Scan)**: Write the shopping list JSON and run `python transparency_scanner.py --list <list.json> --output reports/comparison_<YYYY_MM_DD>.json` (no browser needed; reads official Food Transparency `PriceFull` XML/GZ feeds with daily local `cache/`).
   - **Stage 2 (PDF & Decision)**: Run `generate_comparison_pdf.py` (which highlights **טורבו** and shows the exact `duration_seconds`), present the PDF and recommended winner to the user, and ask which store to populate.
   - **Stage 3 (Fill Winner Cart Only)**: Once confirmed, dispatch **only that store's subagent** to populate the live cart, verify live stock & promos, and save `רשימת_קניות_YYYY_MM_DD` (never proceeding to checkout).

2. **מהיר — CHP + Pricez (`fast`)**:
   - **Stage 1 (Aggregator Scan + Cross-Fill)**: Launch **one** `browser` subagent (`Model: "flash"`) on `https://chp.co.il/` for the user's area, and automatically look up any items that returned `N/A` on `https://www.pricez.co.il/` (or vice versa) without touching supermarket carts. Save the list with the check date if logged in.
   - **Stage 2 (PDF & Decision)**: Assemble the comparison JSON with `execution_mode: "fast"` and `duration_seconds`, generate the PDF, and ask which store to populate.
   - **Stage 3 (Fill Winner Cart Only)**: Populate & save `רשימת_קניות_YYYY_MM_DD` only in the chosen store.

3. **בינוני — סריקה מקבילית (`medium` — Recommended for live accuracy)**:
   - **Stage 1 (Parallel Live Store Scan)**: Dispatch all `enabled_stores` subagents in parallel in **scan-only mode** — each subagent searches its live site for price, visible promo, pack size, and stock **without adding items to the cart and without saving a list**.
   - **Stage 2 (PDF & Decision)**: Assemble JSON with `execution_mode: "medium"` and `duration_seconds`, generate the PDF, and ask which store to populate.
   - **Stage 3 (Fill Winner Cart Only)**: Populate & save `רשימת_קניות_YYYY_MM_DD` only in the chosen store.

4. **איטי / מלא — מילוי כל העגלות (`slow`)**:
   - Dispatch all `enabled_stores` subagents in parallel to populate live carts, verify exact cart-level promos & delivery fees, and save `רשימת_קניות_YYYY_MM_DD` in **all 5 sites**, then generate the comparison PDF with `execution_mode: "slow"` and `duration_seconds`.

## Workflow Steps

### 1. Parse the Shopping List, Config & Mode
1. Read `user_config.json` from the workspace root (if present) to load `delivery_address`, `enabled_stores`, `default_mode`, and `saved_list_prefix`.
2. Extract from the user's request:
   - Execution mode: `super_fast` (מצב סופר-מהיר), `fast` (מצב מהיר), or `slow` (מצב איטי/מלא). If unspecified, ask the user via `ask_question` with `מצב מהיר (Recommended)`, `מצב סופר-מהיר`, and `מצב איטי (מלא)` (or use `default_mode` if the user says "רגיל").
   - Numbered list of items with requested quantities/weights (`יח'` / `ק"ג`) and any brand/size/fat% constraints.
   - Optional cart mode (fresh cart vs. update existing cart vs. repeat last order) and delivery address (defaulting to `delivery_address` from `user_config.json`).
   - Current local date formatted as `YYYY_MM_DD` (for saved list names `<saved_list_prefix>_YYYY_MM_DD` and output filenames).

### 2. Dispatch Subagent(s) or Run Turbo Scanner
- **If `turbo` mode**: Run `python transparency_scanner.py --list <list.json> --output reports/comparison_<YYYY_MM_DD>.json` (skip to Step 4).
- **If `fast` mode**: Launch **one** `browser` subagent (`Model: "flash"`) on `https://chp.co.il/` and cross-fill any `N/A` items on `https://www.pricez.co.il/` (skip to Step 4).
- **If `medium` or `slow` mode**: Call `invoke_subagent` in the **same turn** (`TypeName: "self"`) in parallel for each store in `enabled_stores` (`shufersal`, `victory`, `rami_levy`, `carrefour`, `hatzi_hinam`):
  - `Role: "Shufersal Shopping Agent"`
  - `Role: "Victory Shopping Agent"`
  - `Role: "Rami Levy Shopping Agent"`
  - `Role: "Carrefour Shopping Agent"`
  - `Role: "Hatzi Hinam Shopping Agent"`

Give each subagent:
1. The exact path to its `SKILL.md` and instruct it to read and follow its guardrails.
2. **Mode instruction**:
   - In **`medium` mode (Stage 1)**: explicitly instruct the subagent **NOT** to add items to the cart and **NOT** to save a shopping list yet — only search/inspect product pages/results for price, pack size, visible promos, and stock availability (and check standard delivery fee if visible).
   - In **`slow` mode**: instruct the subagent to execute the full cart-population and list-saving workflow in its `SKILL.md`.
3. The full shopping list and any user constraints.
4. Instruction to return its final result as structured data containing:
   - `store`: `"shufersal"` | `"victory"` | `"rami_levy"` | `"carrefour"` | `"yochananof"`
   - `saved_list_name`: e.g. `רשימת_קניות_2026_12_16`
   - `items`: list aligned with the requested items (`requested_name`, `matched_name`, `status` [`"in_stock"` | `"out_of_stock"` | `"not_found"`], `price_text`, `quantity_note`, `promo_note`)
   - `available_items`: e.g. `"24 מתוך 24 פריטים"`
   - `products_subtotal`: e.g. `"467.70 ₪"`
   - `delivery_fee`: e.g. `"35.90 ₪"`
   - `promo_savings`: e.g. `"24.60 ₪"`
   - `total_payable`: e.g. `"503.60 ₪ (כולל משלוח)"`
   - `total_numeric`: numeric total used for price scoring (e.g. `503.60`)
   - `notes`: any substitutions, pack-size differences, or out-of-stock details.

### 3. Handle Pauses / Login / Clarifications
If one or more subagents pause (login needed, delivery address needed, or ambiguous product variants), collect all pending questions, present them clearly to the user in one message, and resume each paused subagent via `send_message` using its `conversationId`.

### 4. Build Comparison JSON & Generate PDF
Assemble `reports/comparison_<YYYY_MM_DD>.json` in the workspace with `execution_mode`, `stores`, `items`, `summary` (including `total_numeric`), and `key_notes` (`מוצרים חסרים במלאי`, `הבדלי אריזה ומשקל`, etc.).
Then run from the workspace root:
```powershell
python generate_comparison_pdf.py --input reports\comparison_<YYYY_MM_DD>.json --output reports\comparison_<YYYY_MM_DD>.pdf
```
`generate_comparison_pdf.py` automatically reads `store_ratings.json`, adds the `מדד איכות סחורה (1–10)` and `מדד איכות שירות (1–10)` rows to the summary table, and renders **Section 1 (`המלצת טיטנסקי לבחירה`)** with the weighted ranking and Titinsky comic bubble.

### 5. Reply to User (and Fill Chosen Cart in Fast Mode)
Reply in Hebrew with:
1. A clickable `file:///` link to the generated PDF.
2. A concise summary of the 5 store totals, ratings, and the recommended winner.
3. Mode-specific next step:
   - In **`turbo`, `fast`, or `medium` mode**: note that no carts were modified yet, and ask the user to confirm which store to fill (e.g., via `ask_question` with the recommended store first). Once confirmed, dispatch/resume **only that store's subagent** to populate the live cart, verify cart-level promos, live stock, & delivery fee, and save `רשימת_קניות_<YYYY_MM_DD>` without proceeding to checkout.
   - In **`slow` mode**: confirm that all carts were saved as `רשימת_קניות_<YYYY_MM_DD>` without proceeding to checkout.
