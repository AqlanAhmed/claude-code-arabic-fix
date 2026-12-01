#!/usr/bin/env python3
"""Nightly dependency-vulnerability scan: normalise tool output, write
security-scan.json, and keep one GitHub issue per finding in sync.

Python standard library only (runs on the stock ubuntu runner). Same file in every repo
that has a security-scan workflow; change it in all of them together.

Two subcommands, run in two separate jobs so no dependency code ever runs next to the issue token:
  scan    raw tool output -> security-scan.raw.json (no network, no token; job has contents: read)
  issues  report -> security-scan.json, and with --sync the GitHub issues (job has issues: write,
          installs nothing, runs `python3 -I`). --sync is passed on the default branch only.

Inputs of `scan` (raw tool output, produced by the workflow):
  --osv FILE                      osv-scanner `scan source -r --format json`
  --npm-audit DIR=FILE            `npm audit --package-lock-only --json` run in DIR
  --pip-audit LOCKFILE=FILE       `pip-audit --format json` for the uv.lock at LOCKFILE
  --exit TOOL=CODE                the tool's exit status (0 and 1 are fine: 1 = findings)
Output: security-scan.json, schema_version 1 (araa-panel docs/security-scan-schema.md and
docs/security-scan.schema.json).

Exit status of `issues`: 0 when every tool ran and every issue action worked (findings alone do not
fail the job), 1 otherwise. A "partial" scan still creates and updates issues but never closes one,
so a broken scan cannot hide a vulnerability. A person who closes an issue as "not planned" (or
labels it `risk-accepted`) is never overridden.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1
SEVERITIES = ("critical", "high", "medium", "low", "unknown")
SEV_RANK = {s: i for i, s in enumerate(reversed(SEVERITIES))}  # unknown=0 ... critical=4
MARKER_RE = re.compile(r"<!-- security-scan:v1 (\{.*?\}) -->", re.S)
LABELS = {
    "security": ("d73a4a", "Dependency vulnerability found by the nightly security scan"),
    "severity:critical": ("b60205", "CVSS 9.0-10.0"),
    "severity:high": ("d93f0b", "CVSS 7.0-8.9"),
    "severity:medium": ("fbca04", "CVSS 4.0-6.9"),
    "severity:low": ("0e8a16", "CVSS 0.1-3.9"),
    "severity:unknown": ("c5def5", "Severity not published"),
    "risk-accepted": ("5319e7", "A person accepted this risk; the nightly scan will not reopen it"),
}
OK_EXIT_CODES = {0, 1}  # osv-scanner / npm audit / pip-audit: 1 means "vulnerabilities found"
MAX_NEW_ISSUES = 40


# --------------------------------------------------------------------------- helpers
def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm_name(eco: str, name: str) -> str:
    if eco.lower() == "pypi":
        return re.sub(r"[-_.]+", "-", name).lower()
    return name.lower()


VKEY_WIDTH = 8
PRERELEASE_RE = re.compile(
    r"^[-.+_]?(a|b|c|rc|alpha|beta|pre|preview|dev|canary|next)(?![A-Za-z])[.\d]*", re.I
)


def vkey(version: str | None) -> tuple[int, ...]:
    """Sortable key: numeric release parts, then 0 for a pre-release (2.0.0-beta.3 < 2.0.0) or 1."""
    m = re.match(r"v?(\d+(?:\.\d+)*)(.*)$", (version or "").strip())
    if not m:
        return (0,) * (VKEY_WIDTH + 1)
    nums = [int(x) for x in m.group(1).split(".")][:VKEY_WIDTH]
    nums += [0] * (VKEY_WIDTH - len(nums))
    rest = m.group(2)
    return (*nums, 0 if rest and PRERELEASE_RE.match(rest) else 1)


def severity_from_label(label: str | None) -> str:
    m = {
        "low": "low",
        "moderate": "medium",
        "medium": "medium",
        "high": "high",
        "critical": "critical",
    }
    return m.get((label or "").strip().lower(), "unknown")


SCORE_BANDS = ((9.0, "critical"), (7.0, "high"), (4.0, "medium"))


def severity_from_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    for floor, level in SCORE_BANDS:
        if score >= floor:
            return level
    return "low" if score > 0 else "unknown"


def worst(a: str, b: str) -> str:
    return a if SEV_RANK[a] >= SEV_RANK[b] else b


def canonical_id(ids: set[str]) -> str:
    for prefix in ("GHSA-", "CVE-"):
        hits = sorted(i for i in ids if i.startswith(prefix))
        if hits:
            return hits[0]
    return sorted(ids)[0]


def pick_fixed(installed: str, candidates: list[str]) -> str | None:
    """Smallest published fix above the installed version (numeric compare; best effort)."""
    above = [c for c in set(candidates) if vkey(c) > vkey(installed)]
    return min(above, key=vkey) if above else None


# --------------------------------------------------------------------------- parsers
RELEASE_RANGE_TYPES = {"ECOSYSTEM", "SEMVER"}


def osv_fixed_versions(vuln: dict, eco: str, name: str) -> list[str]:
    """Every `fixed` event the advisory lists for this package (other packages are skipped)."""
    fixes: list[str] = []
    for aff in vuln.get("affected", []):
        ap = aff.get("package") or {}
        if ap.get("ecosystem", "").lower() != eco.lower():
            continue
        if norm_name(eco, ap.get("name", "")) != norm_name(eco, name):
            continue
        for rng in aff.get("ranges", []):
            if rng.get("type") not in RELEASE_RANGE_TYPES:  # GIT ranges carry commit hashes
                continue
            fixes.extend(e["fixed"] for e in rng.get("events", []) if "fixed" in e)
    return fixes


def parse_osv(data: dict, root: Path) -> list[dict]:
    out: list[dict] = []
    for res in data.get("results", []):
        src = (res.get("source") or {}).get("path", "")
        try:
            path = Path(src).resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            path = src.replace("\\", "/")
        for pkg in res.get("packages", []):
            p = pkg["package"]
            eco, name, ver = p["ecosystem"], p["name"], p["version"]
            scope = "dev" if "dev" in (pkg.get("dependency_groups") or []) else None
            if scope is None and pkg.get("dependency_groups"):
                scope = "prod"
            scores: dict[str, float] = {}
            for g in pkg.get("groups", []):
                try:
                    s = float(g.get("max_severity"))
                except (TypeError, ValueError):
                    continue
                for i in g.get("ids", []):
                    scores[i] = s
            for v in pkg.get("vulnerabilities", []):
                ids = {v["id"], *v.get("aliases", [])}
                sev = severity_from_label((v.get("database_specific") or {}).get("severity"))
                score = scores.get(v["id"])
                if sev == "unknown":
                    sev = severity_from_score(score)
                fixes = osv_fixed_versions(v, eco, name)
                out.append(
                    {
                        "ids": ids,
                        "package": name,
                        "ecosystem": eco,
                        "installed_version": ver,
                        "fixed_version": pick_fixed(ver, fixes),
                        "severity": sev,
                        "cvss": score,
                        "path": path,
                        "dependency_scope": scope,
                        "summary": (v.get("summary") or "").strip(),
                        "source": "osv-scanner",
                    }
                )
    return out


def parse_npm_audit(data: dict, directory: str) -> list[dict]:
    if "vulnerabilities" not in data:
        raise ValueError(f"npm audit: no 'vulnerabilities' key ({str(data.get('error'))[:200]})")
    lock_path = Path(directory) / "package-lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
    packages = lock.get("packages", {})
    rel = (Path(directory) / "package-lock.json").as_posix().removeprefix("./")
    vulns = data["vulnerabilities"]
    out: list[dict] = []
    for entry in vulns.values():
        for via in entry.get("via", []):
            if not isinstance(via, dict) or via.get("name") not in vulns:
                continue
            name = via["name"]
            m = re.search(r"(GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4})", via.get("url") or "")
            if not m:
                continue
            nodes = vulns[name].get("nodes") or []
            ver = packages.get(nodes[0], {}).get("version", "") if nodes else ""
            fix = vulns[name].get("fixAvailable")
            fixed = (
                fix.get("version") if isinstance(fix, dict) and fix.get("name") == name else None
            )
            out.append(
                {
                    "ids": {m.group(1)},
                    "package": name,
                    "ecosystem": "npm",
                    "installed_version": ver,
                    "fixed_version": fixed,
                    "severity": severity_from_label(via.get("severity")),
                    "cvss": None,
                    "path": rel,
                    "dependency_scope": None,
                    "summary": (via.get("title") or "").strip(),
                    "source": "npm-audit",
                }
            )
    return out


def parse_pip_audit(data: dict, lockfile: str) -> list[dict]:
    if "dependencies" not in data:
        raise ValueError("pip-audit: no 'dependencies' key")
    out = []
    for dep in data["dependencies"]:
        for v in dep.get("vulns", []):
            out.append(  # noqa: PERF401
                {
                    "ids": {v["id"], *v.get("aliases", [])},
                    "package": dep["name"],
                    "ecosystem": "PyPI",
                    "installed_version": dep["version"],
                    "fixed_version": pick_fixed(dep["version"], v.get("fix_versions", [])),
                    "severity": "unknown",
                    "cvss": None,
                    "path": lockfile,
                    "dependency_scope": None,
                    "summary": (v.get("description") or "").strip().split("\n")[0][:200],
                    "source": "pip-audit",
                }
            )
    return out


# --------------------------------------------------------------------------- merge
def merge(raw: list[dict]) -> list[dict]:
    """One finding per (package, installed version, lockfile, advisory); tools that report the
    same advisory under different ids (GHSA vs PYSEC vs CVE) are joined through shared aliases."""
    groups: list[dict] = []
    for r in raw:
        base = (
            r["ecosystem"].lower(),
            norm_name(r["ecosystem"], r["package"]),
            r["installed_version"],
            r["path"],
        )
        for g in groups:
            if g["base"] == base and g["ids"] & r["ids"]:
                g["ids"] |= r["ids"]
                g["severity"] = worst(g["severity"], r["severity"])
                g["cvss"] = g["cvss"] if g["cvss"] is not None else r["cvss"]
                g["fixed"] += [r["fixed_version"]] if r["fixed_version"] else []
                g["summary"] = g["summary"] or r["summary"]
                g["scope"] = g["scope"] or r["dependency_scope"]
                g["sources"].add(r["source"])
                break
        else:
            groups.append(
                {
                    "base": base,
                    "ids": set(r["ids"]),
                    "severity": r["severity"],
                    "cvss": r["cvss"],
                    "fixed": [r["fixed_version"]] if r["fixed_version"] else [],
                    "summary": r["summary"],
                    "scope": r["dependency_scope"],
                    "sources": {r["source"]},
                    "raw": r,
                }
            )
    findings = []
    for g in groups:
        r = g["raw"]
        cid = canonical_id(g["ids"])
        findings.append(
            {
                "id": cid,
                "aliases": sorted(g["ids"] - {cid}),
                "package": r["package"],
                "ecosystem": r["ecosystem"],
                "installed_version": r["installed_version"],
                "fixed_version": pick_fixed(r["installed_version"], g["fixed"]),
                "severity": g["severity"],
                "cvss": g["cvss"],
                "path": r["path"],
                "dependency_scope": g["scope"],
                "summary": g["summary"],
                "url": f"https://osv.dev/{cid}",
                "sources": sorted(g["sources"]),
                "first_seen": None,
            }
        )
    findings.sort(
        key=lambda f: (-SEV_RANK[f["severity"]], f["package"].lower(), f["id"], f["path"])
    )
    return findings


def issue_key(eco: str, package: str, advisory_id: str) -> str:
    raw = f"{eco.lower()}|{norm_name(eco, package)}|{advisory_id}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def group_by_issue(findings: list[dict]) -> list[dict]:
    """One issue per advisory + package, however many lockfiles / versions it appears in.

    Findings of the same package whose id sets overlap (GHSA in one lockfile, PYSEC + the same CVE
    in another) are joined into one issue, so a shared alias can never produce two issues.
    """
    groups: list[dict] = []
    for f in findings:
        ids = {f["id"], *f["aliases"]}
        base = (f["ecosystem"].lower(), norm_name(f["ecosystem"], f["package"]))
        hits = [g for g in groups if g["base"] == base and g["ids"] & ids]
        if hits:
            g = hits[0]
            for other in hits[1:]:  # bridge two groups through this finding
                g["ids"] |= other["ids"]
                g["items"] += other["items"]
                g["severity"] = worst(g["severity"], other["severity"])
                groups.remove(other)
            g["ids"] |= ids
            g["severity"] = worst(g["severity"], f["severity"])
            g["items"].append(f)
        else:
            groups.append(
                {
                    "base": base,
                    "ids": set(ids),
                    "package": f["package"],
                    "ecosystem": f["ecosystem"],
                    "severity": f["severity"],
                    "items": [f],
                }
            )
    for g in groups:
        g["id"] = canonical_id(g["ids"])
        g["key"] = issue_key(g["ecosystem"], g["package"], g["id"])
    return groups


# --------------------------------------------------------------------------- issues
SAFE_ID_RE = re.compile(r"[^A-Za-z0-9._:/@+-]")
MAX_BODY = 60000  # GitHub rejects bodies over 65,536 characters


def one_line(text: object, limit: int = 200) -> str:
    """Untrusted text (advisory summaries come from third parties) as a single short line."""
    t = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", str(text))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[: limit - 1] + "…"


def code_span(text: object, limit: int = 200) -> str:
    """Inline code: markdown, HTML and @mentions are inert inside it."""
    t = one_line(text, limit).replace("`", "'")
    return f"`{t}`" if t else "`-`"


def safe_id(text: str, limit: int = 80) -> str:
    return SAFE_ID_RE.sub("", text)[:limit] or "unknown"


def marker_json(marker: dict) -> str:
    out = json.dumps(marker, ensure_ascii=False, sort_keys=True)
    return out.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render_issue(g: dict, first_seen: str) -> tuple[str, str]:
    title = f"[security] {safe_id(g['id'])}: {safe_id(g['package'], 100)}"
    marker = {
        "key": g["key"],
        "ids": sorted(g["ids"]),
        "package": g["package"],
        "ecosystem": g["ecosystem"],
        "first_seen": first_seen,
    }
    summary = next((f["summary"] for f in g["items"] if f["summary"]), "")
    cvss = next((f["cvss"] for f in g["items"] if f["cvss"] is not None), None)
    head = [
        f"<!-- security-scan:v1 {marker_json(marker)} -->",
        f"## {code_span(g['id'], 80)} في {code_span(g['package'], 100)}",
        "",
        f"- **الخطورة:** {g['severity']}" + (f" (CVSS {cvss})" if cvss is not None else ""),
        f"- **النظام البيئي:** {code_span(g['ecosystem'], 40)}",
        "- **المعرّفات:** " + ", ".join(code_span(i, 80) for i in sorted(g["ids"])[:20]),
        f"- **أول رصد:** {first_seen}",
        f"- **التفاصيل:** https://osv.dev/{safe_id(g['id'])}",
        *([f"- **الملخص (نص خارجي):** {code_span(summary, 200)}"] if summary else []),
        "",
        "| الملف | المثبّت | الإصلاح |",
        "|---|---|---|",
    ]
    foot = [
        "",
        "أنشأ هذا البلاغ فحص `security-scan` الليلي. يُحدّث تلقائياً إذا تغيّر الرصد، "
        "ويُغلق تلقائياً عند اختفاء الثغرة من الفحص. "
        "لا تعدّل السطر الأول (العلامة) لأن الربط يعتمد عليه.",
        "قبول الخطر: أغلق البلاغ بسبب «غير مخطط» (not planned) "
        "أو ضع الوسم `risk-accepted`، فلا يُعاد فتحه.",
    ]
    rows = []
    for f in sorted(g["items"], key=lambda x: (x["path"], x["installed_version"])):
        fixed = code_span(f["fixed_version"]) if f["fixed_version"] else "لا يوجد إصلاح منشور"
        scope = f" ({f['dependency_scope']})" if f["dependency_scope"] else ""
        rows.append(
            f"| {code_span(f['path'])}{scope} | {code_span(f['installed_version'], 60)} | {fixed} |"
        )
    used = sum(len(x) + 1 for x in head + foot)
    kept: list[str] = []
    for row in rows:
        if used + len(row) + 80 > MAX_BODY:
            break
        kept.append(row)
        used += len(row) + 1
    if len(kept) < len(rows):
        kept.append(f"| +{len(rows) - len(kept)} أخرى (التفاصيل كاملة في security-scan.json) | | |")
    return title, "\n".join([*head, *kept, *foot])


def _norm_nl(text: str | None) -> str:
    return "\n".join((text or "").splitlines()).strip()


def parse_marker(body: str | None) -> dict | None:
    m = MARKER_RE.search(body or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) and "key" in data else None


def _same_target(g: dict, mk: dict) -> bool:
    return mk.get("ecosystem", "").lower() == g["ecosystem"].lower() and norm_name(
        g["ecosystem"], mk.get("package", "")
    ) == norm_name(g["ecosystem"], g["package"])


def match_issues(groups: list[dict], existing: list[dict]) -> dict[str, dict]:
    """Two passes, oldest issue first: an exact key wins everywhere before any alias fallback,
    and an issue is never claimed twice (so an old or forged marker cannot take over another's)."""
    existing = sorted(existing, key=lambda e: e["number"])
    claimed: set[int] = set()
    matched: dict[str, dict] = {}
    for g in groups:
        for ex in existing:
            if ex["number"] not in claimed and ex["marker"]["key"] == g["key"]:
                matched[g["key"]] = ex
                claimed.add(ex["number"])
                break
    for g in groups:
        if g["key"] in matched:
            continue
        for ex in existing:
            mk = ex["marker"]
            if (
                ex["number"] not in claimed
                and _same_target(g, mk)
                and set(mk.get("ids", [])) & g["ids"]
            ):
                matched[g["key"]] = ex
                claimed.add(ex["number"])
                break
    return matched


def is_risk_accepted(ex: dict) -> bool:
    return ex["state"] == "CLOSED" and (
        ex.get("state_reason") == "NOT_PLANNED" or "risk-accepted" in ex["labels"]
    )


def plan(groups: list[dict], existing: list[dict], *, complete: bool, scan_time: str) -> list[dict]:
    """Pure planning step (tested): returns create / update / reopen / close actions."""
    matched = match_issues(groups, existing)
    actions: list[dict] = []
    for g in groups:
        ex = matched.get(g["key"])
        first_seen = (ex["marker"].get("first_seen") if ex else None) or scan_time
        title, body = render_issue(g, first_seen)
        want = {"security", f"severity:{g['severity']}"}
        if ex is None:
            actions.append(
                {
                    "op": "create",
                    "group": g,
                    "title": title,
                    "body": body,
                    "labels": sorted(want),
                    "first_seen": first_seen,
                }
            )
            continue
        if is_risk_accepted(ex):
            continue  # a person decided; the scan never overrides that
        labels = set(ex["labels"])
        drop = sorted(n for n in labels if n.startswith("severity:") and n not in want)
        add = sorted(want - labels)
        if ex["state"] == "CLOSED":
            op = "reopen"
        elif title != ex["title"] or body.strip() != _norm_nl(ex["body"]) or add or drop:
            op = "update"
        else:
            continue
        actions.append(
            {
                "op": op,
                "number": ex["number"],
                "title": title,
                "body": body,
                "add": add,
                "remove": drop,
                "group": g,
                "first_seen": first_seen,
            }
        )
    if complete:
        live = {ex["number"] for ex in matched.values()}
        actions.extend(
            {"op": "close", "number": ex["number"]}
            for ex in sorted(existing, key=lambda e: e["number"])
            if ex["state"] == "OPEN" and ex["number"] not in live
        )
    return actions


def gh(*args: str, input_text: str | None = None) -> str:
    res = subprocess.run(  # noqa: S603 - fixed binary, arguments built by this program
        ["gh", *args],  # noqa: S607 - `gh` comes from PATH on the runner
        capture_output=True,
        text=True,
        input=input_text,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:3])} failed: {res.stderr.strip()[:300]}")
    return res.stdout


