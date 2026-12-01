"""Unit tests for security_scan.py (stdlib unittest; the workflow runs them before every scan).

python3 -m unittest discover -s .github/scripts -p "test_*.py"
"""

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

import security_scan as ss


def osv_doc(
    root: Path, vulns, version="3.2.4", name="vitest", eco="npm", groups=None, dep_groups=None
):
    return {
        "results": [
            {
                "source": {"path": str(root / "package-lock.json"), "type": "lockfile"},
                "packages": [
                    {
                        "package": {"name": name, "version": version, "ecosystem": eco},
                        "dependency_groups": dep_groups or [],
                        "groups": groups or [],
                        "vulnerabilities": vulns,
                    }
                ],
            }
        ]
    }


def vuln(vid, aliases=(), severity="HIGH", fixed=("4.1.11",), name="vitest", eco="npm"):
    return {
        "id": vid,
        "aliases": list(aliases),
        "summary": f"summary of {vid}",
        "database_specific": {"severity": severity},
        "affected": [
            {
                "package": {"name": name, "ecosystem": eco},
                "ranges": [
                    {
                        "type": "SEMVER",
                        "events": [{"introduced": "0"}] + [{"fixed": f} for f in fixed],
                    }
                ],
            }
        ],
    }


class Parsing(unittest.TestCase):
    def test_osv_basic_and_relative_path(self):
        root = Path(tempfile.mkdtemp())
        doc = osv_doc(
            root,
            [vuln("GHSA-aaaa-bbbb-cccc", ["CVE-2026-1"], fixed=("3.2.5", "4.1.11"))],
            dep_groups=["dev"],
        )
        f = ss.parse_osv(doc, root)[0]
        self.assertEqual(f["path"], "package-lock.json")
        self.assertEqual(f["fixed_version"], "3.2.5")  # smallest fix above the installed version
        self.assertEqual(f["severity"], "high")
        self.assertEqual(f["dependency_scope"], "dev")
        self.assertEqual(f["ids"], {"GHSA-aaaa-bbbb-cccc", "CVE-2026-1"})

    def test_osv_severity_falls_back_to_cvss_score(self):
        root = Path(tempfile.mkdtemp())
        v = vuln("PYSEC-1", severity=None)
        v["database_specific"] = {}
        groups = [{"ids": ["PYSEC-1"], "aliases": [], "max_severity": "9.1"}]
        f = ss.parse_osv(osv_doc(root, [v], groups=groups), root)[0]
        self.assertEqual((f["severity"], f["cvss"]), ("critical", 9.1))

    def test_no_fix_above_installed_means_none(self):
        root = Path(tempfile.mkdtemp())
        f = ss.parse_osv(osv_doc(root, [vuln("GHSA-x", fixed=("3.0.0",))]), root)[0]
        self.assertIsNone(f["fixed_version"])

    def test_npm_audit(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "package-lock.json").write_text(
                json.dumps({"packages": {"node_modules/lodash": {"version": "4.17.20"}}})
            )
            audit = {
                "vulnerabilities": {
                    "lodash": {
                        "nodes": ["node_modules/lodash"],
                        "fixAvailable": {"name": "lodash", "version": "4.17.21"},
                        "via": [
                            {
                                "name": "lodash",
                                "title": "Prototype Pollution",
                                "severity": "high",
                                "url": "https://github.com/advisories/GHSA-35jh-r3h4-6jhm",
                            }
                        ],
                    },
                    "app": {
                        "nodes": ["node_modules/app"],
                        "via": ["lodash"],
                    },  # transitive marker, no own advisory
                }
            }
            out = ss.parse_npm_audit(audit, d)
            self.assertEqual(len(out), 1)
            self.assertEqual(
                (out[0]["installed_version"], out[0]["fixed_version"], out[0]["severity"]),
                ("4.17.20", "4.17.21", "high"),
            )

    def test_npm_audit_error_payload_is_an_error(self):
        with self.assertRaises(ValueError):
            ss.parse_npm_audit({"error": {"code": "ENOTFOUND"}}, ".")

    def test_pip_audit(self):
        doc = {
            "dependencies": [
                {
                    "name": "Jinja2",
                    "version": "3.1.0",
                    "vulns": [
                        {
                            "id": "PYSEC-2024-1",
                            "aliases": ["CVE-2024-1"],
                            "fix_versions": ["3.1.4"],
                            "description": "first line\nsecond",
                        }
                    ],
                },
                {"name": "ok-pkg", "version": "1.0", "vulns": []},
            ]
        }
        out = ss.parse_pip_audit(doc, "api/uv.lock")
        self.assertEqual(len(out), 1)
        self.assertEqual(
            (out[0]["fixed_version"], out[0]["summary"], out[0]["path"]),
            ("3.1.4", "first line", "api/uv.lock"),
        )


