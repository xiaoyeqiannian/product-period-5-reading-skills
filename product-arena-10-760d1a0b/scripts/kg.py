#!/usr/bin/env python3
"""Evidence-bound literature graph toolkit, Python 3.10+, standard library only.

The host Agent performs semantic extraction. This program validates provenance,
compiles explicit alignments, preserves claim context, queries, and exports.
It does NOT treat matching text as proof that a scientific assertion is true.
"""
import argparse
import copy
import csv
import hashlib
import html
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

VERSION = "2.0.0"


def norm(s):
    return " ".join(unicodedata.normalize("NFC", str(s)).split())


def digest(x):
    raw = json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def require(test, message):
    if not test:
        raise ValueError(message)


def text(element):
    return norm("".join(element.itertext())) if element is not None else ""


def jats_document(xml, source_id):
    """Preserve publisher paragraph IDs; label fallback XPath as a local locator."""
    raw = Path(xml).read_bytes()
    require(b"<!ENTITY" not in raw.upper(), "XML entity declarations are unsupported")
    root = ET.fromstring(raw)
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    meta = root.find("./front/article-meta")
    require(meta is not None, "No JATS article-meta: supply a normalized corpus")
    doi = next((text(x) for x in meta.findall("article-id")
                if x.get("pub-id-type") == "doi"), None)
    authors = [norm(text(x.find("given-names")) + " " + text(x.find("surname")))
               for x in meta.findall(".//contrib[@contrib-type='author']/name")]
    paragraphs = []

    def walk(node, xpath, section=""):
        if node.tag == "sec":
            section = text(node.find("title")) or section
        if node.tag in ("p", "table-wrap"):
            # Tables are one block: never guess which value belongs to a header.
            pid = node.get("id") or "xpath:" + xpath
            paragraphs.append({"paragraph_id": pid, "text": text(node),
                               "section": section,
                               "locator": {"kind": "jats_id" if node.get("id") else "xml_xpath",
                                           "value": node.get("id") or xpath}})
            return
        counts = defaultdict(int)
        for child in node:
            counts[child.tag] += 1
            walk(child, f"{xpath}/{child.tag}[{counts[child.tag]}]", section)

    for i, abstract in enumerate(meta.findall("abstract"), 1):
        walk(abstract, f"/article/front/article-meta/abstract[{i}]", "Abstract")
    body = root.find("body")
    if body is not None:
        walk(body, "/article/body")
    require(paragraphs, "No JATS text paragraphs found")
    return {"source_id": source_id, "doi": doi, "title": text(meta.find("title-group/article-title")),
            "authors": authors, "license": text(meta.find("permissions/license")) or "not_reported",
            "origin": str(xml), "file_sha256": hashlib.sha256(raw).hexdigest(),
            "text_transform": "JATS itertext, NFC and whitespace normalization; inspect XML for formula semantics",
            "paragraphs": paragraphs}


def corpus_index(corpus):
    require(isinstance(corpus.get("documents"), list) and corpus["documents"], "documents must be nonempty")
    sources, paragraphs, dois = {}, {}, {}
    for doc in corpus["documents"]:
        sid = doc.get("source_id")
        require(isinstance(sid, str) and sid, "source_id must be a nonempty string")
        require(sid not in sources, f"duplicate source_id: {sid}")
        require(doc.get("title"), f"missing title for {sid}")
        doi = (doc.get("doi") or "").lower().removeprefix("https://doi.org/")
        if doi:
            require(doi not in dois, f"duplicate DOI is one paper, not independent sources: {doi}")
            dois[doi] = sid
        require(doc.get("paragraphs"), f"missing paragraphs for {sid}")
        for p in doc["paragraphs"]:
            pid = p.get("paragraph_id")
            require(isinstance(pid, str) and pid, f"missing paragraph_id in {sid}")
            require((sid, pid) not in paragraphs, f"duplicate paragraph: {sid}/{pid}")
            require(isinstance(p.get("text"), str) and norm(p["text"]), f"empty text: {sid}/{pid}")
            require(p.get("locator", {}).get("kind") in {"jats_id", "xml_xpath", "source_paragraph", "pdf_page", "text_lines"},
                    f"explicit locator kind required: {sid}/{pid}")
            paragraphs[(sid, pid)] = p
        sources[sid] = {k: copy.deepcopy(v) for k, v in doc.items() if k != "paragraphs"}
        sources[sid]["content_sha256"] = digest(doc["paragraphs"])
    return sources, paragraphs