BOT_AUTHORS = {"app/github-actions", "github-actions", "github-actions[bot]"}
LIST_LIMIT = 1000


def load_existing(repo: str) -> list[dict]:
    """Issues this scan owns: label `security`, authored by the Actions bot, valid marker."""
    raw = gh(
        "issue",
        "list",
        "-R",
        repo,
        "--label",
        "security",
        "--state",
        "all",
        "--limit",
        str(LIST_LIMIT),
        "--json",
        "number,state,stateReason,title,body,labels,author",
    )
    items = json.loads(raw)
    if len(items) >= LIST_LIMIT:
        raise RuntimeError("issue listing hit its limit; refusing to sync a partial view")
    out = []
    for i in items:
        mk = parse_marker(i.get("body"))
        if mk and (i.get("author") or {}).get("login") in BOT_AUTHORS:
            out.append(
                {
                    "number": i["number"],
                    "state": i["state"],
                    "state_reason": i.get("stateReason") or "",
                    "title": i["title"],
                    "body": i["body"],
                    "labels": [lab["name"] for lab in i["labels"]],
                    "marker": mk,
                }
            )
    return out


def ensure_labels(repo: str) -> None:
    have = {
        lab["name"]
        for lab in json.loads(gh("label", "list", "-R", repo, "--limit", "500", "--json", "name"))
    }
    for name, (color, desc) in LABELS.items():
        if name not in have:
            gh("label", "create", name, "-R", repo, "--color", color, "--description", desc)


