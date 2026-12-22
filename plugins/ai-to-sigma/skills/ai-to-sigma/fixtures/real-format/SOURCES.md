# Real-format fixtures: sources and notes

Every fixture here follows a vendor's published format. IDs, names, URLs and
tenants are fictional placeholders (`example.com`, `g-EXAMPLE001`, `asst_example_01`
style, no hex UUIDs). Content is rewritten, not copied wholesale; structure and
field names come from the sources below. "Docs silent" means the vendor documents
the feature but not an export JSON for it, so the shape here is the repo's own
tolerant hand-capture shape (see `refs/sources/*.md`).

How the sources were read (the vendor doc sites were not reachable from the build
sandbox, so the same documents were read from their public GitHub sources):

| Short name | Where it was read |
|---|---|
| M365-DA-SCHEMA | https://github.com/MicrosoftDocs/m365copilot-docs, `docs/declarative-agent-manifest-1.0.md` ... `-1.9.md` (published at learn.microsoft.com/microsoft-365-copilot/extensibility/declarative-agent-manifest-1.9) |
| M365-DA-SAMPLES | same repo, `docs/includes/sample-manifests/declarative-agent-sample-manifest-1.X.json` and `plugin-sample-manifest-2.4.json` |
| ATK-TEMPLATE | https://github.com/OfficeDev/microsoft-365-agents-toolkit, `packages/fx-core/tests/plugins/resource/daTemplate/da-no-action-test-template/appPackage/` (`declarativeAgent.json`, `instruction.txt`, `manifest.json`) |
| MCS-CLONE | https://github.com/pnp/copilot-pro-dev-samples, `samples/mcs-EduCoach/src/EduCoach` and `samples/mcs-finance-statement-agent/src/copilot-studio-agent` (Copilot Studio VS Code extension clone layout) |
| MCS-SETTINGS | https://github.com/microsoft/CopilotStudioSamples, `extensibility/copilotstudio-protocol-clients/agent/A2A MCP Sample` (`settings.mcs.yml`, `agent.sync.yaml`, `capabilities/knowledge/*.mcs.yml`) |
| MCS-SOLUTION | same repo, `authoring/solutions/account-contact-lookup/sourcecode` (`solution.xml`, `customizations.xml`, `bots/`, `botcomponents/<schema>.<kind>.<name>/{botcomponent.xml,data}`) |
| AGENT-SKILLS | https://github.com/agentskills/agentskills, `docs/specification.mdx` (frontmatter fields, directory layout) |
| ANTHROPIC-SKILLS | https://github.com/anthropics/skills, `skills/`, `template/SKILL.md`, `skills/web-artifacts-builder/SKILL.md` |
| CLAUDE-PLUGINS | https://github.com/anthropics/claude-plugins-official, `plugins/example-plugin` (flat `.mcp.json`, `commands/`, `skills/`) and `external_plugins/*` (`mcpServers`-wrapped `.mcp.json`, stdio and http servers) |
| CLAUDE-ARTIFACTS-HELP | https://support.claude.com/en/articles/9487310-what-are-artifacts-and-how-do-i-use-them (artifact kinds and export formats) |
| COOKBOOK-ACTIONS | https://github.com/openai/openai-cookbook, `examples/chatgpt/gpt_actions_library/` (custom GPT instructions, OpenAPI 3.1 action schemas, auth choices: none, API key, OAuth) |
| GDA-NOTEBOOK | https://github.com/GoogleCloudPlatform/generative-ai, `agents/gemini_data_analytics/intro_gemini_data_analytics_http.ipynb` (DataAgent create payload: `data_analytics_agent.published_context`, `datasource_references` for `bq`, `looker`, `studio`) |

## ChatGPT (`chatgpt/`)

OpenAI's Compliance API and GPT editor docs (platform.openai.com) were not
reachable. COOKBOOK-ACTIONS documents what goes *into* a GPT (instructions text,
conversation starters, OpenAPI action schema, the three auth choices) but not a
JSON export of the GPT, so **the container shape is docs-silent**: the field names
are the ones the reader and `refs/sources/chatgpt.md` already tolerate.

