# Data Quality Check

Use this skill when Claude is asked to check a dataset.

1. Use the Bash tool to run `python scripts/profile.py <file>` and read the JSON it prints.
2. Use the Read tool to open references/rules.md.
3. Report: row count, null rate per column, duplicate keys.
4. If null rate on any column exceeds 5%, mark it "Needs attention".
Do not modify the source file.
