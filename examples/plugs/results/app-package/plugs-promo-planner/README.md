# App package: plugs-promo-planner

1. Open the app builder and start a new app.
2. Paste `prompt.md` as the prompt.
3. Upload `plugs-promo-planner.jsx` and `data-mapping.json`.
4. After the build, check every number against the mapped tables (Sigma MCP `query`).

## Notes
- Embedded arrays trimmed to sample rows: 1
- Gap: App UI code does not translate; package source + data mapping + prompt for the app builder (or rebuild as a Sigma data app).
- Gap: App makes network/model calls; those integrations must be re-created as Sigma actions or MCP connectors.
- If the app builder is not enabled for this org, keep this package: it is ready to run later, or use it as the brief for a manual Sigma data app build.
