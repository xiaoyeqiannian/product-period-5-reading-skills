#!/usr/bin/env python3
"""Evidence review ledger. Records human/agent assessments; never proves entailment."""
import argparse
import copy
import json
import sys
import kg

ASPECTS = ("endpoints_direction", "relation_polarity", "conditions_numbers", "attribution_kind")
DECISIONS = {"supported", "unsupported", "uncertain"}


def assess(corpus, annotations, plan, reviews=None):
    sources, paragraphs = kg.corpus_index(corpus)
    graph = kg.build(corpus, annotations)
    claims = {c["key"]: c for c in graph["claims"]}
    reviews = reviews or {"claims": []}
    entries = {}
    for r in reviews.get("claims", []):
        key = r.get("claim_key")
        kg.require(key in claims and key not in entries, "unknown/duplicate review claim_key")
        c = claims[key]
        kg.require(r.get("claim_sha256") == kg.digest(c), "stale review: claim fingerprint changed")
        kg.require(r.get("reviewer") and r.get("method"), "reviewer and method required")
        aspects = r.get("aspects", {})
        kg.require(set(aspects) == set(ASPECTS), "review all four semantic aspects explicitly")
        for name, a in aspects.items():
            kg.require(a.get("decision") in DECISIONS and str(a.get("reason", "")).strip(),
                       "semantic aspect needs a decision and substantive reason")
            refs = kg.verify_evidence(a.get("evidence"), paragraphs)
            kg.require(all(x["source_id"] == c["source_id"] for x in refs), "review evidence must be source-scoped")
        states = {a["decision"] for a in aspects.values()}
        entries[key] = dict(copy.deepcopy(r), decision=("unsupported" if "unsupported" in states else
                            "uncertain" if "uncertain" in states else "supported"))
    rows = []
    for key, c in claims.items():
        rows.append({"claim_key": key, "claim_sha256": kg.digest(c), "claim": c,
                     "review": entries.get(key), "decision": entries.get(key, {}).get("decision", "pending")})
    questions = plan.get("questions", [])
    kg.require(isinstance(questions, list) and questions, "nonempty questions plan required")
    seen = set()
    coverage = []
    omitted_sources = {}
    for q in questions:
        kg.require(q.get("id") and q["id"] not in seen and q.get("question"), "unique question id/text required")
        seen.add(q["id"])
        kg.require(isinstance(q.get("sources"), dict) and q["sources"], "question source targets required")
        omitted_sources[q["id"]] = sorted(set(sources) - set(q["sources"]))
        for sid in omitted_sources[q["id"]]:
            coverage.append({"question_id": q["id"], "question": q["question"], "source_id": sid,
                             "claim_keys": [], "status": "not_targeted",
                             "scope": "source omitted from declared question plan; neither covered nor automatically failed"})
        for sid, target in q["sources"].items():
            kg.require(sid in sources, "unknown question source")
            keys = target.get("claim_keys", [])
            kg.require(len(keys) == len(set(keys)) and all(k in claims and claims[k]["source_id"] == sid for k in keys),
                       "coverage claim keys must belong to named source")
            inspected = target.get("inspected_paragraph_ids", [])
            kg.require(all((sid, p) in paragraphs for p in inspected), "unknown inspected paragraph")
            kg.require(not inspected or (target.get("reviewer") and target.get("inspection_note")),
                       "paragraph inspection needs reviewer and note")
            judgments = [entries.get(k, {}).get("decision", "pending") for k in keys]
            coverage.append({"question_id": q["id"], "question": q["question"], "source_id": sid,
                             "claim_keys": keys, "claim_decisions": dict(zip(keys, judgments)),
                             "inspected_paragraph_ids": inspected,
                             "inspection_note": target.get("inspection_note"),
                             "unresolved": target.get("unresolved", []),
                             "status": ("no_extracted_support" if not keys else "needs_review" if
                                        any(x != "supported" for x in judgments) else "reviewed_support"),
                             "scope": "declared target subset; not full-paper recall"})
    return {"case_id": annotations["case_id"], "type": "semantic_review_ledger_not_entailment_proof",
            "corpus_sha256": kg.digest(corpus), "annotations_sha256": kg.digest(annotations),
            "claims": rows, "coverage": coverage, "omitted_source_ids": omitted_sources,
            "counts": {state: sum(r["decision"] == state for r in rows) for state in (*sorted(DECISIONS), "pending")},
            "limits": ["Quote validity is machine checked; semantic judgments are supplied by the named reviewer.",
                       "A completed record is not independent proof; audit reasons against cited source text.",
                       "Coverage is only over declared questions and inspected paragraphs, never full-paper recall."]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("corpus", "annotations", "plan", "out"):
        p.add_argument("--" + arg, required=True)
    p.add_argument("--reviews")
    args = p.parse_args()
    try:
        result = assess(kg.read(args.corpus), kg.read(args.annotations), kg.read(args.plan),
                        kg.read(args.reviews) if args.reviews else None)
        kg.write(args.out, result)
        print(json.dumps({"status": "ledger_written", "counts": result["counts"]}))
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": str(e)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