| Fixture | Source / notes |
|---|---|
| `github-review-gpt/` (gpt.json + openapi.yaml) | COOKBOOK-ACTIONS `gpt_action_github.md`: instructions and OpenAPI shape, bearer auth. `authentication` key on the action is docs-silent (named after the editor's Authentication panel). |
| `calendar-oauth-gpt.json` | COOKBOOK-ACTIONS `gpt_action_google_calendar.md`: OAuth action (authorization URL, token URL, scope). Export key names docs-silent. |
| `crm-apikey-gpt.json` | COOKBOOK-ACTIONS (Salesforce/Jira entries): API key with custom header, plus an action with no auth. Export key names docs-silent. |
| `mixed-knowledge-gpt/` | Knowledge upload types are listed in OpenAI's help center (not reachable); file types chosen to cover every reader class. One file is listed in config but absent from the folder on purpose. |
| `capabilities-all-gpt.json` | Browsing, code interpreter and image generation tools as `tools: [{"type": ...}]`; shape from `refs/sources/chatgpt.md` (docs-silent). |
| `no-capabilities-gpt.json` | Same, empty tools and starters. |
| `workspace-shared-gpt.json` | Workspace sharing as a plain string. Docs silent on the sharing field in exports; `sharing` is a key the reader already looks up. |
| `recipients-shared-gpt.json` | Sharing as a recipient list (example.com addresses). Docs silent. |
| `gizmo-wrapper-gpt.json` | Config nested under a `gizmo` container, `prompt_starters` for starters. Docs silent; the reader tolerates both. |
| `empty-instructions-gpt.json` | A GPT shell with empty instructions and a `{ "text": ... }` starter. |

## Claude (`claude/`)

Skills and plugins follow AGENT-SKILLS and ANTHROPIC-SKILLS / CLAUDE-PLUGINS.
The Agent Skills spec lists `name`, `description`, `license`, `compatibility`,
`metadata` (nested map), `allowed-tools`.

| Fixture | Source / notes |
|---|---|
| `skills/data-cleanup-skill/` | AGENT-SKILLS directory layout (`scripts/`, `references/`, `assets/`, nested folders) and all optional frontmatter fields. |
| `skills/minimal-skill/` | AGENT-SKILLS minimal example. |
| `skills/no-frontmatter-skill/` | A project's instructions wrapped as SKILL.md with no frontmatter (`refs/sources/claude.md` tip). |
| `skills/folded-description-skill/` | YAML folded (`>`) description, valid YAML. |
| `skills/connector-heavy-skill/` | Instruction text naming connectors, web search and an email address. |
| `plugins/multi-skill-plugin/` | CLAUDE-PLUGINS: `.claude-plugin/plugin.json`, `mcpServers`-wrapped `.mcp.json` with http, sse and stdio servers, two skills. |
| `plugins/flat-mcp-plugin/` | CLAUDE-PLUGINS `example-plugin`: flat `.mcp.json`, plus `commands/`, `agents/` and `hooks/hooks.json` (documented plugin components). `author` as a string is accepted by the plugin tooling; docs for the string form not located. |
| `plugins/mcp-only-plugin/` | CLAUDE-PLUGINS `external_plugins/playwright` (stdio) and a remote http server. |
| `plugins/skills-only-plugin/` | Plugin with skills and a reference file, no connectors. |
| `artifacts/recharts-sales-dashboard.jsx` | React + Recharts artifact (ANTHROPIC-SKILLS web-artifacts-builder describes the React artifact stack). Docs silent on exact artifact source files; this is what copying code out of a chat gives (`refs/sources/claude.md`). |
| `artifacts/chartjs-react-usage.jsx` | React with `react-chartjs-2` components. |
| `artifacts/chartjs-plain.html`, `d3-bubbles.html` | HTML artifacts loading Chart.js and D3 from a CDN. |
| `artifacts/static-table.html` | CLAUDE-ARTIFACTS-HELP lists "documents", "dashboards" and "single-page websites"; plain HTML table. |
| `artifacts/status-badge.svg` | CLAUDE-ARTIFACTS-HELP mentions SVG images. |
| `artifacts/flow.mmd` | CLAUDE-ARTIFACTS-HELP lists "diagrams and flowcharts". Docs silent on the file extension a Mermaid artifact exports with; `.mmd` is Mermaid's own convention. |
| `artifacts/expense-form.jsx`, `model-call-widget.jsx` | Interactive React artifacts (form state; a `window.claude` call). |

## Microsoft Copilot (`copilot/`)

| Fixture | Source / notes |
|---|---|
| `declarative-agent/v1.0` ... `v1.9` (9 fixtures: 1.0, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9) | M365-DA-SAMPLES, one per published schema version (there is no 1.1). Placeholders replace the sensitivity label, worker agent and Teams channel identifiers. Each folder also holds the API plugin manifest (plugin schema 2.4 sample) that `actions[].file` points to. |
| `declarative-agent/minimal-required-fields/` | M365-DA-SCHEMA 1.9 "required fields" example (no `$schema`, no capabilities). |
| `declarative-agent/app-package-file-instructions/` | ATK-TEMPLATE: Teams app `manifest.json`, `declarativeAgent.json` with `"instructions": "$[file('instruction.txt')]"` and no `$schema`. |
| `declarative-agent/file-instructions-missing/` | Same, with `instruction.txt` absent from the export. |
| `declarative-agent/scoped-capabilities/` | M365-DA-SCHEMA 1.5: capabilities with scoping properties (`sites`, `items_by_url`, `connections`, `folders`, `models`), plus an unknown capability name. |
| `copilot-studio/clone-mcs-yml/agent/` | MCS-CLONE: real `agent.mcs.yml`, `settings.mcs.yml`, `topics/*.mcs.yml`, `actions/*.mcs.yml`, `knowledge/*.mcs.yml` (SharePoint pointer), `connectionreferences.mcs.yml`. |
| `copilot-studio/clone-mcs-yaml/field-ops-agent/` | The `.mcs.yaml` spelling the repo's own `refs/sources/copilot.md` documents, with real knowledge files. Docs/community disagree on the extension. |
| `copilot-studio/clone-settings-instructions/` | MCS-SETTINGS: instructions only under `configuration.agentSettings.instructions.segments` in `settings.mcs.yml`; no `agent.mcs.yml`. |
| `copilot-studio/solution-export/LookupSolution/` and `LookupSolutionZip.zip` | MCS-SOLUTION: unpacked solution export; instructions live in `botcomponents/<schema>.gpt.default/data`. The zip is the same tree. |

## Google Gemini (`gemini/`)

ai.google.dev was not reachable. Gemini skills use the Agent Skills format
(AGENT-SKILLS); `refs/sources/gemini.md` says Gems become SKILL.md zips.

| Fixture | Source / notes |
|---|---|
| `skills/expense-checker-skill.zip`, `tone-guide-skill.zip`, `nested-zip-skill.zip` | AGENT-SKILLS layout in a zip; the last also carries a `__MACOSX` entry. |
| `agents/enterprise-agent-capture.json` | Gemini Enterprise no-code agents: **no documented export** (`refs/sources/gemini.md`); this is the repo's hand-built JSON config. |
| `data-agents/bq-snake-case.json` | GDA-NOTEBOOK create payload (`data_analytics_agent.published_context`, `datasource_references.bq.table_references`, `system_instruction`, `options.analysis.python.enabled`). |
| `data-agents/bq-camel-case.json` | Same agent in proto3-JSON camelCase (`dataAnalyticsAgent`, `tableReferences`, `projectId`). The notebook's `bq` datasource cell uses camelCase keys; the API accepts both spellings. A captured response was not available, so this is the camelCase equivalent, not a recorded response. |
| `data-agents/bq-published-context-only.json` | A bare `published_context` object, as `refs/sources/gemini.md` describes for the data-agent-deployer sample. |
| `data-agents/looker-datasource.json`, `looker-studio-datasource.json` | GDA-NOTEBOOK Looker (`explore_references`) and Looker Studio (`studio_references`) datasource cells. |
| `data-agents/a2a-agent-card.json` | A2A agent card fields (`protocolVersion`, `skills`, `url`); gemini.md says these are recorded as `interop`. |
