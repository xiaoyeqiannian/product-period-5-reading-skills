#!/usr/bin/env python3
"""Mechanical contract + coverage lint for /app/output/result.json.

Read-only. Uses only the Python 3 standard library. Exit codes:
  0  pass (no defects)
  1  fail (defects found; each is printed with a stable name)
  2  usage error (bad arguments / unreadable inputs)

For top-level answers check ordered slots, declared fields, sources and CSV rows.
It does NOT score science. For nested results it checks the
output_contract: case_id present as an exact string matching the case, the five
top-level fields present, status within the allowed enum, every supplied-scope
object covered exactly once with no objects outside the supplied scope, every
claim carrying evidence + location + a source_id inside the supplied scope or
coverage, and non-empty claims for answered/partial results.

Optional check `--case /input/case.json` enables cross-checking case_id and
the supplied scope (required_actual_image_files / required_literal_source_table_ids).
"""
import argparse
import csv
import math
import re
from pathlib import Path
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
    if not isinstance(case, dict):
        return None
    for key in ("organizer_supplied_scope", "supplied_scope", "scope"):
        scope = case.get(key)
        if isinstance(scope, dict):
            return scope
    return None


def scope_lists(scope):
    images = scope.get("required_actual_image_files")
    if images is None:
        images = scope.get("required_image_ids")
    if images is None:
        images = scope.get("required_images")
    tables = scope.get("required_literal_source_table_ids")
    if tables is None:
        tables = scope.get("required_tables")
    return list(images or []), list(tables or [])


def present(v):
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return any(present(x) for x in (v.values() if isinstance(v, dict) else v))
    return v is not None and (type(v) != float or math.isfinite(v))


def check_ordered(case, result, root):
    contract = case["output_contract"]
    images, tables = scope_lists(find_scope(case) or {})
    status = result.get("status")
    if status == "partial" and "limitations" in contract and not present(result.get("limitations")):
        fail("partial_limits_missing", "describe unresolved parts")
    if contract.get("status") == "answered or partial" and status not in ("answered", "partial"):
        fail("status_invalid", repr(status))
    answers = result.get("answers")
    if not isinstance(answers, list) or not answers:
        fail("answers_empty", "expected nonempty array")
        answers = []
    questions = case.get("questions", case.get("question_ids"))
    if isinstance(questions, list) and len(answers) != len(questions):
        fail("question_count", f"expected {len(questions)}, got {len(answers)}")
    # Read explicit object keys from an inline {key:description, key} template.
    template = re.search(r"\{([^{}]+)\}", str(contract["answers"]))
    fields = set()
    if template:
        for part in template[1].split(","):
            key = part.partition(":")[0].strip()
            if key.isidentifier():
                fields.add(key)
    seen = set()
    for i, a in enumerate(answers):
        if not isinstance(a, dict) or not a:
            fail("answer_invalid", str(i))
            continue
        for key in sorted(fields - a.keys()):
            fail("answer_missing_field", f"answers[{i}].{key}")
        if "value" in fields and type(a.get("value")) not in (str, int, float):
            fail("answer_invalid_value", str(i))
        for key in ("value", "source", "locator", "reason"):
            if key in a and not present(a[key]):
                fail("answer_empty_field", f"answers[{i}].{key}")
        src = a.get("source")
        if "source" in fields and (images or tables):
            if src not in images + tables:
                fail("answer_source_unknown", f"answers[{i}] {src!r}")
            else:
                seen.add(src)
        if src in images and type(a.get("value")) in (int, float) and "uncertainty" in fields:
            u = a.get("uncertainty")
            if type(u) not in (int, float) or not present(u) or u < 0:
                fail("reading_error_invalid", str(i))
    # An optional nested inventory must not contradict the primary answers.
    nested = result.get("result")
    if isinstance(nested, dict) and isinstance(nested.get("scope"), dict):
        coverage = nested["scope"].get("coverage", [])
        if not isinstance(coverage, list) or any(x not in coverage for x in images + tables):
            fail("coverage_missing", "nested inventory incomplete")
        if images and "figures" in nested and not present(nested["figures"]):
            fail("figures_empty", "nested figures missing")
    if "source" in fields:
        for image in images:
            if image not in seen:
                fail("coverage_missing", str(image))
    if tables and "tables" in contract:
        rows = result.get("tables")
        if not present(rows):
            fail("tables_empty", "required original tables")
        if "all CSV rows" in str(contract["tables"]):
            expected = []
            for name in tables:
                path = (root / name).resolve()
                if path.parent != root or path.suffix.lower() != ".csv":
                    fail("table_path_invalid", name)
                    continue
                try:
                    with path.open(encoding="utf-8-sig", newline="") as f:
                        expected.extend(csv.reader(f))
                except (OSError, UnicodeError, csv.Error) as exc:
                    fail("table_unreadable", str(exc))
            if rows != expected:
                fail("table_mismatch", "check header, row order and literal cells")
    print(json.dumps(dict(status="fail" if problems else "pass", problems=problems,
                          counts=dict(answers=len(answers), figures=len(seen.intersection(images)),
                                      tables=len(tables)))))
    return int(bool(problems))


