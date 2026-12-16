---
name: shufersal-shopping
description: >-
  Automate Shufersal Online (shufersal.co.il) grocery shopping: take a shopping
  list, add/update items in the cart via the browser subagent, save the cart as
  a named list on Shufersal (רשימת_קניות_YYYY_MM_DD), and return an itemized
  summary with quantities, prices, delivery fee, and total. Use when the user
  asks to shop on Shufersal or run their Shufersal shopping workflow.
---

# Shufersal Online Shopping Workflow

Automates building, updating, saving, and summarizing a grocery cart on Shufersal Online (`https://www.shufersal.co.il/online/he/`).

## Prerequisites & Guardrails

- Always use the `browser` subagent (`Model: "flash"`) for all interactions on `shufersal.co.il`. Reuse the same subagent via `send_message` throughout the session.
- **Never** proceed to checkout or payment.
- **Never** guess when a product has multiple genuinely ambiguous variants (brand, pack size, fat %, organic vs. regular) or when an item is out of stock — pause and ask the user to choose from the in-stock options with sizes and prices.

## Steps

### 1. Receive the Shopping List
Collect the user's shopping list, including:
- Items and quantities/weights (e.g., `יח'` or `ק"ג`).
- Any brand, fat percentage, or size constraints (e.g., "סקי בלבד", "400 גרם 28%").
- Whether to start from the current cart, clear it, or first load the most recent order via **"הזמנה חוזרת"**.

### 2. Open Shufersal & Ensure Login
1. Open `https://www.shufersal.co.il/online/he/` in the `browser` subagent.
2. If the user is not signed in, pause and ask the user to sign in directly in the browser tab, then resume the same subagent once signed in.

### 3. Populate & Update the Cart (`הסל שלי`)
1. **Optional — Load Last Order:** If requested, navigate to personal area orders (`/online/he/my-account/personal-area/orders/online-orders`), open **"הזמנה חוזרת"** (`order-2-cart/<orderId>`), click **"בחר הכל"**, and click **"הוספה לסל"**. Note any items marked `"חסר במלאי"` (out of stock).
2. **Removals / Replacements:** Remove any unwanted items from **"הסל שלי"** and verify they are absent.
3. **Add Items:** Search for and add each requested item with the exact requested quantity or weight (`יח'` / `ק"ג`).
   - If multiple variants exist or an item is unavailable, pause and present the in-stock alternatives (name, brand, size/weight, price) to the user using `ask_question`, then add their selection.
4. **Verify Cart:** Open **"הסל שלי"** and verify every item, quantity/weight, price, delivery fee (`דמי שירות במשלוח`), savings (`סה"כ חסכת`), and total (`לתשלום`).

### 4. Save the Shopping List on Shufersal
1. In **"הסל שלי"**, click **"שמירה"** (`/online/he/my-account/personal-area/cart-2-wishlist`) to save the current cart as a shopping list without clearing the cart.
2. Name the list using the **current run date** in the exact format:
   `רשימת_קניות_YYYY_MM_DD` (e.g., `רשימת_קניות_2026_12_16`).
3. Verify under **"הרשימות שלי"** (`/online/he/wish-lists/main`) that `רשימת_קניות_YYYY_MM_DD` exists with the expected item count.

### 5. Return the Organized Summary
Respond to the user with:
1. Confirmation that the list was saved under `רשימת_קניות_YYYY_MM_DD` (and note any out-of-stock items that could not be added).
2. A numbered list of all items in the cart with **item name**, **quantity/weight**, and **price (`₪`)**.
3. At the bottom, clearly state:
   - **עלות משלוח (דמי שירות במשלוח):** `<amount> ₪`
   - **סה"כ חסכת:** `<amount> ₪` (if shown)
   - **סה"כ לתשלום (כולל משלוח):** `<total> ₪`
