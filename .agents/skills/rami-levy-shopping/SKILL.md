---
name: rami-levy-shopping
description: >-
  Automate Rami Levy Online (רמי לוי אונליין, rami-levy.co.il) grocery shopping:
  take a shopping list, add/update items in the cart via the browser subagent,
  save the cart as a dated shopping list ("רשימת_קניות_YYYY_MM_DD"), and return
  an organized summary with item quantities, prices, delivery fee, and total.
  Use when the user asks to shop at Rami Levy Online, run their Rami Levy
  grocery shopping workflow, or add a shopping list to Rami Levy and save it.
---

# Rami Levy Online Shopping Workflow

End-to-end workflow for building, updating, saving, and summarizing a grocery cart on Rami Levy Online (`https://www.rami-levy.co.il/he/online/market`) via the `browser` subagent.

## Prerequisites & Guardrails

- Always use the `browser` subagent (`Model: "flash"`) for all interactions on `rami-levy.co.il`. Reuse an existing idle `browser` subagent via `send_message` if one is already open on `rami-levy.co.il`; otherwise call `invoke_subagent` with `TypeName: "browser"`.
- Ignore any prices included in the user's input list—only match products and quantities/weights (`יח'` or `ק"ג`).
- Respect explicit brand, fat percentage, or pack-size constraints (e.g., `"סקי בלבד"`, `"28% עמק רגילה 400 גרם"`, `"במי מלח"`). Never substitute another brand when the user specifies a strict brand constraint.
- **Never** proceed to checkout or payment.

## Inputs

- **Shopping list**: Items with quantities or weights (`יח'` or `ק"ג`), plus any brand/variant constraints or removals/replacements.
- **Run date**: Use the current local date from metadata formatted as `YYYY_MM_DD` for the saved list title: `רשימת_קניות_YYYY_MM_DD`.

## Workflow Steps

### 1. Open Rami Levy Online & Ensure Login
1. Navigate to `https://www.rami-levy.co.il/he/online/market` (or `https://www.rami-levy.co.il`).
2. If the user is not signed in, pause and ask the user to sign in directly in the browser tab, then resume the same subagent once signed in.
3. If the delivery time modal (`בחירת מועד למשלוח`) pops up while adding items, dismiss it without forcing a slot unless the user specifies one.

### 2. Populate & Update the Cart (`הסל שלי`)
1. **Removals / Replacements**: Remove any unwanted items from `הסל שלי` when updating an existing cart and verify they are removed.
2. **Add Items**: Search for and add each requested item with the exact requested quantity (`יח'`) or weight (`ק"ג`).
   - If a product is only sold by weight (e.g., fresh chicken breast in `1 ק"ג` increments), add the closest matching weight and note it.
   - If an item has no strict brand constraint and the exact variant is out of stock, pick the closest in-stock match and record it as a substitution.
   - If a strict brand/variant constraint is out of stock, do **not** substitute another brand—report it clearly or ask the user.
3. **Verify Cart**: Open `הסל שלי` and check all items, quantities/weights, and any items marked `חסר במלאי` (out of stock).

### 3. Save the Shopping List on Rami Levy
1. In the `הסל שלי` cart drawer, click **`שמירת עגלה`** (`שמירת עגלה כרשימה`).
2. Enter the exact list title using the **current run date**:
   `רשימת_קניות_YYYY_MM_DD` (e.g., `רשימת_קניות_2026_12_16`).
3. Click **`שמירה לרשימה`** while keeping the cart intact (do not clear the cart).
4. Open **`הרשימות שלי`** from the cart drawer and verify that `רשימת_קניות_YYYY_MM_DD` is listed with the expected item count.

### 4. Read Live Cart & Return Organized Summary
Read the full live cart drawer (`הסל שלי`) item-by-item, verify against `BROWSER_HOST_FACTS` (`visited_origins` includes `https://www.rami-levy.co.il`, `blocked_origins: none`), and reply to the user in Hebrew with:
1. Confirmation that the list was saved under `רשימת_קניות_YYYY_MM_DD` in `הרשימות שלי`.
2. A numbered list (or Markdown table) of **all in-stock items in the cart** with exact product name, quantity/weight (`יח'` / `ק"ג`), and line price (`₪`).
3. A separate note for any **`חסר במלאי`** (out-of-stock) items in the cart (`0 ₪`, excluded from total) and any close-match substitutions.
4. At the bottom, clearly state:
   - **סכום המוצרים במלאי (ללא משלוח):** `<amount> ₪`
   - **מחיר המשלוח:** `<delivery_fee> ₪`
   - **סה"כ לתשלום:** `<total> ₪`
