"""Sigma workbook-agent tools in code-representation shape.

Shapes follow sigma-authoring › sigma-workbooks › reference/specification/agents.md.
Four kinds exist in the code representation; the MCP `build_workbook` SDK can only
create `action` tools (`add_agent_action`), so the other three must go through the
REST code-rep path (POST /v2/workbooks or PUT /v2/workbooks/{id}/contents).
"""
from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so the bearer token is never re-sent to another URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} refused", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirect)


def urlopen(req: urllib.request.Request, timeout: int = 120):
    return _OPENER.open(req, timeout=timeout)


def checked_base_url(raw: str) -> str:
    """SIGMA_BASE_URL must be https:// with a host: the token is sent to it."""
    base = (raw or "").strip().rstrip("/")
    if not base:
        return ""
    u = urllib.parse.urlparse(base)
    if u.scheme != "https" or not u.netloc or u.username or u.password:
        raise SystemExit(f"SIGMA_BASE_URL must be an https:// URL with a host (got {base!r}).")
    return base


ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def checked_id(value: str, what: str = "id") -> str:
    if not ID_RE.match(value or ""):
        raise SystemExit(f"{what} {value!r} is not a valid Sigma id (letters, digits, - and _ only).")
    return value

KINDS = {
    "action": {"required": ["toolId", "name", "description", "steps"], "optional": ["requiresApproval"]},
    "mcp-connector": {"required": ["toolId", "name", "connectorId"], "optional": ["description"]},
    "warehouse-agent": {"required": ["toolId", "connectionId", "path"], "optional": ["description", "name"]},
    "search-service": {"required": ["toolId", "connectionId", "path"], "optional": ["description", "name"]},
}
MCP_BUILDABLE = {"action"}
WRITE_EFFECTS = {"insert-rows", "update-rows", "delete-rows", "upsert-rows"}