def verify_evidence(refs, paragraphs):
    require(isinstance(refs, list) and refs, "each entity/claim/alignment needs evidence")
    result = []
    for ref in refs:
        key = (ref.get("source_id"), ref.get("paragraph_id"))
        require(key in paragraphs, f"unresolved evidence locator: {key}")
        quote = norm(ref.get("quote", ""))
        require(quote and len(quote) <= 1200, f"short quote required (1..1200 characters): {key}")
        require(quote in norm(paragraphs[key]["text"]), f"quote not found in paragraph: {key}")
        result.append({"source_id": key[0], "paragraph_id": key[1], "quote": quote,
                       "section": paragraphs[key].get("section", ""),
                       "locator": paragraphs[key]["locator"],
                       "paragraph_sha256": digest(paragraphs[key]["text"])})
    return result


def build(corpus, annotations, previous=None):
    sources, paragraphs = corpus_index(corpus)
    entities, claims = {}, []
    for candidate in annotations.get("entities", []):
        e = copy.deepcopy(candidate)
        key = e.get("key")
        require(isinstance(key, str) and key and key not in entities, f"duplicate/missing entity key: {key}")
        require(e.get("source_id") in sources, f"unknown entity source: {key}")
        require(e.get("label") and e.get("kind"), f"entity label/kind required: {key}")
        require(e.get("identity") in {"concept", "instance"}, f"concept/instance required: {key}")
        require(isinstance(e.get("mentions"), list) and e["mentions"], f"entity mentions required: {key}")
        e["evidence"] = verify_evidence(e["mentions"], paragraphs)
        for mention, verified in zip(e["mentions"], e["evidence"]):
            verified.update(member_key=key, surface=mention.get("surface"))
            require(verified["source_id"] == e["source_id"], f"entity must be source-scoped: {key}")
            require(norm(mention.get("surface", "")) and norm(mention["surface"]) in verified["quote"],
                    f"mention surface absent from quote: {key}")
        e["aliases"] = sorted(set([e["label"]] + e.get("aliases", []) + [m["surface"] for m in e["mentions"]]))
        # Aliases must be attested; the display label may be a normalized translation.
        for alias in e.get("aliases", []):
            require(alias == e["label"] or any(norm(alias) in x["quote"] for x in e["evidence"]),
                    f"unattested alias: {key}/{alias}")
        entities[key] = e

    require(entities, "No entities; return an honest partial result instead of an empty successful graph")
    parent = {k: k for k in entities}

    def find(k):
        while parent[k] != k:
            k = parent[k]
        return k

    decisions = []
    for d in annotations.get("alignments", []):
        d = copy.deepcopy(d)
        left, right = d.get("left"), d.get("right")
        require(left in entities and right in entities and left != right, "alignment endpoints invalid")
        require(d.get("decision") in {"merge", "keep_separate", "uncertain"}, "alignment decision invalid")
        require(d.get("reason"), "alignment reason required")
        d["evidence"] = verify_evidence(d.get("evidence"), paragraphs)
        require({entities[left]["source_id"], entities[right]["source_id"]} <= {x["source_id"] for x in d["evidence"]},
                "alignment must cite both source scopes")
        if d["decision"] == "merge":
            require(entities[left]["identity"] == entities[right]["identity"] == "concept",
                    "automatic compilation does not merge physical/model/dataset instances")
            require(entities[left]["kind"] == entities[right]["kind"], "cannot merge different entity kinds")
            require(d.get("basis") in {"explicit_definition", "same_identifier", "same_concept_in_context"},
                    "merge requires a stated identity basis, not name similarity")
            a, b = sorted([find(left), find(right)])
            parent[b] = a
        decisions.append(d)
    for d in decisions:
        require(d["decision"] == "merge" or find(d["left"]) != find(d["right"]),
                "transitive merge contradicts keep_separate/uncertain decision")

    prior_registry = (previous or {}).get("registry", {})
    if previous:
        require(set(prior_registry) <= set(entities), "incremental build must retain all old entity keys")
        for sid, source in previous.get("sources", {}).items():
            require(sid in sources and source["content_sha256"] == sources[sid]["content_sha256"],
                    f"source content changed: {sid}; use a distinct versioned source_id")
        require(previous.get("case_id") == annotations.get("case_id"), "incremental case_id changed")
        for key, old in previous.get("entity_fingerprints", {}).items():
            require(old == digest({k: entities[key][k] for k in ["source_id", "kind", "identity", "label"]}),
                    f"existing entity identity changed: {key}")

    groups = defaultdict(list)
    for key in entities:
        groups[find(key)].append(key)
    registry, nodes, redirects = {}, [], dict((previous or {}).get("redirects", {}))
    previous_order = [n["id"] for n in (previous or {}).get("nodes", [])]
    # A prior merged node must not be silently split by changing decisions.
    prior_groups = defaultdict(set)
    for key, nid in prior_registry.items():
        prior_groups[nid].add(find(key))
    require(all(len(g) == 1 for g in prior_groups.values()), "incremental updates cannot silently split old merged nodes")
    for keys in sorted(groups.values(), key=lambda x: min(x)):
        keys.sort()
        old = {prior_registry[k] for k in keys if k in prior_registry}
        nid = next((i for i in previous_order if i in old), "n-" + digest(keys[0])[:20])
        for retired in old - {nid}:
            redirects[retired] = nid
        for key in keys:
            registry[key] = nid
        representative = entities[keys[0]]
        nodes.append({"id": nid, "label": representative["label"], "kind": representative["kind"],
                      "identity": representative["identity"], "member_keys": keys,
                      "source_ids": sorted({entities[k]["source_id"] for k in keys}),
                      "aliases": sorted({a for k in keys for a in entities[k]["aliases"]}),
                      "evidence": [ev for k in keys for ev in entities[k]["evidence"]]})
    # Keep old IDs resolvable across a chain of later explicit merges.
    for retired in redirects:
        target, seen = redirects[retired], {retired}
        while target in redirects:
            require(target not in seen, "redirect cycle")
            seen.add(target)
            target = redirects[target]
        redirects[retired] = target

    claim_keys = set()
    for claim in annotations.get("claims", []):
        c = copy.deepcopy(claim)
        require(c.get("key") and c["key"] not in claim_keys, "duplicate/missing claim key")
        claim_keys.add(c["key"])
        require(c.get("subject") in entities and c.get("object") in entities, "dangling claim endpoint")
        require(c.get("predicate") and c.get("statement"), "claim predicate and statement required")
        require(c.get("polarity") in {"positive", "negative", "uncertain"}, "claim polarity required")
        require(c.get("evidence_kind") in {"direct", "reported", "hypothesis", "derived"}, "evidence_kind required")
        require(isinstance(c.get("conditions"), dict) and c["conditions"], "conditions required; use explicit not_reported")
        require(c.get("attribution"), "claim attribution required")
        c["evidence"] = verify_evidence(c.get("evidence"), paragraphs)
        claim_sources = {x["source_id"] for x in c["evidence"]}
        require(len(claim_sources) == 1, "each claim is source-scoped; retain cross-paper claims separately")
        claim_source = next(iter(claim_sources))
        require(entities[c["subject"]]["source_id"] == entities[c["object"]]["source_id"] == claim_source,
                "claim endpoints must be extracted in the claim's source, then explicitly aligned")
        c.update(id="c-" + digest([claim_source, c["key"]])[:20], source_id=claim_source,
                 subject_key=c["subject"], object_key=c["object"],
                 subject=registry[c["subject"]], object=registry[c["object"]])
        claims.append(c)

    # Comparing different conditions does not establish a contradiction.
    conflicts = []
    buckets = defaultdict(list)
    for c in claims:
        buckets[(c["subject"], c["predicate"], c["object"], digest(c["conditions"]))].append(c)
    for bucket in buckets.values():
        if {c["polarity"] for c in bucket} >= {"positive", "negative"}:
            conflicts.append({"kind": "opposed_polarity_same_recorded_conditions",
                              "claim_ids": [c["id"] for c in bucket],
                              "status": "needs_semantic_review; no claim discarded"})
    for conflict in annotations.get("conflicts", []):
        require(conflict.get("reason") and set(conflict.get("claim_keys", [])) <= claim_keys
                and len(conflict.get("claim_keys", [])) >= 2, "manual conflict requires existing claims and reason")
        conflicts.append(copy.deepcopy(conflict))

    if previous:
        old_claims = {c["id"]: c for c in previous.get("claims", [])}
        new_claims = {c["id"]: c for c in claims}
        require(set(old_claims) <= set(new_claims), "incremental build must retain old claims")
        for cid, old in old_claims.items():
            # Canonical endpoint IDs may change after an explicit merge, facts may not.
            require({k: v for k, v in old.items() if k not in {"subject", "object"}} ==
                    {k: v for k, v in new_claims[cid].items() if k not in {"subject", "object"}},
                    f"old claim mutated: {cid}; preserve it and add a separately versioned correction")
    graph = {"schema_version": "1.0", "tool_version": VERSION, "case_id": annotations.get("case_id"),
             "status": "provenance_validated_semantics_not_machine_verified",
             "sources": sources, "nodes": nodes, "claims": claims, "registry": registry,
             "entity_fingerprints": {k: digest({f: e[f] for f in ["source_id", "kind", "identity", "label"]}) for k, e in entities.items()},
             "redirects": redirects, "alignments": decisions, "conflicts": conflicts,
             "uncertainty": annotations.get("uncertainty", []),
             "validation_limits": ["Quote presence is checked, semantic entailment is reviewed by the host Agent.",
                                   "Conflict discovery is conservative; numeric and conditional conflicts need semantic review.",
                                   "No completeness, benchmark improvement or scientific replication score is inferred."]}
    require(graph["case_id"], "case_id required")
    old_keys = set(prior_registry)
    old_claim_ids = {c["id"] for c in (previous or {}).get("claims", [])}
    graph["changes"] = {"added_entity_keys": sorted(set(entities) - old_keys),
                        "added_claim_ids": [c["id"] for c in claims if c["id"] not in old_claim_ids],
                        "new_redirects": {k: v for k, v in redirects.items() if (previous or {}).get("redirects", {}).get(k) != v},
                        "preserved_entity_keys": sorted(old_keys)}
    return graph


