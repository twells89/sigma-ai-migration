# Artifact corpus (workstream C1)

Fifteen chat-style dashboard artifacts used to test chart detection, dataset extraction and
`scripts/compare-values.py`. Each has a `.sql` file with the query a live run would use to
recompute its data from the Plugs sample table
`RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA`.

**The values in the artifacts are not current.** The sample data rolls forward, so for a live check
re-run each `.sql` and replace the artifact's data (or compare against the fresh result). Do not
treat any number here as a Plugs fact.

The `.sql` files use the table's real columns (checked live, December 2026). Changes made then:

- Revenue is `PRICE * QUANTITY`, cost `COST * QUANTITY`, profit their difference; region is
  `STORE_REGION`; the date is the timestamp column `DATE`.
- Date ranges are half-open (`>= start AND < next day`): `BETWEEN` on a timestamp drops the last day.
  `12`'s timestamps are truncated to the day before formatting.
- `02` maps video to `TV & Home Theater` and mobile to `Smart Phones`; `09` uses `Bose®`.
- `08` takes the four brands of its first query from a subquery, not a fixed list.
- `05` breaks revenue ties by order number, so the five rows are the same on every run.
- `14` has no return flag or rating column, so `returns` and `rating` are stand-ins that keep nulls.
- `15` has no status column, so `PRODUCT_TYPE` stands in for the stage.

| File | Exercises |
|---|---|
| 01-monthly-line.jsx | Recharts line chart, two series, `YYYY-MM` string months |
| 02-stacked-grouped-bars.jsx | stacked bars (`stackId`) and grouped bars, two datasets |
| 03-pie-donut.jsx | pie and donut; `data` sits on `<Pie>`, not `<PieChart>` |
| 04-kpi-tiles.jsx | KPI tiles, no chart library, one dataset |
| 05-orders-table.html | plain HTML table filled from a script array, no chart |
| 06-price-scatter.jsx | scatter; `data` on `<Scatter>`, axes carry the keys |
| 07-filter-control.jsx | `<select>` filter, dataset inside `useState([...])` |
| 08-joined-datasets.jsx | two datasets joined in `useMemo` |
| 09-computed-topn.jsx | computed margin, top-5 via sort and slice |
| 10-top-brands-d3.html | D3 bars from a const array (no chart inventory expected) |
| 11-chartjs-orders.html | Chart.js bar and doughnut from one const array |
| 12-date-strings.jsx | ISO, US and timestamp strings |
| 13-formatted-strings.jsx | `"$1,234.50"` and `"12.5%"` strings |
| 14-nulls-and-nesting.jsx | nulls, `1.2e6`, negatives, datasets as an object keyed by name |
| 15-plotly-funnel.html | Plotly trace built from a const array |
