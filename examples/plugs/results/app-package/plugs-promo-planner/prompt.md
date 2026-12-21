Rebuild the attached app as a Sigma data app.

## What it is
Merchandisers try a discount per product family and see the projected margin before committing to a promo plan.

Original: a react app built in claude (plugs-promo-planner.jsx). Use the attached source as the reference for layout, screens and behavior. Keep the workflow and the business rules; you don't need to copy the exact styling.

## Data: use live warehouse tables, not the embedded data
The attached source has data hardcoded into it. Treat any embedded rows as sample data only. Build on these tables instead (full mapping in `data-mapping.json`):
- `families` → `RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA` (connection `<SAMPLE_DATABASE_CONNECTION_ID>`): family → PRODUCT_FAMILY, revenue → SUM(PRICE * QUANTITY) by PRODUCT_FAMILY, margin → SUM((PRICE - COST) * QUANTITY) / SUM(PRICE * QUANTITY) by PRODUCT_FAMILY

## Inputs and actions to keep
- Discount % per product family (0–50)
- Projected margin per family, recalculated as the discount changes, shown in red when negative
- Save plan, stored so the team sees the same plan
- Suggest a promo button that asks AI for one promo idea

## Changes from the original
- Replace hardcoded values with the warehouse tables above.
- Where the original saved data in the browser (state, localStorage), use Sigma input tables so entries are shared and kept.
- The original calls an API or the chat model directly. Re-create those calls as Sigma actions or an agent tool; do not embed keys.

## Leave out
- Browser-only storage (use an input table instead)

## Done means
- Every number shown comes from the mapped tables.
- Each input in the list above works and saves.
- Changing a family's discount updates its projected margin, and a saved plan is visible to another user.