def validate_tools(tools: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Return (normalized_tools, errors, warnings)."""
    errors, warnings, out, seen = [], [], [], set()
    if not isinstance(tools, list):
        return [], ["tools must be a list"], []
    for i, t in enumerate(tools):
        where = f"tools[{i}]"
        if not isinstance(t, dict):
            errors.append(f"{where} must be an object")
            continue
        kind = t.get("kind")
        if kind not in KINDS:
            errors.append(f"{where}.kind '{kind}' must be one of {sorted(KINDS)}")
            continue
        spec = KINDS[kind]
        for f in spec["required"]:
            if t.get(f) in (None, "", []):
                errors.append(f"{where} ({kind}) is missing '{f}'")
        unknown = set(t) - set(spec["required"]) - set(spec["optional"]) - {"kind"}
        if unknown:
            warnings.append(f"{where} has fields the spec doesn't document: {sorted(unknown)} (left as is; "
                            "confirm with a dry run)")
        tid = t.get("toolId")
        if tid:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(tid)):
                errors.append(f"{where}.toolId '{tid}' should be letters, digits, '-' or '_'")
            if tid in seen:
                errors.append(f"{where}.toolId '{tid}' is used twice")
            seen.add(tid)
        if kind in ("warehouse-agent", "search-service") and t.get("path") is not None:
            if not (isinstance(t["path"], list) and 2 <= len(t["path"]) <= 3):
                errors.append(f"{where}.path must be a list like [DB, SCHEMA, NAME]")
        for f in ("connectorId", "connectionId", "toolId"):
            if isinstance(t.get(f), str) and t[f].startswith("<"):
                errors.append(f"{where}.{f} is still a placeholder ({t[f]}); fill in the real ID")
        if isinstance(t.get("path"), list) and any(str(x).startswith("<") for x in t["path"]):
            errors.append(f"{where}.path is still a placeholder; fill in the real path")
        nt = dict(t)
        if kind == "action":
            steps = t.get("steps") or []
            if any(isinstance(s, dict) and s.get("kind") == "sequence" for s in steps):
                warnings.append(f"{where} references an action sequence: it must already exist in the workbook "
                                "(sequences can't be authored in code rep)")
            writes = any(isinstance(s, dict) and s.get("effect") in WRITE_EFFECTS for s in steps)
            if writes and "requiresApproval" not in t:
                nt["requiresApproval"] = True
                warnings.append(f"{where} writes data; set requiresApproval: true")
            if writes and t.get("requiresApproval") is False:
                errors.append(f"{where} writes data with requiresApproval: false; writes must ask first")
        out.append(nt)
    return out, errors, warnings


def read_warnings(resp: dict[str, Any]) -> list[str]:
    """Features the GET dropped from the code representation.

    The live GET /v2/workbooks/{id}?includeContents=true returns a top-level `warnings`
    list (e.g. {"summary": "Dropping series style on element `x`: not yet supported by the
    API."}) and omits the key when nothing was dropped. A PUT of that body deletes what was
    dropped, so any warning blocks --apply unless a person has checked (--force).
    """
    out = []
    for w in resp.get("warnings") or []:
        if isinstance(w, dict):
            out.append(str(w.get("summary") or w.get("message") or w))
        else:
            out.append(str(w))
    return out


def existing_tools(get_response: dict[str, Any]) -> list[dict[str, Any]]:
    """Non-action tools already attached to agents in one workbook GET response.

    There is no public API that lists MCP connectors (their inodes are type `mcpConnector`,
    which /v2/files refuses), so the practical source of a real connectorId, or of a
    warehouse-agent / search-service path, is an agent someone already wired up in the UI.
    """
    out = []
    for a in (get_response.get("contents") or {}).get("agents") or []:
        for t in a.get("tools") or []:
            if t.get("kind") != "action":
                out.append({"workbookId": get_response.get("workbookId"), "workbook": get_response.get("name"),
                            "agent": a.get("name") or a.get("id"), "tool": t})
    return out


def _norm_formula(f: Any) -> Any:
    # POST stores [T/RAW_NAME] as [T/Display Name]; compare case- and underscore-blind.
    return f.lower().replace("_", " ") if isinstance(f, str) else f


# Keys Sigma adds to elements on write (live test 2026-12-22: tables gain "order").
SERVER_ADDED_ELEMENT_KEYS = {"order"}


def compare_readback(sent: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """Differences between the `contents` sent (PUT/POST) and the `contents` read back.

    Agents (and their tools) must match exactly. Elements are compared by id, with column
    formulas compared loosely (Sigma rewrites raw column names to display names). Returns
    a list of problems; empty means the readback matches.
    """
    import json
    problems = []
    canon = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
    s_agents = {a.get("id"): a for a in sent.get("agents") or []}
    g_agents = {a.get("id"): a for a in got.get("agents") or []}
    for aid, a in s_agents.items():
        b = g_agents.get(aid)
        if b is None:
            problems.append(f"agent {aid} missing after write")
            continue
        for k in sorted(set(a) | set(b)):
            if canon(a.get(k)) != canon(b.get(k)):
                problems.append(f"agent {aid}: '{k}' differs after write")
    s_el = {e.get("id"): e for e in sent.get("elements") or []}
    g_el = {e.get("id"): e for e in got.get("elements") or []}
    for eid in sorted(set(s_el) - set(g_el)):
        problems.append(f"element {eid} missing after write")
    for eid in sorted(set(s_el) & set(g_el)):
        a, b = dict(s_el[eid]), dict(g_el[eid])
        ac, bc = a.pop("columns", None), b.pop("columns", None)
        if ac is not None or bc is not None:
            norm = lambda cols: [(c.get("id"), _norm_formula(c.get("formula"))) for c in cols or []]  # noqa: E731
            if norm(ac) != norm(bc):
                problems.append(f"element {eid}: columns differ after write")
        for k in sorted(set(a) | set(b)):
            if k in SERVER_ADDED_ELEMENT_KEYS and k not in a:
                continue
            if canon(a.get(k)) != canon(b.get(k)):
                problems.append(f"element {eid}: '{k}' differs after write")
    for k in ("pages", "layout"):
        sv, gv = sent.get(k), got.get(k)
        if isinstance(sv, str) and isinstance(gv, str):  # Sigma appends a newline to layout
            sv, gv = sv.strip(), gv.strip()
        if k in sent and canon(sv) != canon(gv):
            problems.append(f"'{k}' differs after write")
    return problems


def element_kind(el: dict[str, Any]) -> str:
    """An element's kind for the safe-list check. A linked input table is reported as
    `input-table:linked`: it is `kind: input-table` in code rep, but its rows are keyed to a
    parent table, which a plain input table's PUT test doesn't cover."""
    kind = str(el.get("kind"))
    if kind == "input-table" and (el.get("source") or {}).get("kind") == "linked":
        return "input-table:linked"
    return kind


def manifest_tool_entries(contents: dict[str, Any], agent_id: str) -> list[dict[str, str]]:
    """{toolId, kind} for every tool now on the agent (not only the ones a run added)."""
    agent = next((a for a in contents.get("agents") or [] if a.get("id") == agent_id), {})
    return [{"toolId": t["toolId"], "kind": t["kind"]} for t in agent.get("tools") or []]


def needs_code_rep(tools: list[dict[str, Any]]) -> bool:
    return any(t.get("kind") not in MCP_BUILDABLE for t in tools)


def tools_section(tools: list[dict[str, Any]]) -> str:
    """Instruction lines naming each tool with the @tool("toolId") reference syntax."""
    if not tools:
        return ""
    # Sigma renders @tool("id") as the tool's name (for warehouse-agent / search-service: the last
    # part of its path), so the line adds the description, not the name again ("GitHub: GitHub").
    lines = ["## Tools available"]
    for t in tools:
        desc = (t.get("description") or "").strip()
        lines.append(f'- @tool("{t["toolId"]}")' + (f": {desc}" if desc and desc != t.get("name") else ""))
    return "\n".join(lines)


def merge_agent_tools(contents: dict[str, Any], agent_ref: str, tools: list[dict[str, Any]],
                      add_tool_section: bool = True,
                      data_sources: list[str] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Add/replace tools on one agent in a workbook `contents` dict. Returns (new_contents, summary).

    agent_ref matches an agent's id or name. Tools with an existing toolId are replaced.
    Nothing else in contents is touched.
    """
    import copy
    new = copy.deepcopy(contents)
    agents = new.get("agents") or []
    match = [a for a in agents if a.get("id") == agent_ref or a.get("name") == agent_ref]
    if len(match) != 1:
        names = [f"{a.get('id')} ({a.get('name')})" for a in agents]
        raise ValueError(f"Agent '{agent_ref}' matched {len(match)} agents; available: {names}")
    agent = match[0]
    existing = {t.get("toolId"): t for t in agent.get("tools") or []}
    added, replaced = [], []
    for t in tools:
        (replaced if t["toolId"] in existing else added).append(t["toolId"])
        existing[t["toolId"]] = t
    agent["tools"] = list(existing.values())
    # A tool that writes should be able to read its target back ("post-action truth"):
    # add those elements to the agent's dataSources.
    added_sources = []
    if data_sources:
        ids = {e.get("id") for e in new.get("elements") or []}
        have = {d.get("elementId") for d in agent.get("dataSources") or []}
        for eid in data_sources:
            if eid not in ids:
                raise ValueError(f"--data-source '{eid}' is not an element in this workbook")
            if eid not in have:
                agent.setdefault("dataSources", []).append({"kind": "table", "elementId": eid})
                added_sources.append(eid)
    if add_tool_section:
        instr = agent.get("instructions") or ""
        instr = re.sub(r"\n?## Tools available\n(?:- @tool\(.*\n?)*", "\n", instr).rstrip()
        agent["instructions"] = instr + "\n" + tools_section(agent["tools"])
    return new, {"agent": agent.get("id"), "added": added, "replaced": replaced,
                 "total_tools": len(agent["tools"]), "added_sources": added_sources}
