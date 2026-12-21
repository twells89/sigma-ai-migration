#!/usr/bin/env python3
"""Run a script with Sigma credentials from a Sigma CLI profile. Never prints the token.

The REST scripts here read SIGMA_BASE_URL and SIGMA_API_TOKEN. This gets both from a
signed-in Sigma CLI profile (`sigma auth login` creates one; run it yourself, it's
interactive), checks the profile points at the org you expect, and runs your command with
them set. Client-credential variables from your shell are removed so they can't send the
request to a different org.

Usage:
  python3 scripts/sigma-env.py --profile "<profile>" --expect-org <org-slug>          # check only
  python3 scripts/sigma-env.py --profile "<profile>" --expect-org <org-slug> -- \\
      python3 scripts/add-agent-tools.py --workbook-id <id> --agent "<agent>" --tools-file t.json

<org-slug> is the part of the workbook URL after the host: app.sigmacomputing.com/<org-slug>/...
If the profile points anywhere else, or isn't signed in, nothing runs.
The token lasts about an hour; rerun for a fresh one.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import cli_auth  # noqa: E402


def main() -> int:
    argv = sys.argv[1:]
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True, help="Sigma CLI profile name")
    ap.add_argument("--expect-org", required=True, help="org slug the profile must point at")
    a = ap.parse_args(argv)

    if not shutil.which("sigma"):
        raise SystemExit("The Sigma CLI (`sigma`) isn't installed; use sigma-api › scripts/get-token.sh instead.")
    st = cli_auth.profile_status(a.profile)
    print(f"Profile '{a.profile}': org {st['org'] or '?'} ({st['org_url'] or '?'}), API host {st['api_host'] or '?'}, "
          f"auth {st['auth'] or '?'}", file=sys.stderr)
    if st["org"].lower() != a.expect_org.lower():
        raise SystemExit(f"Stopping: the profile points at org '{st['org']}', not '{a.expect_org}'.")
    if not st["ok"] or not st["api_host"]:
        raise SystemExit(f"Stopping: profile '{a.profile}' isn't signed in. Run `sigma auth login -p \"{a.profile}\"`.")
    if not cmd:
        return 0
    env = cli_auth.clean_env()
    env["SIGMA_BASE_URL"] = "https://" + st["api_host"]
    env["SIGMA_API_TOKEN"] = cli_auth.profile_token(a.profile)
    os.execvpe(cmd[0], cmd, env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