def query(graph, spec):
    """One-hop directed claims with exact selectors; no inferred transitive facts."""
    allowed = {"id", "question", "entity", "predicate", "direction", "source_id", "polarity", "evidence_kind", "conditions"}
    require(not (set(spec) - allowed), f"unsupported query fields: {sorted(set(spec) - allowed)}")
    direction = spec.get("direction", "out")
    require(direction in {"out", "in", "both"}, "query direction invalid")
    require(spec.get("id") and spec.get("question"), "query id and question required")
    lookup = spec.get("entity")
    selected = set()
    for n in graph["nodes"]:
        if lookup is None or lookup == n["id"] or lookup in n["member_keys"] or lookup in n["aliases"]:
            selected.add(n["id"])
    if lookup in graph.get("redirects", {}):
        selected.add(graph["redirects"][lookup])
    rows = []
    for c in graph["claims"]:
        if not ((direction in {"out", "both"} and c["subject"] in selected) or
                (direction in {"in", "both"} and c["object"] in selected)):
            continue
        if any(k in spec and c[k] != spec[k] for k in ("predicate", "source_id", "polarity", "evidence_kind")):
            continue
        if any(c["conditions"].get(k) != v for k, v in spec.get("conditions", {}).items()):
            continue
        rows.append(copy.deepcopy(c))
    members = {x for c in rows for x in (c["subject"], c["object"])}
    status = "answered" if rows else "no_supported_result"
    if lookup is not None and len(selected) > 1:
        status = "ambiguous_entity"
    return {"id": spec["id"], "question": spec["question"], "executed_query": spec, "status": status,
            "matched_entity_ids": sorted(selected), "claims": rows,
            "subgraph": {"nodes": [n for n in graph["nodes"] if n["id"] in members], "claim_ids": [c["id"] for c in rows]},
            "uncertain_claim_ids": [c["id"] for c in rows if c["polarity"] == "uncertain" or c["evidence_kind"] in {"hypothesis", "reported", "derived"}],
            "unresolved_conflicts": [c for c in graph.get("conflicts", []) if set(c.get("claim_ids", [])) & {x["id"] for x in rows}
                                     or set(c.get("claim_keys", [])) & {x["key"] for x in rows}],
            "interpretation": "No returned claim means no support in this extracted corpus, not evidence of absence. Ambiguous selectors require an ID or member key."}


