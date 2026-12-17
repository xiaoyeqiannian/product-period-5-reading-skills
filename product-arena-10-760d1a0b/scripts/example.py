#!/usr/bin/env python3
"""Create a tiny explicitly SYNTHETIC interface example, not a formal answer."""
import argparse
from pathlib import Path
from kg import write


def inputs():
    texts = {"a": "Method A uses buffer P on sample S at 20 C.",
             "b": "Method B uses buffer P on sample S at 30 C."}
    corpus = {"documents": [{"source_id": sid, "title": f"SYNTHETIC example {sid}",
                            "doi": None, "license": "CC0 synthetic fixture",
                            "paragraphs": [{"paragraph_id": "p1", "text": t,
                                            "section": "Synthetic methods",
                                            "locator": {"kind": "source_paragraph", "value": "p1"}}]}
                           for sid, t in texts.items()]}
    ann = {"case_id": "synthetic-interface-example", "entities": [], "claims": [], "alignments": [],
           "uncertainty": ["Fabricated interface illustration; no scientific observations."]}
    for sid, t in texts.items():
        evidence = {"source_id": sid, "paragraph_id": "p1", "quote": t}
        for name, surface, kind, identity in [("method", "Method " + sid.upper(), "method", "concept"),
                                               ("buffer", "buffer P", "material", "concept"),
                                               ("sample", "sample S", "sample", "instance")]:
            ann["entities"].append({"key": sid + ":" + name, "source_id": sid, "label": surface,
                                    "kind": kind, "identity": identity,
                                    "mentions": [{**evidence, "surface": surface}]})
        ann["claims"].append({"key": sid + ":uses", "subject": sid + ":method", "predicate": "uses",
                              "object": sid + ":buffer", "statement": t, "polarity": "positive",
                              "evidence_kind": "direct", "attribution": "synthetic example author",
                              "conditions": {"temperature": "20 C" if sid == "a" else "30 C", "sample": sid + ":sample"},
                              "evidence": [evidence]})
    evidence = [{"source_id": s, "paragraph_id": "p1", "quote": t} for s, t in texts.items()]
    ann["alignments"] = [
        {"left": "a:buffer", "right": "b:buffer", "decision": "merge", "basis": "same_concept_in_context",
         "reason": "This synthetic fixture defines P as one generic buffer concept; no physical batch identity implied.", "evidence": evidence},
        {"left": "a:sample", "right": "b:sample", "decision": "keep_separate",
         "reason": "Same label does not identify the same specimen; conditions differ.", "evidence": evidence}]
    queries = [{"id": "q1", "question": "Which methods use buffer P, in which conditions?", "entity": "buffer P", "direction": "in"},
               {"id": "q2", "question": "Which buffer does method A use at 20 C?", "entity": "a:method", "conditions": {"temperature": "20 C"}},
               {"id": "q3", "question": "Does method B support clinical efficacy?", "entity": "b:method", "predicate": "supports_efficacy"}]
    return corpus, ann, queries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    for name, data in zip(("corpus", "annotations", "queries"), inputs()):
        write(Path(args.out) / (name + ".json"), data)
    print("Created SYNTHETIC interface inputs only; run kg.py build and query.")
