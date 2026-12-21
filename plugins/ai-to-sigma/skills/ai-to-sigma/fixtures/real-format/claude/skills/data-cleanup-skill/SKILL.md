---
name: data-cleanup-skill
description: Cleans tabular exports and reports on what changed. Use when the user shares a CSV or spreadsheet that needs deduplication or type fixes.
license: Apache-2.0
compatibility: Requires Python 3.11 and network access to the package index
allowed-tools: Bash(python3:*) Read Write
metadata:
  author: example-org
  version: "1.2"
---

# Data cleanup

1. Read `references/rules.md` for the cleanup rules.
2. Run `scripts/clean.py <input.csv>` to produce the cleaned file.
3. Summarize what changed, using the template in `assets/report-template.md`.
