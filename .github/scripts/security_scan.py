#!/usr/bin/env python3
"""Nightly dependency-vulnerability scan: normalise tool output, write
security-scan.json, and keep one GitHub issue per finding in sync.

Python standard library only (runs on the stock ubuntu runner). Same file in every repo
that has a security-scan workflow; change it in all of them together.

Inputs (raw tool output, produced by the workflow):
  --osv FILE                      osv-scanner `scan source -r --format json`
  --npm-audit DIR=FILE            `npm audit --package-lock-only --json` run in DIR
  --pip-audit LOCKFILE=FILE       `pip-audit --format json` for the uv.lock at LOCKFILE
  --exit TOOL=CODE                the tool's exit status (0 and 1 are fine: 1 = findings)
Output: security-scan.json (schema_version 1; the schema is documented
in the header of .github/workflows/security-scan.yml and in AGENTS.md) and, unless --no-issues,
GitHub issues through the `gh` CLI (GH_TOKEN = GITHUB_TOKEN with issues: write).

Exit status: 0 when every tool ran (findings do not fail the job), 1 when a tool failed
or produced unreadable output (status "partial": issues are created/updated but never
closed, so a broken scan cannot mask a vulnerability).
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


def vkey(version: str | None) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version or ""))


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
                "fixed_version": pick_fixed(r["installed_version"], g["fixed"])
                or (g["fixed"][0] if g["fixed"] else None),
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


def issue_key(f: dict) -> str:
    raw = f"{f['ecosystem'].lower()}|{norm_name(f['ecosystem'], f['package'])}|{f['id']}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def group_by_issue(findings: list[dict]) -> list[dict]:
    """One issue per advisory + package, however many lockfiles / versions it appears in."""
    out: dict[str, dict] = {}
    for f in findings:
        k = issue_key(f)
        g = out.setdefault(
            k,
            {
                "key": k,
                "id": f["id"],
                "ids": {f["id"], *f["aliases"]},
                "package": f["package"],
                "ecosystem": f["ecosystem"],
                "severity": f["severity"],
                "items": [],
            },
        )
        g["ids"] |= {f["id"], *f["aliases"]}
        g["severity"] = worst(g["severity"], f["severity"])
        g["items"].append(f)
    return list(out.values())


# --------------------------------------------------------------------------- issues
def render_issue(g: dict, first_seen: str) -> tuple[str, str]:
    title = f"[security] {g['id']}: {g['package']}"
    marker = {
        "key": g["key"],
        "ids": sorted(g["ids"]),
        "package": g["package"],
        "ecosystem": g["ecosystem"],
        "first_seen": first_seen,
    }
    rows = []
    for f in sorted(g["items"], key=lambda x: (x["path"], x["installed_version"])):
        fixed = f["fixed_version"] or "لا يوجد إصلاح منشور"
        scope = f" ({f['dependency_scope']})" if f["dependency_scope"] else ""
        rows.append(f"| `{f['path']}`{scope} | `{f['installed_version']}` | `{fixed}` |")
    summary = next((f["summary"] for f in g["items"] if f["summary"]), "")
    cvss = next((f["cvss"] for f in g["items"] if f["cvss"] is not None), None)
    body = "\n".join(
        [
            f"<!-- security-scan:v1 {json.dumps(marker, ensure_ascii=False, sort_keys=True)} -->",
            f"## {g['id']} في `{g['package']}`",
            "",
            f"- **الخطورة:** {g['severity']}" + (f" (CVSS {cvss})" if cvss is not None else ""),
            f"- **النظام البيئي:** {g['ecosystem']}",
            f"- **المعرّفات:** {', '.join(sorted(g['ids']))}",
            f"- **أول رصد:** {first_seen}",
            f"- **التفاصيل:** https://osv.dev/{g['id']}",
            *([f"- **الملخص:** {summary}"] if summary else []),
            "",
            "| الملف | المثبّت | الإصلاح |",
            "|---|---|---|",
            *rows,
            "",
            "أنشأ هذا البلاغ فحص `security-scan` الليلي. يُحدَّث تلقائياً إذا تغيّر الرصد، "
            "ويُغلق تلقائياً "
            "عند اختفاء الثغرة من الفحص. لا تعدّل السطر الأول (العلامة) لأن الربط يعتمد عليه.",
        ]
    )
    return title, body


def _norm_nl(text: str | None) -> str:
    return "\n".join((text or "").splitlines()).strip()


def parse_marker(body: str | None) -> dict | None:
    m = MARKER_RE.search(body or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def match_issue(g: dict, existing: list[dict]) -> dict | None:
    for ex in existing:
        mk = ex["marker"]
        if mk["key"] == g["key"] or (
            mk.get("ecosystem", "").lower() == g["ecosystem"].lower()
            and norm_name(g["ecosystem"], mk.get("package", ""))
            == norm_name(g["ecosystem"], g["package"])
            and set(mk.get("ids", [])) & g["ids"]
        ):
            return ex
    return None


def plan(groups: list[dict], existing: list[dict], *, complete: bool, scan_time: str) -> list[dict]:
    """Pure planning step (tested): returns create / update / reopen / close actions."""
    existing = sorted(existing, key=lambda e: e["number"])  # the oldest wins if a race made two
    actions: list[dict] = []
    seen: set[int] = set()
    for g in groups:
        ex = match_issue(g, existing)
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
        seen.add(ex["number"])
        labels = set(ex["labels"])
        drop = sorted(name for name in labels if name.startswith("severity:") and name not in want)
        add = sorted(want - labels)
        if ex["state"] == "CLOSED":
            actions.append(
                {
                    "op": "reopen",
                    "number": ex["number"],
                    "title": title,
                    "body": body,
                    "add": add,
                    "remove": drop,
                    "group": g,
                    "first_seen": first_seen,
                }
            )
        elif title != ex["title"] or body.strip() != _norm_nl(ex["body"]) or add or drop:
            actions.append(
                {
                    "op": "update",
                    "number": ex["number"],
                    "title": title,
                    "body": body,
                    "add": add,
                    "remove": drop,
                    "group": g,
                    "first_seen": first_seen,
                }
            )
        g["first_seen"] = first_seen
    if complete:
        for ex in existing:
            if ex["state"] == "OPEN" and ex["number"] not in seen:
                actions.append({"op": "close", "number": ex["number"]})  # noqa: PERF401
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


def load_existing(repo: str) -> list[dict]:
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
        "1000",
        "--json",
        "number,state,title,body,labels,createdAt",
    )
    out = []
    for i in json.loads(raw):
        mk = parse_marker(i.get("body"))
        if mk and "key" in mk:
            out.append(
                {
                    "number": i["number"],
                    "state": i["state"],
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


def apply(repo: str, actions: list[dict]) -> dict[str, int]:
    counts = {"create": 0, "update": 0, "reopen": 0, "close": 0, "deferred": 0}
    for a in actions:
        op = a["op"]
        if op == "create":
            if counts["create"] >= MAX_NEW_ISSUES:
                counts["deferred"] += 1
                continue
            args = ["issue", "create", "-R", repo, "--title", a["title"], "--body-file", "-"]
            for name in a["labels"]:
                args += ["--label", name]
            gh(*args, input_text=a["body"])
            time.sleep(1)  # stay well under GitHub's content-creation rate limits
        elif op in ("update", "reopen"):
            n = str(a["number"])
            args = ["issue", "edit", n, "-R", repo, "--title", a["title"], "--body-file", "-"]
            for name in a["add"]:
                args += ["--add-label", name]
            for name in a["remove"]:
                args += ["--remove-label", name]
            gh(*args, input_text=a["body"])
            if op == "reopen":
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
        counts[op] += 1
    return counts


# --------------------------------------------------------------------------- main
def build_report(
    args: argparse.Namespace, raw_findings: list[dict], tools: list[dict], scan_time: str
) -> dict:
    findings = merge(raw_findings)
    by = dict.fromkeys(SEVERITIES, 0)
    for f in findings:
        by[f["severity"]] += 1
    complete = all(t["status"] == "ok" for t in tools)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": scan_time,
        "repo": args.repo,
        "commit": args.commit,
        "ref": args.ref,
        "run_url": args.run_url,
        "status": "complete" if complete else "partial",
        "tools": tools,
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
        + (f" ({t['detail']})" if t["detail"] else "")
        for t in report["tools"]
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--commit", default="")
    ap.add_argument("--ref", default="")
    ap.add_argument("--run-url", default="")
    ap.add_argument("--root", default=".")
    ap.add_argument("--osv")
    ap.add_argument("--npm-audit", action="append")
    ap.add_argument("--pip-audit", action="append")
    ap.add_argument("--exit", action="append")
    ap.add_argument("--tool-version", action="append")
    ap.add_argument("--out", default="security-scan.json")
    ap.add_argument("--no-issues", action="store_true")
    args = ap.parse_args(argv)

    scan_time = now_iso()
    raw, tools = collect(args)
    report = build_report(args, raw, tools, scan_time)
    complete = report["status"] == "complete"

    counts = None
    problem = None
    existing: list[dict] = []
    groups = group_by_issue(report["findings"])
    if not args.no_issues:
        try:
            existing = load_existing(args.repo)
        except Exception as exc:  # noqa: BLE001
            problem = f"could not list issues: {exc}"
    # first_seen comes from the issue marker so it survives across runs
    if existing:
        for g in groups:
            ex = match_issue(g, existing)
            if ex and ex["marker"].get("first_seen"):
                for f in g["items"]:
                    f["first_seen"] = ex["marker"]["first_seen"]
    for f in report["findings"]:
        f["first_seen"] = f["first_seen"] or scan_time
    Path(args.out).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    if not args.no_issues and problem is None:
        try:
            ensure_labels(args.repo)
            counts = apply(
                args.repo, plan(groups, existing, complete=complete, scan_time=scan_time)
            )
        except Exception as exc:  # noqa: BLE001
            problem = str(exc)
    summary = step_summary(report, counts)
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(summary)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
    return 0 if complete and problem is None else 1


if __name__ == "__main__":
    sys.exit(main())