class Merging(unittest.TestCase):
    def test_same_advisory_from_two_tools_is_one_finding_and_prefers_ghsa(self):
        root = Path(tempfile.mkdtemp())
        a = ss.parse_osv(
            osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc", ["CVE-2026-1", "PYSEC-9"])]), root
        )
        b = [
            {
                "ids": {"PYSEC-9"},
                "package": "vitest",
                "ecosystem": "npm",
                "installed_version": "3.2.4",
                "fixed_version": None,
                "severity": "unknown",
                "cvss": None,
                "path": "package-lock.json",
                "dependency_scope": None,
                "summary": "",
                "source": "pip-audit",
            }
        ]
        merged = ss.merge(a + b)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["id"], "GHSA-aaaa-bbbb-cccc")
        self.assertEqual(merged[0]["severity"], "high")
        self.assertEqual(merged[0]["sources"], ["osv-scanner", "pip-audit"])

    def test_pypi_names_are_normalised(self):
        self.assertEqual(ss.norm_name("PyPI", "Jinja_2.x"), "jinja-2-x")

    def test_sorted_by_severity(self):
        root = Path(tempfile.mkdtemp())
        raw = ss.parse_osv(
            osv_doc(
                root, [vuln("GHSA-low", severity="LOW"), vuln("GHSA-crit", severity="CRITICAL")]
            ),
            root,
        )
        self.assertEqual([f["id"] for f in ss.merge(raw)], ["GHSA-crit", "GHSA-low"])


def groups_for(ids, severity="HIGH"):
    root = Path(tempfile.mkdtemp())
    raw = ss.parse_osv(osv_doc(root, [vuln(i, severity=severity) for i in ids]), root)
    return ss.group_by_issue(ss.merge(raw))


def existing_from(actions_create, number=1, state="OPEN"):
    a = actions_create
    return {
        "number": number,
        "state": state,
        "title": a["title"],
        "body": a["body"],
        "labels": list(a["labels"]),
        "marker": ss.parse_marker(a["body"]),
    }


class IssuePlanning(unittest.TestCase):
    T = "2026-12-01T00:00:00Z"

    def test_creates_then_is_idempotent_on_second_run(self):
        groups = groups_for(["GHSA-aaaa-bbbb-cccc"])
        first = ss.plan(groups, [], complete=True, scan_time=self.T)
        self.assertEqual([a["op"] for a in first], ["create"])
        self.assertEqual(first[0]["labels"], ["security", "severity:high"])
        second = ss.plan(
            groups_for(["GHSA-aaaa-bbbb-cccc"]),
            [existing_from(first[0])],
            complete=True,
            scan_time="2026-12-02T00:00:00Z",
        )
        self.assertEqual(second, [])  # no duplicate, no needless edit, first_seen preserved

    def test_severity_change_swaps_label(self):
        first = ss.plan(
            groups_for(["GHSA-aaaa-bbbb-cccc"], "HIGH"), [], complete=True, scan_time=self.T
        )[0]
        acts = ss.plan(
            groups_for(["GHSA-aaaa-bbbb-cccc"], "CRITICAL"),
            [existing_from(first)],
            complete=True,
            scan_time=self.T,
        )
        self.assertEqual(acts[0]["op"], "update")
        self.assertEqual(
            (acts[0]["add"], acts[0]["remove"]), (["severity:critical"], ["severity:high"])
        )

    def test_closes_when_gone_only_if_scan_complete(self):
        first = ss.plan(groups_for(["GHSA-aaaa-bbbb-cccc"]), [], complete=True, scan_time=self.T)[0]
        ex = existing_from(first)
        self.assertEqual(
            [a["op"] for a in ss.plan([], [ex], complete=True, scan_time=self.T)], ["close"]
        )
        self.assertEqual(
            ss.plan([], [ex], complete=False, scan_time=self.T), []
        )  # partial scan: never close

    def test_reopens_closed_issue_when_finding_returns(self):
        first = ss.plan(groups_for(["GHSA-aaaa-bbbb-cccc"]), [], complete=True, scan_time=self.T)[0]
        acts = ss.plan(
            groups_for(["GHSA-aaaa-bbbb-cccc"]),
            [existing_from(first, state="CLOSED")],
            complete=True,
            scan_time=self.T,
        )
        self.assertEqual([a["op"] for a in acts], ["reopen"])

    def test_alias_match_prevents_duplicate_when_canonical_id_changes(self):
        first = ss.plan(groups_for(["PYSEC-9"]), [], complete=True, scan_time=self.T)[
            0
        ]  # only PYSEC known on night 1
        root = Path(tempfile.mkdtemp())
        raw = ss.parse_osv(
            osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc", ["PYSEC-9"])]), root
        )  # night 2: GHSA appears
        acts = ss.plan(
            ss.group_by_issue(ss.merge(raw)),
            [existing_from(first)],
            complete=True,
            scan_time=self.T,
        )
        self.assertEqual([a["op"] for a in acts], ["update"])

    def test_foreign_security_issues_without_marker_are_ignored(self):
        self.assertIsNone(ss.parse_marker("a manual issue about security"))

    def test_two_lockfiles_one_issue(self):
        root = Path(tempfile.mkdtemp())
        raw = ss.parse_osv(osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc")]), root) + ss.parse_osv(
            osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc")], version="3.2.3"), root
        )
        raw[1]["path"] = "other/package-lock.json"
        groups = ss.group_by_issue(ss.merge(raw))
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["items"]), 2)