def apply_one(repo: str, a: dict) -> None:
    op = a["op"]
    if op == "create":
        args = ["issue", "create", "-R", repo, "--title", a["title"], "--body-file", "-"]
        for name in a["labels"]:
            args += ["--label", name]
        gh(*args, input_text=a["body"])
    elif op in ("update", "reopen"):
        n = str(a["number"])
        args = ["issue", "edit", n, "-R", repo, "--title", a["title"], "--body-file", "-"]
        for name in a["add"]:
            args += ["--add-label", name]
        for name in a["remove"]:
            args += ["--remove-label", name]
        gh(*args, input_text=a["body"])
        if op == "reopen":
            time.sleep(COMMENT_DELAY)
            gh(
                "issue",
                "reopen",
                n,
                "-R",
                repo,
                "--comment",
                "الثغرة ظهرت من جديد في الفحص الليلي، أُعيد فتح البلاغ.",
            )
    elif op == "close":
        gh(
            "issue",
            "close",
            str(a["number"]),
            "-R",
            repo,
            "--reason",
            "completed",
            "--comment",
            "اختفت الثغرة من الفحص الليلي (حُدّثت الاعتمادية أو أُزيلت)، أُغلق البلاغ تلقائياً.",
        )


ACTION_DELAY = 1.0
COMMENT_DELAY = 3.0  # comment-producing operations are the ones GitHub rate-limits hardest


