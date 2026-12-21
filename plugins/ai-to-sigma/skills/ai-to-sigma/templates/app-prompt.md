Rebuild the attached app as a Sigma data app.

## What it is
{{purpose}}

Original: a {{framework}} app built in {{platform}} ({{source_file}}). Use the attached {{reference_files}} as the reference for layout, screens and behavior. Keep the workflow and the business rules; you don't need to copy the exact styling.

## Data: use live warehouse tables, not the embedded data
The attached source has data hardcoded into it. Treat any embedded rows as sample data only. Build on these tables instead (full mapping in `data-mapping.json`):
{{data_mapping}}

## Inputs and actions to keep
{{inputs}}

## Changes from the original
- Replace hardcoded values with the warehouse tables above.
- Where the original saved data in the browser (state, localStorage), use Sigma input tables so entries are shared and kept.{{vendor_changes}}

## Leave out
{{leave_out}}

## Done means
- Every number shown comes from the mapped tables.
- Each input in the list above works and saves.
- {{acceptance}}
