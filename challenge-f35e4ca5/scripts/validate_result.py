#!/usr/bin/env python3
"""Mechanical contract + coverage lint for /app/output/result.json.

Read-only. Uses only the Python 3 standard library. Exit codes:
  0  pass (no defects)
  1  fail (defects found; each is printed with a stable name)
  2  usage error (bad arguments / unreadable inputs)

It does NOT score science; it verifies the deliverable respects the
output_contract: case_id present and matching the case, the five top-level
fields present, status within the allowed enum, every supplied-scope object
covered exactly once, and every claim carrying evidence + location.

Optional check `--case /input/case.json` enables cross-checking case_id and
the supplied scope (required_actual_image_files / required_literal_source_table_ids).
"""
import argparse
import json
import os
import sys

ALLOWED_STATUS = {"answered", "partial", "insufficient_evidence", "input_error"}
ALLOWED_KINDS = {
    "direct_observation",
    "approximate_reading",
    "inference",
    "not_reported",
    "unreadable",
    "conflict",
}

problems = []


def fail(name, detail):
    problems.append(f"{name}: {detail}")


def norm_id(value):
    if value is None:
        return ""
    return str(value).strip()


def find_scope(case):
    """Best-effort extraction of the supplied scope from a case.json dict."""
    for key in ("organizer_supplied_scope", "supplied_scope", "scope"):
        scope = case.get(key)
        if isinstance(scope, dict):
            return scope
    return {}


def collect_scope_ids(case, result_scope):
    """Return (images, tables) sets of expected object ids."""
    images = []
    tables = []
    if isinstance(case, dict):
        scope = find_scope(case)
        images = scope.get("required_actual_image_files") or scope.get("required_images") or []
        tables = scope.get("required_literal_source_table_ids") or scope.get("required_tables") or []
    if isinstance(result_scope, dict):
        if not images:
            images = result_scope.get("required_images") or []
        if not tables:
            tables = result_scope.get("required_tables") or []
    return [norm_id(v) for v in (images or []) if norm_id(v)], [norm_id(v) for v in (tables or []) if norm_id(v)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", nargs="?", help="path to result.json (default /app/output/result.json)")
    parser.add_argument("--case", help="path to case.json for case_id + scope cross-check")
    args = parser.parse_args()

    result_path = args.result or "/app/output/result.json"
    if not os.path.exists(result_path):
        print(json.dumps({"status": "fail", "problems": [f"result_absent: {result_path}"], "counts": {}}))
        return 1

    try:
        result = json.loads(open(result_path, encoding="utf-8").read())
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail", "problems": [f"result_json_invalid: {exc}"], "counts": {}}))
        return 1

    if not isinstance(result, dict):
        fail("result_not_object", "top-level result.json must be an object")
        print(json.dumps({"status": "fail", "problems": problems, "counts": {}}))
        return 1

    case = None
    if args.case:
        if not os.path.exists(args.case):
            fail("case_absent", f"case path does not exist: {args.case}")
        else:
            try:
                case = json.loads(open(args.case, encoding="utf-8").read())
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                fail("case_json_invalid", str(exc))

    # case_id
    case_id = norm_id(result.get("case_id"))
    if not case_id:
        fail("case_id_missing_or_empty", "result.case_id is required")
    elif case_id == "runtime-assigned":
        fail("case_id_placeholder", "case_id must not be a runtime-assigned placeholder")
    elif isinstance(case, dict):
        expected_case_id = norm_id(case.get("case_id"))
        if expected_case_id and case_id != expected_case_id:
            fail("case_id_mismatch", f"result={case_id!r} vs case={expected_case_id!r}")

    # five top-level fields
    for field in ("case_id", "status", "result", "claims", "uncertainties"):
        if field not in result:
            fail("missing_top_level_field", field)

    status = result.get("status")
    if status not in ALLOWED_STATUS:
        fail("status_invalid", f"status={status!r} not in {sorted(ALLOWED_STATUS)}")

    r = result.get("result")
    if isinstance(r, dict):
        for field in ("scope", "figures", "tables", "answers", "unprovided_objects"):
            if field not in r:
                fail("missing_result_field", f"result.{field}")
        for field in ("figures", "tables", "answers", "unprovided_objects"):
            if field in r and not isinstance(r.get(field), list):
                fail("result_field_not_list", f"result.{field}")

        result_scope = r.get("scope")
        if isinstance(result_scope, dict):
            coverage = result_scope.get("coverage")
            if not isinstance(coverage, list):
                fail("coverage_not_list", "result.scope.coverage must be a list")
                coverage = []
            images, tables = collect_scope_ids(case, result_scope)
            expected = images + tables
            seen = {}
            for item in coverage:
                ident = norm_id(item.get("object_id") or item.get("source_id") if isinstance(item, dict) else item)
                seen[ident] = seen.get(ident, 0) + 1
            for ident in expected:
                count = seen.get(ident, 0)
                if count == 0:
                    fail("coverage_missing", f"object {ident!r} not present in result.scope.coverage")
                elif count > 1:
                    fail("coverage_duplicate", f"object {ident!r} covered {count} times")
        else:
            fail("scope_missing", "result.scope is required")
    else:
        fail("result_missing", "result must be an object")

    claims = result.get("claims")
    if isinstance(claims, list):
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                fail("claim_not_object", f"claims[{index}] is not an object")
                continue
            kind = claim.get("kind")
            if kind not in ALLOWED_KINDS:
                fail("claim_kind_invalid", f"claims[{index}].kind={kind!r}")
            for field in ("evidence", "source_id", "location"):
                if not norm_id(claim.get(field)):
                    fail("claim_missing_field", f"claims[{index}].{field} missing or empty")
    elif "claims" in result:
        fail("claims_not_list", "claims must be a list")

    print(json.dumps(
        {
            "status": "fail" if problems else "pass",
            "problems": problems,
            "counts": {
                "claims": len(claims) if isinstance(claims, list) else 0,
                "figures": len(r.get("figures") or []) if isinstance(r, dict) else 0,
                "tables": len(r.get("tables") or []) if isinstance(r, dict) else 0,
            },
        },
        ensure_ascii=False,
    ))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())