def apply(repo: str, actions: list[dict]) -> tuple[dict[str, int], list[str]]:
    counts = {"create": 0, "update": 0, "reopen": 0, "close": 0, "deferred": 0}
    errors: list[str] = []
    for a in actions:
        op = a["op"]
        if op == "create" and counts["create"] >= MAX_NEW_ISSUES:
            counts["deferred"] += 1
            continue
        try:
            apply_one(repo, a)
        except Exception as exc:  # noqa: BLE001 - one failed issue must not stop the others
            errors.append(f"{op} {a.get('number', a.get('title', ''))}: {exc}"[:300])
            continue
        counts[op] += 1
        time.sleep(COMMENT_DELAY if op in ("reopen", "close") else ACTION_DELAY)
    return counts, errors


# --------------------------------------------------------------------------- coverage
LOCKFILES = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "npm",
    "yarn.lock": "npm",
    "uv.lock": "PyPI",
    "poetry.lock": "PyPI",
    "Pipfile.lock": "PyPI",
    "Cargo.lock": "crates.io",
    "go.mod": "Go",
    "Gemfile.lock": "RubyGems",
    "composer.lock": "Packagist",
}
SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    ".next",
    "dist",
    "build",
    "__pycache__",
    ".tox",
}


def discover_lockfiles(root: Path) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name in LOCKFILES:
                rel = (Path(dirpath) / name).relative_to(root).as_posix()
                found.append((rel, LOCKFILES[name]))
    return sorted(found)


