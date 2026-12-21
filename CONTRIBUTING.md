# Contributing

Most useful right now:
- **Real export samples** (scrubbed): Compliance API custom GPT configs, Copilot Studio
  clones, Gemini Enterprise agent captures. Add them under
  `plugins/ai-to-sigma/skills/ai-to-sigma/fixtures/` with a test.
- **Reader fixes** when a vendor changes its export format (they changed several times in 2026).
- **New pitfalls** found while building in Sigma: add them to `refs/dashboards.md` or
  `refs/instruction-rewrite.md` with the fix.

Run the tests before opening a pull request. Never commit customer data or credentials.