def quiet_main(argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return ss.main(argv)


def raw_finding(ids, pkg="lodash", eco="npm", ver="4.17.20", path="package-lock.json", **kw):
    base = {
        "ids": set(ids),
        "package": pkg,
        "ecosystem": eco,
        "installed_version": ver,
        "fixed_version": None,
        "severity": "high",
        "cvss": None,
        "path": path,
        "dependency_scope": None,
        "summary": "s",
        "source": "osv-scanner",
    }
    base.update(kw)
    return base


class EndToEnd(unittest.TestCase):
    def scan(self, d, extra, osv_doc_=None):
        root = Path(d)
        osv = root / "osv.json"
        osv.write_text(json.dumps(osv_doc_ or osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc")])))
        out = root / "out.json"
        code = quiet_main(
            [
                *["scan", "--repo", "o/r", "--commit", "abc", "--root", d, "--osv", str(osv)],
                *extra,
                *["--out", str(out)],
            ]
        )
        return code, json.loads(out.read_text())

    def test_report_shape_and_partial_status(self):
        with tempfile.TemporaryDirectory() as d:
            code, rep = self.scan(d, ["--npm-audit", f"{d}={Path(d) / 'missing.json'}"])
            self.assertEqual(code, 0)  # recorded as partial; the issues job turns it red
            self.assertEqual(rep["schema_version"], 1)
            self.assertEqual(rep["status"], "partial")
            self.assertFalse(rep["first_seen_reliable"])
            self.assertEqual(rep["summary"]["total"], 1)
            self.assertEqual(
                set(rep),
                {
                    "schema_version",
                    "generated_at",
                    "repo",
                    "commit",
                    "ref",
                    "run_url",
                    "status",
                    "first_seen_reliable",
                    "tools",
                    "coverage",
                    "summary",
                    "findings",
                },
            )
            self.assertEqual(
                set(rep["findings"][0]),
                {
                    "id",
                    "aliases",
                    "package",
                    "ecosystem",
                    "installed_version",
                    "fixed_version",
                    "severity",
                    "cvss",
                    "path",
                    "dependency_scope",
                    "summary",
                    "url",
                    "sources",
                    "first_seen",
                },
            )

    def test_bad_exit_code_marks_tool_error(self):
        with tempfile.TemporaryDirectory() as d:
            _, rep = self.scan(d, ["--exit", "osv-scanner=127"])
            self.assertEqual(rep["status"], "partial")
            self.assertEqual(rep["tools"][0]["status"], "error")

    def test_coverage_lists_every_lockfile_and_the_tools_that_read_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "web").mkdir()
            (root / "api").mkdir()
            (root / "api" / "uv.lock").write_text("")
            (root / "node_modules" / "x").mkdir(parents=True)
            (root / "node_modules" / "x" / "package-lock.json").write_text("{}")
            (root / "web" / "package-lock.json").write_text(json.dumps({"packages": {}}))
            npm = root / "npm.json"
            npm.write_text(json.dumps({"vulnerabilities": {}}))
            _, rep = self.scan(d, ["--npm-audit", f"web={npm}"])
            cov = {c["path"]: c for c in rep["coverage"]}
            self.assertEqual(set(cov), {"web/package-lock.json", "api/uv.lock"})
            self.assertEqual(cov["web/package-lock.json"]["tools"], ["osv-scanner", "npm-audit"])
            self.assertEqual(cov["api/uv.lock"]["tools"], ["osv-scanner"])
            self.assertEqual(cov["api/uv.lock"]["ecosystem"], "PyPI")

    def test_failed_tool_removes_it_from_coverage(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "package-lock.json").write_text("{}")
            _, rep = self.scan(d, ["--exit", "osv-scanner=127"])
            self.assertEqual(rep["coverage"][0]["tools"], [])

    def test_issues_without_sync_never_touches_github_and_is_not_reliable(self):
        with tempfile.TemporaryDirectory() as d:
            self.scan(d, [])
            out = Path(d) / "final.json"
            report = str(Path(d) / "out.json")
            code = quiet_main(["issues", "--repo", "o/r", "--report", report, "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertFalse(json.loads(out.read_text())["first_seen_reliable"])

    def test_issues_exit_is_red_for_a_partial_scan(self):
        with tempfile.TemporaryDirectory() as d:
            self.scan(d, ["--exit", "osv-scanner=127"])
            argv = ["issues", "--repo", "o/r", "--report", str(Path(d) / "out.json")]
            code = quiet_main([*argv, "--out", str(Path(d) / "final.json")])
            self.assertEqual(code, 1)


class Probes(unittest.TestCase):
    """Cases found by the independent review of the first version."""

    T = "2026-12-01T00:00:00Z"

    def test_shared_cve_across_lockfiles_is_one_issue_and_stable(self):
        raw = [
            raw_finding({"GHSA-aaaa-aaaa-aaaa", "CVE-2026-1"}, path="a/package-lock.json"),
            raw_finding({"CVE-2026-1", "PYSEC-2026-9"}, path="b/package-lock.json", ver="4.17.19"),
        ]
        groups = ss.group_by_issue(ss.merge(raw))
        self.assertEqual(len(groups), 1)
        night1 = ss.plan(groups, [], complete=True, scan_time=self.T)
        self.assertEqual([a["op"] for a in night1], ["create"])
        existing = [existing_from(night1[0], 1)]
        again = ss.group_by_issue(ss.merge(copy.deepcopy(raw)))
        self.assertEqual(ss.plan(again, existing, complete=True, scan_time=self.T), [])

    def test_exact_key_beats_an_alias_match_and_a_forged_marker_cannot_hijack(self):
        g = ss.group_by_issue(ss.merge([raw_finding({"GHSA-eeee-eeee-eeee"})]))
        real = ss.plan(g, [], complete=True, scan_time=self.T)[0]
        forged_marker = {
            "key": "zzz",
            "ids": ["GHSA-eeee-eeee-eeee"],
            "package": "lodash",
            "ecosystem": "npm",
            "first_seen": "1999-01-01T00:00:00Z",
        }
        forged_body = "<!-- security-scan:v1 " + json.dumps(forged_marker) + " -->"
        forged = {
            "number": 1,
            "state": "OPEN",
            "title": "x",
            "body": forged_body,
            "labels": ["security"],
            "marker": ss.parse_marker(forged_body),
        }
        acts = ss.plan(g, [forged, existing_from(real, 5)], complete=True, scan_time=self.T)
        self.assertEqual([(a["op"], a["number"]) for a in acts], [("close", 1)])

    def test_only_actions_bot_issues_are_loaded(self):
        group = ss.group_by_issue(ss.merge([raw_finding({"GHSA-x"})]))[0]
        body = ss.render_issue(group, self.T)[1]
        base = {"state": "OPEN", "title": "t", "body": body, "labels": []}
        items = [
            {**base, "number": 1, "author": {"login": "someone"}},
            {**base, "number": 2, "author": {"login": "app/github-actions"}},
        ]
        orig = ss.gh
        ss.gh = lambda *a, **k: json.dumps(items)
        try:
            self.assertEqual([e["number"] for e in ss.load_existing("o/r")], [2])
        finally:
            ss.gh = orig

    def test_risk_accepted_is_never_reopened(self):
        g = ss.group_by_issue(ss.merge([raw_finding({"GHSA-bbbb-bbbb-bbbb"})]))
        c = ss.plan(g, [], complete=True, scan_time=self.T)[0]
        by_reason = existing_from(c, 1, "CLOSED")
        by_reason["state_reason"] = "NOT_PLANNED"
        by_label = existing_from(c, 2, "CLOSED")
        by_label["labels"] = [*by_label["labels"], "risk-accepted"]
        self.assertEqual(ss.plan(g, [by_reason], complete=True, scan_time=self.T), [])
        self.assertEqual(ss.plan(g, [by_label], complete=True, scan_time=self.T), [])
        completed = existing_from(c, 3, "CLOSED")
        completed["state_reason"] = "COMPLETED"
        acts = ss.plan(g, [completed], complete=True, scan_time=self.T)
        self.assertEqual(acts[0]["op"], "reopen")

    def test_prerelease_installed_still_finds_the_stable_fix(self):
        self.assertEqual(ss.pick_fixed("2.0.0-beta.3", ["2.0.0"]), "2.0.0")
        self.assertIsNone(ss.pick_fixed("2.0.0", ["2.0.0-rc.1"]))
        self.assertEqual(ss.pick_fixed("1.2.3", ["1.2.10", "1.3.0"]), "1.2.10")

    def test_fixed_version_ignores_git_ranges(self):
        root = Path(tempfile.mkdtemp())
        v = vuln("PYSEC-1", name="jinja2", eco="PyPI")
        commit = "3a1a2f0c9d8e7b6a5f4e3d2c1b0a9f8e7d6c5b4a"
        v["affected"][0]["ranges"] = [
            {"type": "GIT", "events": [{"introduced": "0"}, {"fixed": commit}]},
            {"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "3.1.4"}]},
        ]
        doc = osv_doc(root, [v], version="3.1.0", name="jinja2", eco="PyPI")
        self.assertEqual(ss.parse_osv(doc, root)[0]["fixed_version"], "3.1.4")
        v["affected"][0]["ranges"] = v["affected"][0]["ranges"][:1]
        self.assertIsNone(ss.parse_osv(doc, root)[0]["fixed_version"])

    def test_untrusted_summary_is_inert(self):
        evil = (
            "Pollution @AqlanAhmed @github/security-lab ![x](https://evil.example/p.png) "
            "[c](javascript:alert(1)) <img src=x onerror=alert(1)> | `pipe`"
            "\n# heading <!-- hidden -->"
        )
        g = ss.group_by_issue(ss.merge([raw_finding({"GHSA-cccc-cccc-cccc"}, summary=evil)]))
        _, body = ss.render_issue(g[0], self.T)
        line = next(x for x in body.splitlines() if "نص خارجي" in x)
        text = line.split(":** ", 1)[1]
        self.assertTrue(text.startswith("`") and text.endswith("`"))
        self.assertEqual(text.count("`"), 2)  # one code span; the backticks inside were neutralised
        self.assertNotIn("\n# heading", body)

    def test_summary_is_capped_and_single_line(self):
        out = ss.one_line("a\n\nb " * 500, 200)
        self.assertLessEqual(len(out), 200)
        self.assertNotIn("\n", out)

    def test_hostile_ids_cannot_break_the_marker_or_the_title(self):
        g = ss.group_by_issue(ss.merge([raw_finding({"GHSA-dddd-dddd-dddd", "X-1 } --> <b>"})]))
        title, body = ss.render_issue(g[0], self.T)
        mk = ss.parse_marker(body)
        self.assertIsNotNone(mk)
        self.assertIn("X-1 } --> <b>", mk["ids"])
        self.assertNotIn("<b>", body.splitlines()[0])
        self.assertNotIn("<", title)

    def test_body_stays_under_github_limit(self):
        items = [
            raw_finding(
                {"GHSA-ffff-ffff-ffff"}, path=f"pkgs/p{i}/package-lock.json", ver=f"1.0.{i}"
            )
            for i in range(3000)
        ]
        g = ss.group_by_issue(ss.merge(items))
        _, body = ss.render_issue(g[0], self.T)
        self.assertLess(len(body), 65536)
        self.assertIn("أخرى", body)


class Apply(unittest.TestCase):
    def test_one_failing_action_does_not_stop_the_rest(self):
        calls = []

        def fake(repo, a):
            calls.append(a["op"])
            if a["op"] == "update":
                raise RuntimeError("boom")

        orig, orig_sleep = ss.apply_one, ss.time.sleep
        ss.apply_one, ss.time.sleep = fake, lambda _s: None
        try:
            actions = [{"op": "update", "number": 1}, {"op": "close", "number": 2}]
            counts, errors = ss.apply("o/r", actions)
        finally:
            ss.apply_one, ss.time.sleep = orig, orig_sleep
        self.assertEqual(calls, ["update", "close"])
        self.assertEqual((counts["close"], counts["update"], len(errors)), (1, 0, 1))


if __name__ == "__main__":
    unittest.main()
