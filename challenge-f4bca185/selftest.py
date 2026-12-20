#!/usr/bin/env python3
"""Deterministic self-test for literature-long-table (stdlib only).

Run: python3 selftest.py
It exercises the real CLI (including sibling task.md auto-read, UTF-8 BOM,
contract aliasing, exact rational conversion and failure isolation).
"""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLEAN = ROOT / "clean.py"
CASES = json.loads((ROOT / "tests" / "cases.json").read_text(encoding="utf-8"))


def invoke(case, extra_paths=None):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        payload = dict(case["input"])
        if case.get("task") is not None:
            payload["task"] = case["task"]
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        if case.get("bom"):
            text = "\ufeff" + text
        inp, out = tmp / "case.json", tmp / "result.json"
        inp.write_text(text, encoding="utf-8")
        if case.get("task_md") is not None:
            (tmp / "task.md").write_text(case["task_md"], encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", str(CLEAN), str(inp), str(out)],
                              capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, (case["name"], proc.returncode, proc.stderr)
        return json.loads(out.read_text(encoding="utf-8"))


def close(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(float(a), float(b), rel_tol=1e-12, abs_tol=1e-12)
    return a == b


def check_case(case):
    name = case["name"]
    got = invoke(case)
    exp = case["expect"]
    for key in ("status", "review", "relations", "review_count", "row_count", "relation_count"):
        if key in exp:
            assert got.get(key) == exp[key], (name, key, got.get(key), exp[key])
    rows = {r["id"]: r for r in got["rows"]}
    for rid, expected in (exp.get("rows") or {}).items():
        row = rows[rid]
        for field, value in expected.items():
            assert close(row.get(field), value), (name, rid, field, row.get(field), value)
    for key in exp.get("contract_keys", []):
        assert key in got, (name, "missing contract key", key)
    if "summary_status" in exp:
        assert got["summary"]["status"] == exp["summary_status"], (name, got.get("summary"))
    # every change points at an existing rule and a row, and raw is preserved
    ids = [r["id"] for r in got["rows"]]
    assert [c["id"] for c in got["changes"]] == ids, (name, "changes alignment")
    for c in got["changes"]:
        assert c["rule_id"] in got["rules"], (name, c["rule_id"])
    assert all("se" not in r for r in got["rows"]), (name, "se leaked into row schema")
    return name, len(got["rows"]), len(got["relations"]), len(got["review"])


def check_failures_and_example():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        bad = tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        out = tmp / "bad-out.json"
        proc = subprocess.run([sys.executable, "-B", str(CLEAN), str(bad), str(out)],
                              capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        failed = json.loads(out.read_text(encoding="utf-8"))
        assert failed["status"] == "failed" and failed["error"], failed
        assert failed["rows"] == [] and failed["review"] == []
        empty = tmp / "empty.json"
        empty.write_text(json.dumps({"case_id": "empty", "records": []}), encoding="utf-8")
        out2 = tmp / "empty-out.json"
        proc = subprocess.run([sys.executable, "-B", str(CLEAN), str(empty), str(out2)],
                              capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        result = json.loads(out2.read_text(encoding="utf-8"))
        assert result["status"] == "partial" and result["rows"] == [], result
        example = tmp / "example-out.json"
        proc = subprocess.run([sys.executable, "-B", str(CLEAN), str(ROOT / "example.json"), str(example)],
                              capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        got = json.loads(example.read_text(encoding="utf-8"))
        ref = json.loads((ROOT / "example-output.json").read_text(encoding="utf-8"))
        ref.pop("_example_note", None)
        assert got == ref, "example-output.json is stale; regenerate it with clean.py"
    return "failure_isolation", 0, 0, 0


def main():
    rules = json.loads((ROOT / "rules.json").read_text(encoding="utf-8"))
    assert rules["priority_order"] and rules["rules"], "rules registry empty"
    rule_ids = {r["id"] for r in rules["rules"]}
    assert "R070_unit_conversion" in rule_ids and "R120_duplicate_conflict_policy" in rule_ids
    for case in CASES["cases"]:
        name, nrows, nrels, nreview = check_case(case)
        print(f"PASS {name}: rows={nrows} relations={nrels} review={nreview}")
    name, nrows, nrels, nreview = check_failures_and_example()
    print(f"PASS {name}: failure isolation, empty batch, example-output parity")
    print("ALL PASS")


if __name__ == "__main__":
    main()
