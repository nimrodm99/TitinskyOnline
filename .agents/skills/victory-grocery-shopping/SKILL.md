---
name: victory-grocery-shopping
description: >-
  Automate grocery shopping on Victory Online (ויקטורי אונליין, victoryonline.co.il)
  using the browser subagent: take a shopping list, add all items to the cart,
  save the cart as a dated shopping list ("רשימת_קניות_YYYY_MM_DD"), and return
  an organized summary table with item quantities, prices, delivery fee, and total.
  Use when the user asks to shop at Victory Online, run their Victory grocery
  shopping workflow, or add a shopping list to Victory and save it.
---

# Victory Online Grocery Shopping

End-to-end workflow for fulfilling a grocery list on `https://www.victoryonline.co.il/` via the `browser` subagent, saving the cart as a dated list on the site, and reporting a complete itemized price breakdown.

## Inputs

- **Shopping list**: Items with quantities or weights (e.g., `2 יח'`, `1.5 ק"ג`). Ignore any prices included in the user's input list—only match products and quantities/weights.
- **Delivery address** (optional upfront): If not provided and the site prompts for delivery details, pause and ask the user.
- **Run date**: Use the current local date from metadata formatted as `YYYY_MM_DD` for the saved list title: `רשימת_קניות_YYYY_MM_DD`.

## Workflow Steps

### 1. Open Victory Online & Set Delivery Details
- Delegate browser actions to the `browser` subagent (reuse an existing idle `browser` subagent via `send_message` if one is already open on `victoryonline.co.il`; otherwise call `invoke_subagent` with `TypeName: "browser"`).
- Navigate to `https://www.victoryonline.co.il/`.
- **Login**: If the user is not logged in, pause and ask the user to sign in directly in the browser tab.
- **Delivery address & slot**: If the delivery modal ("רוצים משלוח עד הדלת?") appears (or if the cart shows "לאן שולחים?" without a selected slot):
  - If the user has not provided an address yet, pause and ask the user for their delivery address (or branch for self-pickup).
  - Enter the address, select the matching autocomplete suggestion, click **"המשך"**, and select the earliest available delivery slot (unless the user specifies otherwise).

### 2. Add All Items to the Cart
- For each item in the shopping list:
  - Search for and add the exact or closest matching product with the requested quantity or weight.
  - Respect any explicit brand/variant constraints from the user (e.g., "סקי בלבד", "במי מלח", "28%").
  - Do **not** duplicate items already in the cart if resuming an existing session.
  - Do **not** proceed to checkout or payment.
- Track any items **not found** in the catalog (collect close alternatives if available) and any **closest-match substitutions** (e.g., loose vs. packaged produce).

### 3. Save the Cart as a Dated Shopping List
- In the cart drawer, open the three-dots menu and click **"שמירה לרשימה"** ("שמירת העגלה לרשימה").
- Create and save a new list titled exactly:
  `רשימת_קניות_<YYYY_MM_DD>` (using the current local date, e.g., `רשימת_קניות_2026_12_16`).
- Verify the on-screen confirmation **"העגלה נשמרה בהצלחה"** while keeping the cart intact (do not clear the cart).

### 4. Inspect Cart & Return Organized Summary
- Read the full cart drawer item-by-item and verify against `BROWSER_HOST_FACTS` (`visited_origins` includes `https://www.victoryonline.co.il`, `blocked_origins: none`).
- Reply to the user in Hebrew with:
  1. A Markdown table of **all items in the cart**: `# | מוצר | כמות / משקל | מחיר` (including applied promo notes).
  2. **סה"כ מוצרים** (products subtotal and promo savings if shown).
  3. **דמי משלוח** (delivery fee, address, and selected delivery slot).
  4. **סה"כ לתשלום כולל משלוח** (and club/MAX member total if displayed).
  5. Confirmation that the list was saved on the site under `רשימת_קניות_<YYYY_MM_DD>`.
  6. Any items not found in the catalog (with suggested alternatives) or close-match substitutions.