def _join(directory: str, name: str) -> str:
    return name if directory in (".", "") else f"{directory.rstrip('/')}/{name}"


def build_coverage(root: Path, tools: list[dict]) -> list[dict]:
    """Which tool actually examined each lockfile found in the tree (a lockfile with an empty
    `tools` list was NOT scanned: consumers must not read it as clean)."""
    ok = [t for t in tools if t["status"] == "ok"]
    out = []
    for rel, eco in discover_lockfiles(root):
        used = []
        if any(t["name"] == "osv-scanner" for t in ok):
            used.append("osv-scanner")
        for t in ok:
            if t["name"] == "npm-audit" and rel == _join(t["target"], "package-lock.json"):
                used.append("npm-audit")
            if t["name"] == "pip-audit" and rel == t["target"]:
                used.append("pip-audit")
        out.append({"path": rel, "ecosystem": eco, "tools": used})
    return out


# --------------------------------------------------------------------------- main
def build_report(
    args: argparse.Namespace, raw_findings: list[dict], tools: list[dict], scan_time: str
) -> dict:
    findings = merge(raw_findings)
    by = dict.fromkeys(SEVERITIES, 0)
    for f in findings:
        by[f["severity"]] += 1
        f["first_seen"] = scan_time
    complete = all(t["status"] == "ok" for t in tools)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": scan_time,
        "repo": args.repo,
        "commit": args.commit,
        "ref": args.ref,
        "run_url": args.run_url,
        "status": "complete" if complete else "partial",
        "first_seen_reliable": False,
        "tools": tools,
        "coverage": build_coverage(Path(args.root), tools),
        "summary": {"total": len(findings), "by_severity": by},
        "findings": findings,
    }


