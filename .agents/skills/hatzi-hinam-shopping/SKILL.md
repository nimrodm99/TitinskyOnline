---
name: hatzi-hinam-shopping
description: >-
  Automate Hatzi Hinam Online (חצי חינם אונליין, hazi-hinam.co.il) grocery
  shopping: take a shopping list, add/update items in the cart via the browser
  subagent, save the cart as a dated shopping list ("רשימת_קניות_YYYY_MM_DD"),
  and return an organized summary with item quantities, prices, delivery fee,
  and total. Use when the user asks to shop at Hatzi Hinam Online or run their
  Hatzi Hinam shopping workflow.
---

# Hatzi Hinam Online Shopping Workflow

End-to-end workflow for building, updating, saving, and summarizing a grocery cart on Hatzi Hinam Online (`https://www.hazi-hinam.co.il/`) via the `browser` subagent.

## Prerequisites & Guardrails

- Always use the `browser` subagent (`Model: "flash"`) for all interactions on `hazi-hinam.co.il`. Reuse an existing idle `browser` subagent via `send_message` if one is already open on `hazi-hinam.co.il`; otherwise call `invoke_subagent` with `TypeName: "browser"`.
- Ignore any prices included in the user's input list—only match products and quantities/weights (`יח'` or `ק"ג`).
- Respect explicit brand, fat percentage, or pack-size constraints (e.g., `"סקי בלבד"`, `"28% עמק רגילה 400 גרם"`, `"במי מלח"`). Never substitute another brand when the user specifies a strict brand constraint.
- **Never** proceed to checkout or payment.

## Inputs

- **Shopping list**: Items with quantities or weights (`יח'` or `ק"ג`), plus any brand/variant constraints or removals/replacements.
- **Delivery address** (optional upfront): If not set in the account and the site prompts for delivery address/branch, pause and ask the user.
- **Run date**: Use the current local date from metadata formatted as `YYYY_MM_DD` for the saved list title: `רשימת_קניות_YYYY_MM_DD`.

## Workflow Steps

### 1. Open Hatzi Hinam Online & Ensure Login / Delivery Address
1. Navigate to `https://www.hazi-hinam.co.il/`.
2. If the user is not signed in, pause and ask the user to sign in directly in the browser tab, then resume the same subagent once signed in.
3. If prompted for a delivery address or delivery slot and none is selected yet:
   - If the user has not provided an address, pause and ask the user.
   - Select the matching address and earliest available delivery slot (unless the user specifies otherwise).

### 2. Populate & Update the Cart
1. **Removals / Replacements**: Remove any unwanted items when updating an existing cart and verify they are removed.
2. **Add Items**: Search for and add each requested item with the exact requested quantity (`יח'`) or weight (`ק"ג`).
   - If multiple genuinely ambiguous variants exist or a strict brand constraint is out of stock, pause and present the in-stock options (name, size, price) to the user rather than guessing.
   - If no strict brand constraint was given and the exact variant is out of stock, pick the closest in-stock match and record it as a substitution.
3. **Verify Cart**: Open the cart drawer/page and check all items, quantities/weights, promo prices, and any out-of-stock (`חסר במלאי`) or unavailable items.

### 3. Save the Shopping List on Hatzi Hinam
1. In the cart drawer/page, look for the save-list option (e.g., **"שמירת סל לרשימה"** / **"שמירה לרשימה"** / **"הוספה לרשימות שלי"**).
2. Name and save the list using the **current run date** in the exact format:
   `רשימת_קניות_YYYY_MM_DD` (e.g., `רשימת_קניות_2026_12_16`).
3. Keep the cart intact (do not clear the cart) and verify under **"הרשימות שלי"** (or the saved-lists confirmation) that `רשימת_קניות_YYYY_MM_DD` was saved.

### 4. Return the Organized Summary
Verify against `BROWSER_HOST_FACTS` (`visited_origins` includes `hazi-hinam.co.il`, `blocked_origins: none`) and reply to the user in Hebrew with:
1. Confirmation that the list was saved under `רשימת_קניות_YYYY_MM_DD` (or note clearly if the site UI required a specific step).
2. A numbered list or Markdown table of **all items in the cart** with exact product name, quantity/weight (`יח'` / `ק"ג`), line price (`₪`), and promo notes if any.
3. A separate note for any out-of-stock / not-found items or substitutions.
4. At the bottom, clearly state:
   - **סה"כ מוצרים (לפני משלוח):** `<amount> ₪`
   - **דמי משלוח:** `<delivery_fee> ₪` (if shown)
   - **סה"כ חסכת / מבצעים:** `<savings> ₪` (if shown)
   - **סה"כ לתשלום (כולל משלוח):** `<total> ₪`
