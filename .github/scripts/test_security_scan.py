"""Unit tests for security_scan.py (stdlib unittest; the workflow runs them before every scan).

python3 -m unittest discover -s .github/scripts -p "test_*.py"
"""

import contextlib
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


class EndToEnd(unittest.TestCase):
    def test_report_shape_and_partial_status(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            osv = root / "osv.json"
            osv.write_text(json.dumps(osv_doc(root, [vuln("GHSA-aaaa-bbbb-cccc")])))
            out = root / "out.json"
            code = quiet_main(
                [
                    "--repo",
                    "o/r",
                    "--commit",
                    "abc",
                    "--root",
                    d,
                    "--osv",
                    str(osv),
                    "--no-issues",
                    "--npm-audit",
                    f"{d}={root / 'missing.json'}",
                    "--out",
                    str(out),
                ]
            )
            self.assertEqual(code, 1)  # npm audit output missing -> partial
            rep = json.loads(out.read_text())
            self.assertEqual(rep["schema_version"], 1)
            self.assertEqual(rep["status"], "partial")
            self.assertEqual(rep["summary"]["total"], 1)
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
            osv = Path(d) / "osv.json"
            osv.write_text(json.dumps({"results": []}))
            self.assertEqual(
                quiet_main(
                    [
                        "--repo",
                        "o/r",
                        "--root",
                        d,
                        "--osv",
                        str(osv),
                        "--exit",
                        "osv-scanner=127",
                        "--no-issues",
                        "--out",
                        str(Path(d) / "o.json"),
                    ]
                ),
                1,
            )


if __name__ == "__main__":
    unittest.main()