def check_exit(code: str | None) -> None:
    if code is not None and int(code) not in OK_EXIT_CODES:
        raise RuntimeError(f"exit status {code}")


def collect(args: argparse.Namespace) -> tuple[list[dict], list[dict]]:
    root = Path(args.root)
    exits = dict(e.split("=", 1) for e in args.exit or [])
    raw: list[dict] = []
    tools: list[dict] = []

    def run(name: str, version: str | None, label: str, parse: Callable[[], list[dict]]) -> None:
        key = f"{name}:{label}"
        entry = {"name": name, "version": version, "target": label, "status": "ok", "detail": None}
        code = exits.get(key, exits.get(name))
        try:
            check_exit(code)
            raw.extend(parse())
        except Exception as exc:  # noqa: BLE001 - any failure makes the scan partial, never silent
            entry["status"], entry["detail"] = "error", f"{type(exc).__name__}: {exc}"[:300]
        tools.append(entry)

    versions = dict(v.split("=", 1) for v in args.tool_version or [])
    if args.osv:
        run(
            "osv-scanner",
            versions.get("osv-scanner"),
            ".",
            lambda: parse_osv(json.loads(Path(args.osv).read_text("utf-8")), root),
        )
    for item in args.npm_audit or []:
        d, f = item.split("=", 1)
        run(
            "npm-audit",
            versions.get("npm"),
            d,
            lambda d=d, f=f: parse_npm_audit(json.loads(Path(f).read_text("utf-8")), d),
        )
    for item in args.pip_audit or []:
        lf, f = item.split("=", 1)
        run(
            "pip-audit",
            versions.get("pip-audit"),
            lf,
            lambda lf=lf, f=f: parse_pip_audit(json.loads(Path(f).read_text("utf-8")), lf),
        )
    return raw, tools