def export(graph, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    write(directory / "graph.json", graph)
    for name, rows, fields in [("nodes", graph["nodes"], ["id", "label", "kind", "identity", "member_keys", "source_ids", "aliases", "evidence"]),
                               ("claims", graph["claims"], ["id", "subject", "predicate", "object", "source_id", "statement", "polarity", "evidence_kind", "conditions", "attribution", "evidence"])]:
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fields, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: json.dumps(row.get(k), ensure_ascii=False) if isinstance(row.get(k), (dict, list)) else row.get(k) for k in fields})
    dot = ["digraph literature {", '  graph [rankdir="LR"];', '  node [shape="box"];']
    for n in graph["nodes"]:
        dot.append(f'  {json.dumps(n["id"])} [label={json.dumps(n["label"] + chr(10) + n["kind"], ensure_ascii=False)}];')
    for c in graph["claims"]:
        style = "solid" if c["evidence_kind"] == "direct" and c["polarity"] == "positive" else "dashed"
        dot.append(f'  {json.dumps(c["subject"])} -> {json.dumps(c["object"])} [label={json.dumps(c["predicate"] + " | " + c["source_id"] + " | " + c["polarity"], ensure_ascii=False)},style="{style}"];')
    (directory / "graph.dot").write_text("\n".join(dot) + "\n}\n", encoding="utf-8")
    # Deterministic readable claim view, scalable and editable without Graphviz.
    height = 130 + 105 * max(1, len(graph["claims"]))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="{height}" viewBox="0 0 1280 {height}">',
           '<rect width="100%" height="100%" fill="#f5f7fb"/>',
           '<style>text{font-family:Arial,sans-serif;fill:#162b45}.small{font-size:13px}.title{font-size:24px;font-weight:700}</style>',
           '<defs><marker id="a" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto"><path d="M0,0 L9,3 L0,6" fill="#5e7290"/></marker></defs>',
           '<text x="30" y="38" class="title">Evidence-bound literature graph</text>',
           f'<text x="30" y="65" class="small">{len(graph["sources"])} sources · {len(graph["nodes"])} entities · {len(graph["claims"])} source-scoped claims · arrows retain direction</text>']
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    for i, c in enumerate(graph["claims"]):
        y = 90 + i * 105
        for x, label in [(30, labels[c["subject"]]), (900, labels[c["object"]])]:
            svg.append(f'<rect x="{x}" y="{y}" width="345" height="42" rx="7" fill="white" stroke="#c5d0e2"/>')
            svg.append(f'<text x="{x+12}" y="{y+26}" font-size="14">{html.escape(label[:43])}</text>')
        svg.append(f'<line x1="385" y1="{y+28}" x2="888" y2="{y+28}" stroke="#5e7290" marker-end="url(#a)"/>')
        svg.append(f'<text x="400" y="{y+15}" font-size="14">{html.escape(c["predicate"] + " | " + c["polarity"])}</text>')
        loc = "; ".join(x["source_id"] + ":" + x["paragraph_id"] for x in c["evidence"])
        svg.append(f'<text x="35" y="{y+63}" class="small">{html.escape(loc[:160])}</text>')
        svg.append(f'<text x="35" y="{y+83}" class="small">{html.escape(c["evidence_kind"] + " | " + json.dumps(c["conditions"], ensure_ascii=False)[:150])}</text>')
    svg.append("</svg>")
    (directory / "graph.svg").write_text("\n".join(svg), encoding="utf-8")
    return {"sources": len(graph["sources"]), "nodes": len(graph["nodes"]), "claims": len(graph["claims"]),
            "conflicts": len(graph["conflicts"]), "quote_validation": "passed", "semantic_validation": "host_agent_responsibility"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("jats")
    p.add_argument("--xml", required=True); p.add_argument("--source-id", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("corpus")
    p.add_argument("--documents", nargs="+", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("build")
    p.add_argument("--corpus", required=True); p.add_argument("--annotations", required=True)
    p.add_argument("--previous"); p.add_argument("--out", required=True)
    p = sub.add_parser("query")
    p.add_argument("--graph", required=True); p.add_argument("--queries", required=True); p.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "jats":
        doc = jats_document(args.xml, args.source_id)
        write(args.out, doc)
        print(json.dumps({"source_id": args.source_id, "paragraphs": len(doc["paragraphs"])}))
    elif args.command == "corpus":
        corpus = {"documents": [read(p) for p in args.documents]}
        sources, paragraphs = corpus_index(corpus)
        write(args.out, corpus)
        print(json.dumps({"sources": len(sources), "paragraphs": len(paragraphs)}))
    elif args.command == "build":
        graph = build(read(args.corpus), read(args.annotations), read(args.previous) if args.previous else None)
        print(json.dumps(export(graph, args.out)))
    else:
        specs = read(args.queries)
        require(isinstance(specs, list), "queries must be a list")
        require(len({s.get("id") for s in specs}) == len(specs), "duplicate query id")
        results = [query(read(args.graph), s) for s in specs]
        write(args.out, results)
        print(json.dumps({"executed": len(results), "statuses": [r["status"] for r in results]}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, ET.ParseError) as exc:
        print(json.dumps({"status": "failed", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