def check_questions(ids, answers, claims, sources, missing_fatal=True):
    def nonempty(value):
        return isinstance(value, str) and bool(value.strip())

    if not isinstance(ids, list) or not ids or not all(map(nonempty, ids)):
        fail("question_list_invalid", "expected nonempty string IDs")
        return
    expected = set(ids)
    if len(expected) != len(ids):
        fail("question_list_duplicate", "IDs must be unique")
    seen = set()
    for i, item in enumerate(answers):
        q = item.get("question_id") if isinstance(item, dict) else None
        if not nonempty(q) or q not in expected:
            fail("question_unknown", f"answers[{i}] id={q!r}")
            continue
        if q in seen:
            fail("question_duplicate", q)
        seen.add(q)
        status = item.get("status")
        if status == "insufficient_evidence":
            if not nonempty(item.get("reason")):
                fail("question_reason_missing", q)
            if set(item) - {"question_id", "status", "reason"}:
                fail("question_refusal_payload", q)
            continue
        if status != "answered":
            fail("question_status_invalid", q)
            continue
        if not nonempty(item.get("answer")):
            fail("question_answer_missing", q)
        idx = item.get("claim_index")
        source = item.get("source_id")
        if (type(idx) is not int or not 0 <= idx < len(claims)
                or not isinstance(claims[idx], dict) or not nonempty(source)
                or source not in sources or claims[idx].get("source_id") != source):
            fail("question_evidence_dangling", q)
    for q in ids:
        if q not in seen and missing_fatal:
            fail("question_missing", q)