def step_summary(report: dict, counts: dict | None) -> str:
    s = report["summary"]["by_severity"]
    lines = [
        f"## security-scan ({report['status']})",
        "",
        f"Findings: **{report['summary']['total']}** ("
        + ", ".join(f"{k} {v}" for k, v in s.items())
        + ")",
    ]
    if counts:
        lines.append(f"Issues: {counts}")
    lines.extend(
        f"- {t['name']} `{t['target']}`: {t['status']}"
        + (f" ({one_line(t['detail'], 120)})" if t["detail"] else "")
        for t in report["tools"]
    )
    unscanned = [c["path"] for c in report.get("coverage", []) if not c["tools"]]
    if unscanned:
        lines.append(f"- NOT scanned: {', '.join(unscanned)}")
    return "\n".join(lines) + "\n"


def write_summary(text: str) -> None:
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)


def cmd_scan(args: argparse.Namespace) -> int:
    """Raw tool output -> report. Touches no network and holds no token."""
    raw, tools = collect(args)
    report = build_report(args, raw, tools, now_iso())
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    write_summary(step_summary(report, None))
    return 0


def cmd_issues(args: argparse.Namespace) -> int:
    """Report -> final security-scan.json and (on the default branch only) the issue sync."""
    report = json.loads(Path(args.report).read_text("utf-8"))
    scan_time = report["generated_at"]
    complete = report["status"] == "complete"
    problems: list[str] = []
    counts = None
    if args.sync:
        groups = group_by_issue(report["findings"])
        try:
            existing = load_existing(args.repo)
            matched = match_issues(groups, existing)
            for g in groups:
                ex = matched.get(g["key"])
                if ex and ex["marker"].get("first_seen"):
                    for f in g["items"]:
                        f["first_seen"] = ex["marker"]["first_seen"]
            report["first_seen_reliable"] = True
            ensure_labels(args.repo)
            counts, errors = apply(
                args.repo, plan(groups, existing, complete=complete, scan_time=scan_time)
            )
            problems += errors
        except Exception as exc:  # noqa: BLE001
            report["first_seen_reliable"] = False
            problems.append(str(exc)[:300])
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    write_summary(step_summary(report, counts))
    for p in problems:
        print(f"ERROR: {p}", file=sys.stderr)
    if not complete:
        print("ERROR: scan is partial (a tool failed); issues were not closed", file=sys.stderr)
    return 0 if complete and not problems else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="normalise raw tool output into a report (no token)")
    sc.add_argument("--repo", required=True, help="owner/name")
    sc.add_argument("--commit", default="")
    sc.add_argument("--ref", default="")
    sc.add_argument("--run-url", default="")
    sc.add_argument("--root", default=".")
    sc.add_argument("--osv")
    sc.add_argument("--npm-audit", action="append")
    sc.add_argument("--pip-audit", action="append")
    sc.add_argument("--exit", action="append")
    sc.add_argument("--tool-version", action="append")
    sc.add_argument("--out", default="security-scan.raw.json")
    sc.set_defaults(func=cmd_scan)
    iss = sub.add_parser("issues", help="sync GitHub issues from a report (needs issues: write)")
    iss.add_argument("--repo", required=True)
    iss.add_argument("--report", required=True)
    iss.add_argument("--out", default="security-scan.json")
    iss.add_argument("--sync", action="store_true", help="touch issues (default branch only)")
    iss.set_defaults(func=cmd_issues)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
