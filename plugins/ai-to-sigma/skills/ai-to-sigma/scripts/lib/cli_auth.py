"""Read a Sigma CLI profile's org and API host, and get a token, without printing the token.

The Sigma CLI (`sigma`, Sigma Computing's CLI) prints `sigma auth status` as `Key: value`
lines whatever `-f` says, and `sigma auth token` as the bare token.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Any

# Variables that would make a script or the CLI use other credentials than the profile's.
OVERRIDES = ("SIGMA_API_TOKEN", "SIGMA_BASE_URL", "SIGMA_CLIENT_ID", "SIGMA_CLIENT_SECRET", "SIGMA_AUTH_MODE")


def parse_status(text: str) -> dict[str, Any]:
    """Parse `sigma auth status` output into {profile, org_url, org, api_host, ok, auth}."""
    fields = {}
    for line in text.splitlines():
        m = re.match(r"\s*([A-Za-z ]+):\s+(.*\S)\s*$", line)
        if m:
            fields[m.group(1).strip().lower()] = m.group(2)
    org_url = fields.get("org url", "")
    org = org_url.rstrip("/").rsplit("/", 1)[-1] if org_url else ""
    host = fields.get("api host") or fields.get("base url", "")
    host = re.sub(r"^https?://", "", host).rstrip("/")
    auth = fields.get("auth", "")
    return {"profile": fields.get("profile", ""), "org_url": org_url, "org": org, "api_host": host,
            "auth": auth, "ok": auth.upper().startswith("OK")}


def clean_env() -> dict[str, str]:
    env = dict(os.environ)
    for k in OVERRIDES:
        env.pop(k, None)
    return env


def _check_profile(profile: str) -> str:
    if not profile or profile.startswith("-") or len(profile) > 128:
        raise ValueError(f"Invalid Sigma CLI profile name {profile!r}.")
    return profile


def profile_status(profile: str) -> dict[str, Any]:
    _check_profile(profile)
    r = subprocess.run(["sigma", "auth", "status", "-p", profile], capture_output=True, text=True,
                       env=clean_env(), timeout=60)
    st = parse_status(r.stdout + "\n" + r.stderr)
    if r.returncode != 0 and not st["auth"]:
        st["auth"] = (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "failed"
    return st


def profile_token(profile: str) -> str:
    _check_profile(profile)
    r = subprocess.run(["sigma", "auth", "token", "-p", profile], capture_output=True, text=True,
                       env=clean_env(), timeout=60)
    tok = r.stdout.strip()
    if r.returncode != 0 or len(tok) < 100 or " " in tok:
        raise RuntimeError(f"`sigma auth token -p {profile}` did not return a token (exit {r.returncode}).")
    return tok