def check_cells(case, result, claims, skip_refusals=False):
    targets = case.get("question_cells")
    ids = case.get("question_ids")
    if (not isinstance(targets, dict) or not isinstance(ids, list)
            or not all(isinstance(q, str) for q in ids) or set(targets) != set(ids)):
        fail("question_cell_mapping", "expected complete independent mapping")
        return
    for a in result["answers"]:
        if not isinstance(a, dict) or not isinstance(a.get("question_id"), str):
            continue  # already reported by check_questions
        if skip_refusals and a.get("status") == "insufficient_evidence":
            continue  # auto mode: refusal answers are not cell references
        q = a["question_id"]
        target = targets.get(q)
        if not isinstance(target, dict):
            fail("question_cell_mapping", q)
            continue
        src, ix = target.get("source_id"), target.get("cell_index")
        tables = [t for t in result["tables"] if isinstance(t, dict) and t.get("source_id") == src]
        if (not isinstance(src, str) or not src.strip() or type(ix) is not int or ix < 0
                or len(tables) != 1 or tables[0].get("table_id", src) != src
                or not isinstance(tables[0].get("cells"), list)):
            fail("question_cell_target", q)
            continue
        cells = tables[0]["cells"]
        matches = [x for x in cells if isinstance(x, dict) and x.get("index") == ix]
        if ix >= len(cells) or len(matches) != 1 or type(matches[0]["index"]) is not int:
            fail("question_cell_ambiguous", q)
            continue
        j = a.get("claim_index")
        claim = claims[j] if type(j) is int and 0 <= j < len(claims) else None
        if (not isinstance(claim, dict) or a.get("source_id") != src
                or claim.get("source_id") != src
                or any(type(x.get("cell_index")) is not int or x["cell_index"] != ix
                       for x in (a, claim))
                or claim.get("location") != f"{src} / cell_index={ix} / row_or_col"):
            fail("question_cell_reference", q)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", nargs="?", help="path to result.json (default /app/output/result.json)")
    parser.add_argument("--case", help="path to case.json for case_id + scope cross-check")
    parser.add_argument("--check-questions", action="store_true",
                        help="require --case with explicit question_ids")
    parser.add_argument("--check-cells", action="store_true",
                        help="require question_ids and independent case.question_cells")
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

    # case_id: must be a string and match case.case_id verbatim (no strip/cast)
    raw_case_id = result.get("case_id")
    if not isinstance(raw_case_id, str):
        fail("case_id_not_string",
             f"result.case_id must be a string, got {type(raw_case_id).__name__}: {raw_case_id!r}")
    else:
        if not raw_case_id.strip():
            fail("case_id_missing_or_empty", "result.case_id is required")
        elif raw_case_id == "runtime-assigned":
            fail("case_id_placeholder", "case_id must not be a runtime-assigned placeholder")
        if isinstance(case, dict):
            if "case_id" not in case:
                fail("case_case_id_missing", "case.json has no case_id")
            else:
                expected_case_id = case.get("case_id")
                if not isinstance(expected_case_id, str):
                    fail("case_case_id_not_string",
                         f"case.case_id must be a string, got {type(expected_case_id).__name__}")
                elif raw_case_id != expected_case_id:
                    fail("case_id_mismatch",
                         f"result={raw_case_id!r} vs case={expected_case_id!r}")

    contract = case.get("output_contract") if isinstance(case, dict) else None
    if not isinstance(contract, dict):
        contract = {}
    flat = "answers" in contract and "result" not in contract
    required = ("case_id", "status") if flat else ("case_id", "status", "result", "claims", "uncertainties")
    for field in dict.fromkeys((*required, *contract)):
        if field not in result:
            fail("missing_top_level_field", field)

    status = result.get("status")
    if not isinstance(status, str) or status not in ALLOWED_STATUS:
        fail("status_invalid", f"status={status!r} not in {sorted(ALLOWED_STATUS)}")
    if flat:
        if args.check_questions or args.check_cells:
            fail("nested_checks_only", "explicit claim checks require nested result")
        return check_ordered(case, result, Path(args.case).resolve().parent)

    manifest_ids = []
    coverage_ids = []
    case_scope = find_scope(case)
    case_has_scope = case_scope is not None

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
            result_images, result_tables = scope_lists(result_scope)
            if case_has_scope:
                case_images, case_tables = scope_lists(case_scope)
                manifest_ids = [norm_id(v) for v in (case_images + case_tables) if norm_id(v)]
            else:
                manifest_ids = [norm_id(v) for v in (result_images + result_tables) if norm_id(v)]
            manifest_set = set(manifest_ids)

            if case_has_scope:
                for item in result_images + result_tables:
                    ident = norm_id(item)
                    if ident and ident not in manifest_set:
                        fail("scope_extra_object",
                             f"result.scope declares object {ident!r} outside the supplied scope")

            seen = {}
            for item in coverage:
                if isinstance(item, dict):
                    ident = norm_id(item.get("object_id") or item.get("source_id"))
                else:
                    ident = norm_id(item)
                if not ident:
                    fail("coverage_invalid_item", f"empty or unreadable coverage item: {item!r}")
                    continue
                seen[ident] = seen.get(ident, 0) + 1
                if ident not in manifest_set:
                    fail("coverage_extra_object",
                         f"object {ident!r} in result.scope.coverage is outside the supplied scope")
                coverage_ids.append(ident)
            for ident in manifest_ids:
                count = seen.get(ident, 0)
                if count == 0:
                    fail("coverage_missing", f"object {ident!r} not present in result.scope.coverage")
                elif count > 1:
                    fail("coverage_duplicate", f"object {ident!r} covered {count} times")
        else:
            fail("scope_missing", "result.scope is required")
    else:
        fail("result_missing", "result must be an object")

    allowed_source_ids = set(manifest_ids) | set(coverage_ids)
    claims = result.get("claims")
    if isinstance(claims, list):
        if status in ("answered", "partial") and not claims:
            fail("claims_empty_for_status",
                 f"status={status!r} requires at least one claim")
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                fail("claim_not_object", f"claims[{index}] is not an object")
                continue
            kind = claim.get("kind")
            if kind not in ALLOWED_KINDS:
                fail("claim_kind_invalid", f"claims[{index}].kind={kind!r}")
            for field in ("evidence", "source_id", "location"):
                value = claim.get(field)
                if not isinstance(value, str) or not value.strip():
                    fail("claim_missing_field", f"claims[{index}].{field} missing or empty")
            source_id = claim.get("source_id")
            if isinstance(source_id, str) and source_id.strip():
                if source_id not in allowed_source_ids:
                    fail("claim_source_unknown",
                         f"claims[{index}].source_id {source_id!r} is not in the supplied scope or coverage")
    elif "claims" in result:
        fail("claims_not_list", "claims must be a list")

    explicit_question = args.check_questions or args.check_cells
    auto_question = (not explicit_question and isinstance(case, dict)
                     and ("question_ids" in case or "question_cells" in case))
    auto_cells = (not explicit_question and isinstance(case, dict)
                  and "question_cells" in case)

    if explicit_question or auto_question:
        ids = case.get("question_ids") if isinstance(case, dict) else None
        answers = r.get("answers") if isinstance(r, dict) else None
        missing_fatal = True if explicit_question else status == "answered"
        check_questions(ids, answers if isinstance(answers, list) else [],
                        claims if isinstance(claims, list) else [], set(manifest_ids),
                        missing_fatal=missing_fatal)

    if args.check_cells or auto_cells:
        if (isinstance(case, dict) and isinstance(r, dict) and isinstance(claims, list)
                and isinstance(r.get("tables"), list) and isinstance(r.get("answers"), list)):
            check_cells(case, r, claims, skip_refusals=auto_cells)
        else:
            fail("question_cell_mapping", "missing inputs")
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
