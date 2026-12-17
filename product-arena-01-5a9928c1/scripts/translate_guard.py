#!/usr/bin/env python3
"""Offline evidence locks, structure-aware ingest and aligned translation assembly.

Python >= 3.9, standard library only, no network access.
"""
import argparse
from collections import Counter
import hashlib
import json
import re
from pathlib import Path
import sys
import tempfile

VERSION = "1.3.0"
TOKEN = re.compile(r"\[\[KEEP_\d{6}\]\]")
NUMBER_BODY = r"[+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"

# Numbers are matched only when not glued to a Latin identifier or a decimal part.
NUMBER = re.compile(r"(?<![A-Za-z0-9_.])" + NUMBER_BODY + r"(?![A-Za-z0-9_]|\.\d)")

# Protect symbols together with quantities; the list is deliberately bounded.
UNIT = (
    r"(?:mmol|μmol|µmol|nmol|mol|mm|cm|nm|μm|µm|km|ms|μs|µs|ns|mM|μM|µM|nM|"
    r"mL|μL|µL|kg|mg|μg|µg|kPa|MPa|GPa|Pa|meV|keV|eV|mV|kV|MHz|GHz|Hz|kJ|kcal|"
    r"J|W|K|°C|°F|ppm|min|Da|kDa|bp|kb|rpm|%|m|s|h|g|L|V|A|M)"
    r"(?:[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+|\^?[−-]?\d+)?"
)
QUANTITY = re.compile(
    r"(?<![A-Za-z0-9_.])" + NUMBER_BODY
    + r"(?:\s*[±×]\s*" + NUMBER_BODY + r")?"
    + r"(?:\s*(?:to|–|—)\s*" + NUMBER_BODY + r")?"
    + r"\s*" + UNIT + r"(?:[ /·]+" + UNIT + r")*(?![A-Za-z])"
)

# Statistical notation and Greek/math symbols must survive translation verbatim.
STATISTIC = re.compile(
    r"(?<![A-Za-z0-9_])(?:p|q|n|N|t|F|r|R|R²|R2|d|OR|HR|RR|CI|SD|SE|SEM|df|χ²|χ2|κ)"
    r"\s*(?:[=<>≤≥≈]\s*)" + NUMBER_BODY + r"(?![A-Za-z0-9_])"
)
SYMBOL = re.compile(
    r"(?<![A-Za-z])(?:°[CFK]|[αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ]|"
    r"[°±×÷≈≤≥≠∼∝∞∑∏√∂∇∈∉⊂⊆∪∩→←↔])(?![A-Za-z])"
)

# Bracket numeric citations: [1], [1, 2], [1–3], [1a, 2b].
CITATION_BRACKET = re.compile(
    r"\[(?:\d+[a-z]?(?:\s*[,;–−-]\s*\d+[a-z]?)*)(?:\s*)\]"
)

# Parenthetical or bracketed author-year citations, including multiple works.
_AUTHOR_STOP = (
    "Version|Table|Tables|Figure|Figures|Fig|Figs|Section|Sections|Eq|Equation|"
    "Model|Scheme|Dataset|Release|Batch|Day|Week|Year|No|Number|Phase|Stage|Part|"
    "Chapter|Appendix|Supplementary|Extended"
)
_AUTHOR_WORD = r"(?!(?:" + _AUTHOR_STOP + r")\b)[A-Z][A-Za-z'’\-]+"
_AUTHOR = r"(?:" + _AUTHOR_WORD + r"(?:\s+(?:et\s+al\.?|and|&|" + _AUTHOR_WORD + r")){0,3})"
_YEAR = r"(?:19|20)\d{2}[a-z]?"
_AUTHOR_YEAR_UNIT = (
    r"(?:" + _AUTHOR + r"\s*,\s*" + _YEAR
    + r"|" + _AUTHOR + r"\s+et\s+al\.?,?\s*(?:\(\s*)?" + _YEAR + r"(?:\s*\))?"
    + r"|" + _AUTHOR_WORD + r"\s*&\s*" + _AUTHOR_WORD + r"\s*,?\s*" + _YEAR
    + r"|" + _AUTHOR_WORD + r"\s+" + _YEAR + r")"
)
AUTHOR_YEAR = re.compile(
    r"(?<![A-Za-z])(?:" + _AUTHOR_YEAR_UNIT + r")"
    r"(?:\s*,\s*[a-z](?:\s*,\s*[a-z])*)?"
    r"(?:\s*,\s*(?:p\.?|pp\.?|pages?)\s*[A-Za-z0-9.\-]+)?"
)

# Figure/table/equation/section references, including Supplementary / Extended Data.
CROSS_REFERENCE = re.compile(
    r"\b(?:(?:Supplementary|Supplemental|Extended\s+Data)\s+)?"
    r"(?:Figs?\.?|Figures?|Tables?|Eqs?\.?|Equations?|Sections?|Notes?|Supplementary\s+Methods)"
    r"\s+(?:\(\s*[A-Z]?\d+(?:[.\-]\d+)*(?:[a-z])?\s*\)"
    r"|[A-Z]?\d+(?:[.\-]\d+)*(?:[a-z])?(?:\s*\([a-z]\))?)",
    re.I,
)

PATTERNS = [
    ("formula", re.compile(r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\$)[^$\n]+?(?<!\\)\$")),
    ("citation", CITATION_BRACKET),
    ("citation", AUTHOR_YEAR),
    ("cross_reference", CROSS_REFERENCE),
    ("statistic", STATISTIC),
    ("quantity", QUANTITY),
    ("symbol", SYMBOL),
    ("number", NUMBER),
]

CUES = {
    "negation": r"\b(?:not|no|neither|nor|without|fails?\s+to|does\s+not|cannot|can't)\b|不|未|无|否|非",
    "bound_or_condition": r"\b(?:only|unless|at least|at most|up to|no more than|provided that|except)\b|[<>≤≥]|仅|只|至少|至多",
    "modality": r"\b(?:may|might|could|suggest\w*|possibly|likely|appears?\s+to)\b|可能|提示|推测",
    "comparison_or_reference": r"\b(?:than|respectively|former|latter|whereas|however|although|this|these|it)\b|相比|分别|然而|前者|后者",
    "causal_relation": r"\b(?:because|therefore|caus\w*|due to|correlat\w*|leads?\s+to)\b|导致|相关|因此",
    "quantifier": r"\b(?:only|all|both|each|every|few|several|most|some)\b|仅|所有|各自|每个",
    "statistics": r"\b(?:significantly|confidence interval|CI|SD|SE|SEM|p\s*[=<>≤≥]|n\s*=|N\s*=)\b|显著",
    "direction": r"\b(?:increased?|decreased?|higher|lower|greater|less|compared\s+with|by)\b|升高|降低|高于|低于",
}

ABBREVIATIONS = {
    "e.g.", "i.e.", "et al.", "al.", "fig.", "figs.", "eq.", "eqs.", "vs.",
    "etc.", "approx.", "ca.", "no.", "ref.", "refs.", "sec.", "sect.",
    "suppl.", "inc.", "dr.", "prof.", "mr.", "mrs.", "ms.", "cf.", "resp.",
}

HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+\S")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
CAPTION = re.compile(
    r"^\s*(?:(?:Supplementary|Supplemental|Extended\s+Data)\s+)?"
    r"(?:Fig(?:ure)?s?\.?|Table|Box|Scheme|Plate)\s*[A-Z]?\d+",
    re.I,
)
LIST_MARKER = re.compile(r"^\s*(?:[-*•+]|\d+[.)]|[a-zA-Z][.)])\s+\S")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def read_json(file):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key: " + key)
            result[key] = value
        return result

    def bad_constant(value):
        raise ValueError("invalid JSON number: " + value)

    return json.loads(Path(file).read_text(encoding="utf-8"), object_pairs_hook=unique, parse_constant=bad_constant)


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        stream.write(text)
        temp = Path(stream.name)
    temp.replace(path)


def write_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def normalize_space(value):
    return re.sub(r"\s+", " ", value or "").strip()


def strip_space(value):
    return re.sub(r"\s+", "", value or "")


def split_sentences(text):
    """Deterministic, conservative sentence splitter shared by prepare and assemble."""
    text = text or ""
    sentences = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch not in ".!?。！？":
            i += 1
            continue
        j = i + 1
        while j < n and text[j] in ".!?。！？":
            j += 1
        if ch in ".!?" and j < n:
            if text[j] in "\"'”’)":
                k = j + 1
                if k < n and not text[k].isspace():
                    i = j
                    continue
                j = k
            elif not text[j].isspace():
                i = j
                continue
        k = i
        while k >= start and not text[k].isspace() and text[k] not in "([{\"'":
            k -= 1
        word = text[k + 1:i + 1]
        lowered = word.lower()
        at_sentence_start = text[start:i + 1].strip() == word
        if lowered in ABBREVIATIONS or re.match(r"^(?:[A-Za-z]\.)+$", word) or (re.match(r"^\d+\.$", word) and at_sentence_start):
            i = j
            continue
        t = j
        while t < n and text[t].isspace():
            t += 1
        if t >= n:
            piece = text[start:].strip()
            if piece:
                sentences.append(piece)
            start = n
            break
        nxt = text[t]
        if ch in "。！？" or nxt.isupper() or nxt.isdigit() or nxt in "\"'“‘$([{（" or re.match(r"[\u4e00-\u9fff]", nxt):
            piece = text[start:j].strip()
            if piece:
                sentences.append(piece)
            start = t
            i = t
            continue
        i = j
    if start < n:
        piece = text[start:].strip()
        if piece:
            sentences.append(piece)
    return sentences or ([text.strip()] if text.strip() else [])


def term_regex(term, case_sensitive=False, morphology=True):
    """Word-bounded term matcher with conservative English plural/possessive forms."""
    base = term
    if morphology and re.search(r"[A-Za-z]$", base):
        if len(base) > 1 and base[-1] in "yY" and base[-2].lower() not in "aeiou":
            core = re.escape(base[:-1]) + r"(?:y|ies)"
        elif base[-1] in "sS":
            core = re.escape(base) + r"(?:es)?"
        elif base[-1] in "xXzZ" or base[-2:].lower() in ("ch", "sh"):
            core = re.escape(base) + r"(?:es)?"
        else:
            core = re.escape(base) + r"(?:s|es)?"
        core += r"(?:['’]s)?"
    else:
        core = re.escape(base)
    left = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", base) else ""
    right = r"(?![A-Za-z0-9_])" if re.search(r"[A-Za-z0-9_]$", base) else ""
    return re.compile(left + core + right, 0 if case_sensitive else re.I)


def validate_source(source):
    require(isinstance(source, dict), "source must be an object")
    require(nonempty(source.get("document_id")), "document_id required")
    segments = source.get("segments")
    require(isinstance(segments, list) and segments, "source needs nonempty segments")
    require(isinstance(source.get("extraction_review", {}), dict), "extraction_review must be an object")
    require(isinstance(source.get("changes", []), list), "changes must be a list")
    ids = set()
    for s in segments:
        require(isinstance(s, dict), "segment must be an object")
        sid = s.get("id")
        require(nonempty(sid) and sid not in ids, "missing/duplicate source segment ID")
        ids.add(sid)
        require(nonempty(s.get("text")), sid + ": empty source")
        require("[[KEEP_" not in s["text"], sid + ": source collides with reserved lock syntax")
        loc = s.get("location")
        require(isinstance(loc, dict) and nonempty(loc.get("file")), sid + ": location.file required")
        require(any(key in loc for key in ("page", "lines", "paragraph", "section", "bbox", "parts")), sid + ": location needs page, lines, paragraph, section, bbox, or parts")
        require(isinstance(s.get("protected_spans", []), list), sid + ": protected_spans must be a list")
        for span in s.get("protected_spans", []):
            require(nonempty(span) and span in s["text"], sid + ": protected span absent from source: " + str(span))
        if "table_rows" in s:
            require(isinstance(s["table_rows"], list), sid + ": table_rows must be a list")
        require("[[KEEP_" not in json.dumps(s.get("protected_spans", []), ensure_ascii=False), sid + ": protected span collides with lock syntax")


def validate_glossary(glossary):
    require(isinstance(glossary, dict), "glossary must be an object")
    entries = glossary.get("entries")
    require(isinstance(entries, list), "glossary.entries must be a list")
    require(glossary.get("version") in (1, 1.0), "glossary.version must be 1")
    forms = {}
    for i, entry in enumerate(entries):
        require(isinstance(entry, dict), "glossary entry %d must be an object" % i)
        require(nonempty(entry.get("source")) and nonempty(entry.get("target")), "glossary entry %d needs source and target" % i)
        aliases = entry.get("aliases", [])
        require(isinstance(aliases, list) and all(nonempty(a) for a in aliases), "glossary entry %d aliases must be nonempty strings" % i)
        forbidden = entry.get("forbidden_targets", [])
        require(isinstance(forbidden, list) and all(nonempty(a) for a in forbidden), "glossary entry %d forbidden_targets must be nonempty strings" % i)
        require(isinstance(entry.get("segment_ids", []), list), "glossary entry %d segment_ids must be a list" % i)
        require(isinstance(entry.get("match_morphology", True), bool), "glossary entry %d match_morphology must be boolean" % i)
        case_sensitive = entry.get("case_sensitive") is True
        for form in [entry["source"]] + aliases:
            key = (form if case_sensitive else form.casefold())
            if key in forms and forms[key] != i:
                raise ValueError("conflicting glossary forms: " + form)
            forms[key] = i


def cleaned_glossary(glossary):
    source_language = glossary.get("source_language")
    target_language = glossary.get("target_language")
    return {
        "version": 1,
        "source_language": source_language,
        "target_language": target_language,
        "entries": [
            {
                "source": e["source"],
                "target": e["target"],
                "aliases": list(e.get("aliases", [])),
                "forbidden_targets": list(e.get("forbidden_targets", [])),
                "evidence": e.get("evidence", ""),
                "sense": e.get("sense", ""),
                "segment_ids": list(e.get("segment_ids", [])),
                "case_sensitive": e.get("case_sensitive") is True,
                "match_morphology": e.get("match_morphology", True) is not False,
            }
            for e in glossary["entries"]
        ],
    }


def in_scope(entry, segment_id):
    scope = entry.get("segment_ids", [])
    return not scope or segment_id in scope


def lock_segment(index, segment, glossary):
    text = segment["text"]
    candidates = []
    for span in segment.get("protected_spans", []):
        start = 0
        found = 0
        while True:
            pos = text.find(span, start)
            if pos < 0:
                break
            found += 1
            candidates.append({"kind": "explicit", "start": pos, "end": pos + len(span), "replacement": span, "rank": 0, "priority": 0})
            start = pos + 1
        require(found > 0, segment["id"] + ": protected span absent")
    for entry_index, entry in enumerate(glossary["entries"]):
        if not in_scope(entry, segment["id"]):
            continue
        forms = [entry["source"]] + list(entry.get("aliases", []))
        for form in forms:
            if not form:
                continue
            pattern = term_regex(form, entry.get("case_sensitive") is True, entry.get("match_morphology", True))
            for match in pattern.finditer(text):
                candidates.append({"kind": "term", "start": match.start(), "end": match.end(), "replacement": entry["target"], "rank": 10, "priority": 10, "term_index": entry_index})
    ranks = {}
    for rank, (kind, pattern) in enumerate(PATTERNS, 1):
        effective = 20 if kind == "number" else rank
        ranks[kind] = effective
        for match in pattern.finditer(text):
            if match.end() == match.start():
                continue
            item = {"kind": kind, "start": match.start(), "end": match.end(), "replacement": match.group(), "rank": effective, "priority": effective}
            if kind == "explicit":
                item["replacement"] = match.group()
            candidates.append(item)

    def order(c):
        return (c["rank"], -(c["end"] - c["start"]), c["start"], c["priority"])

    selected = []
    occupied = [False] * (len(text) + 1)
    for c in sorted(candidates, key=order):
        if any(occupied[c["start"]:c["end"]]):
            continue
        for pos in range(c["start"], c["end"]):
            occupied[pos] = True
        selected.append(c)
    selected.sort(key=lambda c: c["start"])
    locks = []
    pieces = []
    cursor = 0
    for n, lock in enumerate(selected, 1):
        token = "[[KEEP_%06d]]" % n
        pieces.append(text[cursor:lock["start"]])
        pieces.append(token)
        cursor = lock["end"]
        item = {"token": token, "kind": lock["kind"], "source": text[lock["start"]:lock["end"]], "replacement": lock["replacement"], "start": lock["start"], "end": lock["end"]}
        if lock["kind"] == "term":
            item["term_index"] = lock["term_index"]
            item["target"] = lock["replacement"]
        locks.append(item)
    pieces.append(text[cursor:])
    return locks, "".join(pieces)


def glossary_overlaps(plan):
    entries = plan["glossary"]["entries"]
    issues = []
    for segment in plan["segments"]:
        sid = segment["id"]
        seen = {}
        for lock in segment["locks"]:
            if lock["kind"] != "term":
                continue
            index = lock["term_index"]
            target = entries[index]["target"]
            if index in seen:
                continue
            seen[index] = lock["start"]
        for index, start in seen.items():
            for other_index, other_start in seen.items():
                if other_index == index:
                    continue
                if other_index in seen and entries[index]["target"] != entries[other_index]["target"]:
                    issues.append({"id": sid, "code": "glossary_conflict", "detail": {"terms": [entries[index]["source"], entries[other_index]["source"]], "targets": [entries[index]["target"], entries[other_index]["target"]]}})
    return issues


def prepare(source, glossary):
    validate_source(source)
    validate_glossary(glossary)
    glossary = cleaned_glossary(glossary)
    plan_segments = []
    for segment in source["segments"]:
        locks, locked = lock_segment(0, segment, glossary)
        item = {
            "id": segment["id"],
            "kind": segment.get("kind", "paragraph"),
            "text": segment["text"],
            "locked_text": locked,
            "source_sha256": sha(segment["text"]),
            "location": segment["location"],
            "protected_spans": segment.get("protected_spans", []),
            "locks": locks,
            "source_sentences": split_sentences(segment["text"]),
        }
        if "table_rows" in segment:
            item["table_rows"] = segment["table_rows"]
        plan_segments.append(item)
    plan = {
        "plan_version": "1.3",
        "tool_version": VERSION,
        "document_id": source["document_id"],
        "source_name": source.get("source_name", ""),
        "source_sha256": sha(canonical({"segments": [{"id": s["id"], "text": s["text"]} for s in source["segments"]]})),
        "glossary": glossary,
        "extraction_review": source.get("extraction_review", {}),
        "changes": source.get("changes", []),
        "segments": plan_segments,
        "limits": "Locks protect tokens and shapes, not meaning. Sentence alignment and translation quality still require Agent review.",
    }
    plan["plan_id"] = sha(canonical({"plan_version": plan["plan_version"], "document_id": plan["document_id"], "source_sha256": plan["source_sha256"], "glossary": plan["glossary"], "segments": plan["segments"]}))
    return plan


def batch_view(segment):
    view = {
        "id": segment["id"],
        "kind": segment.get("kind", "paragraph"),
        "location": segment["location"],
        "source_sha256": segment["source_sha256"],
        "text": segment["text"],
        "source_sentences": segment.get("source_sentences", split_sentences(segment["text"])),
        "locked_text": segment["locked_text"],
        "locks": [{"token": l["token"], "kind": l["kind"], "replacement": l["replacement"]} for l in segment["locks"]],
    }
    if "table_rows" in segment:
        view["table_rows"] = segment["table_rows"]
    if segment.get("protected_spans"):
        view["protected_spans"] = segment["protected_spans"]
    return view


def batches(plan, max_chars):
    require(isinstance(max_chars, int) and max_chars >= 500, "batch-chars must be at least 500")
    current = []
    size = 0
    requests = []
    for index, segment in enumerate(plan["segments"]):
        view = batch_view(segment)
        weight = len(view["locked_text"]) + len(view["text"])
        if current and size + weight > max_chars:
            requests.append(current)
            current = []
            size = 0
        current.append(view)
        size += weight
    if current:
        requests.append(current)
    result = []
    for number, items in enumerate(requests, 1):
        first_index = plan["segments"].index(next(s for s in plan["segments"] if s["id"] == items[0]["id"]))
        last_index = first_index + len(items)
        before = batch_view(plan["segments"][first_index - 1]) if first_index > 0 else None
        after = batch_view(plan["segments"][last_index]) if last_index < len(plan["segments"]) else None
        result.append({
            "plan_id": plan["plan_id"],
            "document_id": plan["document_id"],
            "batch": number,
            "total_batches": len(requests),
            "instructions": [
                "Translate every segment in order into the reader's requested language; include headings, captions, tables, equations and citation markers in scope.",
                "Copy each [[KEEP_NNNNNN]] token exactly once; reorder only where target grammar requires, keeping it attached to the same claim.",
                "Preserve table pipes/rows/columns and Markdown structure. Never translate context_before/context_after again.",
                "For every complete segment return sentence_alignment: [{source, target}] covering all source sentences in order; concatenated targets must equal the final restored translation.",
                "Return source_sha256 copied from this request. Record uncertainty in uncertainty[] and review cues in semantic_review.notes.",
            ],
            "context_before": before,
            "context_after": after,
            "segments": items,
        })
    return result


def sentence_alignment_errors(segment, row, final_target, lock_map, issue):
    sid = segment["id"]
    alignment = row.get("sentence_alignment")
    source_sentences = split_sentences(segment["text"])
    if not isinstance(alignment, list) or not alignment:
        issue(sid, "sentence_alignment_missing", "Provide sentence_alignment for every complete segment: list of {source,target} covering all source sentences in order and matching the full restored target.")
        return None
    src_norm = [normalize_space(s) for s in source_sentences]
    cursor = 0
    targets = []
    ok = True
    for index, item in enumerate(alignment):
        if not isinstance(item, dict) or not nonempty(item.get("source")) or not nonempty(item.get("target")):
            issue(sid, "sentence_alignment_invalid", {"index": index, "reason": "each item requires non-empty source and target strings"})
            ok = False
            continue
        expected_source = normalize_space(item["source"])
        restored = TOKEN.sub(lambda m: lock_map[m.group()], item["target"])
        targets.append(strip_space(restored))
        acc = ""
        matched_end = None
        for end in range(cursor, len(src_norm)):
            acc = normalize_space((acc + " " + src_norm[end]).strip())
            if acc == expected_source:
                matched_end = end + 1
            elif not expected_source.startswith(acc):
                break
        if matched_end is None:
            issue(sid, "sentence_alignment_source_mismatch", {
                "index": index,
                "expected_from_index": cursor,
                "expected_next": src_norm[cursor][:200] if cursor < len(src_norm) else None,
                "got": expected_source[:200],
            })
            ok = False
            continue
        cursor = matched_end
    if cursor != len(src_norm):
        issue(sid, "sentence_alignment_incomplete_source", {"covered": cursor, "total": len(src_norm)})
        ok = False
    joined = "".join(targets)
    if joined != strip_space(final_target):
        issue(sid, "sentence_alignment_target_mismatch", {"aligned_chars": len(joined), "target_chars": len(strip_space(final_target))})
        ok = False
    return alignment if ok else None


def table_shape(text):
    rows = []
    for line in text.splitlines():
        if "|" not in line:
            continue
        value = line.strip()
        if value.startswith("|"):
            value = value[1:]
        if value.endswith("|"):
            value = value[:-1]
        rows.append([cell.strip() for cell in value.split("|")])
    return rows


def assemble(plan, translations):
    require(isinstance(plan, dict) and plan.get("plan_version") == "1.3", "plan_version must be 1.3; regenerate with this tool version")
    require(isinstance(translations, dict), "translations must be an object")
    require(translations.get("plan_id") == plan.get("plan_id"), "translations.plan_id does not match plan")
    rows = translations.get("segments")
    require(isinstance(rows, list), "translations.segments must be a list")
    ids = [s["id"] for s in plan["segments"]]
    row_ids = [r.get("id") for r in rows if isinstance(r, dict)]
    require(len(row_ids) == len(set(row_ids)), "duplicate translation segment IDs")
    by_id = {r.get("id"): r for r in rows if isinstance(r, dict)}
    extra = sorted(set(by_id) - set(ids))
    require(not extra, "translations contain unknown segment IDs: " + ", ".join(str(x) for x in extra))
    issues = []

    def issue(sid, code, detail=None, severity="error"):
        item = {"id": sid, "code": code, "severity": severity}
        if detail is not None:
            item["detail"] = detail
        issues.append(item)

    extraction = plan.get("extraction_review", {})
    if extraction.get("status") != "reviewed" or not nonempty(extraction.get("notes")):
        issue("*", "extraction_review_pending", "Compare complete requested scope and reading order to actual source.")
    output = []
    translated = 0
    for segment in plan["segments"]:
        sid = segment["id"]
        row = by_id.get(sid)
        item = {
            "id": sid,
            "kind": segment.get("kind", "paragraph"),
            "source": segment["text"],
            "source_sha256": segment["source_sha256"],
            "location": segment["location"],
            "target": None,
            "status": "missing",
            "uncertainty": [],
        }
        if "table_rows" in segment:
            item["table_rows"] = segment["table_rows"]
        output.append(item)
        if row is None:
            issue(sid, "missing_segment", "No translation record.")
            continue
        require(row.get("source_sha256") == segment["source_sha256"], sid + ": stale source_sha256")
        if not nonempty(row.get("translation")):
            issue(sid, "invalid_target", "Empty translation.")
            item["status"] = "invalid"
            continue
        expected = Counter(lock["token"] for lock in segment["locks"])
        actual = Counter(TOKEN.findall(row["translation"]))
        if actual != expected:
            issue(sid, "lock_mismatch", {"missing": list((expected - actual).elements()), "unexpected_or_repeated": list((actual - expected).elements())})
            item["status"] = "invalid"
            continue
        target = row["translation"]
        lock_map = {lock["token"]: lock["replacement"] for lock in segment["locks"]}
        target = TOKEN.sub(lambda m: lock_map[m.group()], target)
        if "[[KEEP_" in target or not target.strip():
            issue(sid, "invalid_target", "Empty target or malformed leftover lock.")
            item["status"] = "invalid"
            continue
        translated += 1
        item.update({
            "target": target,
            "status": row.get("status", "complete"),
            "uncertainty": row["uncertainty"] if isinstance(row.get("uncertainty", []), list) else [],
            "semantic_review": row.get("semantic_review", {}),
            "sentence_alignment": row.get("sentence_alignment", []),
            "review_cues": [],
        })
        if row.get("status") != "complete" or not isinstance(row.get("uncertainty", []), list) or row.get("uncertainty"):
            issue(sid, "unresolved_translation", "Segment is incomplete/unreadable or has unresolved uncertainty.")
        expected_numeric = segment["text"]
        for lock in reversed(segment["locks"]):
            if lock["kind"] == "term":
                expected_numeric = expected_numeric[:lock["start"]] + lock["replacement"] + expected_numeric[lock["end"]:]
        wanted_numbers, got_numbers = Counter(NUMBER.findall(expected_numeric)), Counter(NUMBER.findall(target))
        if wanted_numbers != got_numbers:
            issue(sid, "number_mismatch", {"missing": list((wanted_numbers - got_numbers).elements()), "extra": list((got_numbers - wanted_numbers).elements())})
        for lock in segment["locks"]:
            if lock["kind"] == "term":
                entry = plan["glossary"]["entries"][lock["term_index"]]
                for variant in entry.get("forbidden_targets", []):
                    if variant in target:
                        issue(sid, "forbidden_term_variant", variant)
        source_table = table_shape(segment["text"])
        if source_table:
            target_table = table_shape(target)
            if [len(r) for r in source_table] != [len(r) for r in target_table]:
                issue(sid, "table_structure_mismatch", {"source_rows": len(source_table), "target_rows": len(target_table), "source_columns": [len(r) for r in source_table], "target_columns": [len(r) for r in target_table]})
        cues = [name for name, pattern in CUES.items() if re.search(pattern, segment["text"], re.I)]
        item["review_cues"] = cues
        review = row.get("semantic_review", {})
        if review.get("status") != "reviewed" or not nonempty(review.get("notes")):
            issue(sid, "semantic_review_pending", {"cues": cues, "reason": "Agent must inspect claim attachment, not only token counts."})
        elif cues:
            issue(sid, "semantic_review_declared", {"cues": cues, "notes": review["notes"]}, "info")
        if row.get("status") == "complete" and segment.get("kind", "paragraph") != "table":
            sentence_alignment_errors(segment, row, target, lock_map, issue)
    errors = [i for i in issues if i["severity"] == "error"]
    mechanical = [i for i in errors if i["code"] not in ("semantic_review_pending", "extraction_review_pending", "unresolved_translation")]
    alignment_errors = [i for i in errors if i["code"].startswith("sentence_alignment") or i["code"] == "table_structure_mismatch"]
    audit = {
        "version": VERSION,
        "plan_id": plan["plan_id"],
        "status": "partial" if errors else "complete",
        "mechanical_status": "fail" if mechanical else "pass",
        "alignment_status": "fail" if alignment_errors else "pass",
        "semantic_status": "pending" if translated != len(output) or any(i["code"] in ("semantic_review_pending", "unresolved_translation") for i in errors) else "agent_review_declared",
        "issues": issues,
        "error_count": len(errors),
        "limits": "Mechanical checks verify token counts, lock restoration, alignment coverage and table shape; they do not prove linguistic accuracy or independent semantic verification.",
    }
    result = {
        "document_id": plan["document_id"],
        "status": audit["status"],
        "source_sha256": plan["source_sha256"],
        "plan_id": plan["plan_id"],
        "coverage": {
            "required_segments": len(output),
            "translated_segments": translated,
            "complete_segments": sum(s["status"] == "complete" and not any(e["id"] == s["id"] for e in errors) for s in output),
            "remaining_ids": [s["id"] for s in output if s["target"] is None or s["status"] != "complete" or any(e["id"] == s["id"] for e in errors)],
        },
        "segments": output,
        "glossary": plan["glossary"],
        "extraction_review": extraction,
        "changes": plan.get("changes", []),
        "audit": audit,
    }
    return result, audit


def fence(value):
    longest = max([len(m.group()) for m in re.finditer(r"`+", value)] + [2])
    mark = "`" * (longest + 1)
    return mark + "text\n" + value + "\n" + mark


def render_markdown(result):
    lines = [
        "# Bilingual translation",
        "",
        "Document: " + result["document_id"],
        "Status: " + result["status"],
        "Plan: " + result["plan_id"],
        "",
        "Mechanical checks, sentence alignment and declared Agent review are distinct from independent verification.",
        "",
    ]
    for s in result["segments"]:
        lines.extend([
            "## " + s["id"],
            "",
            "Location: " + canonical(s["location"]),
            "Kind: " + s.get("kind", "paragraph"),
            "",
            "Source:",
            "",
            fence(s["source"]),
            "",
            "Translation:",
            "",
            fence(s["target"] if s["target"] is not None else "[NOT TRANSLATED / INVALID — see audit.json]"),
            "",
            "Status: " + s["status"],
            "",
            "Uncertainty: " + canonical(s["uncertainty"]),
            "",
        ])
        review = s.get("semantic_review", {})
        if review:
            lines.extend(["Semantic review: " + canonical(review), ""])
        alignment = s.get("sentence_alignment", [])
        if alignment:
            lines.extend(["Sentence alignment:", ""])
            for pair in alignment:
                if isinstance(pair, dict):
                    lines.append("- SOURCE: " + str(pair.get("source", "")))
                    lines.append("  TARGET: " + str(pair.get("target", "")))
            lines.append("")
    return "\n".join(lines)


def ingest_page_changes(page_no, source_name, out_text, changes):
    for item in changes:
        item["location"] = {"file": source_name, "page": page_no, "lines": item.get("lines")}


def reflow_block(raw_lines, line_numbers, source_name, page_no, kind):
    changes = []
    if kind == "table":
        return "\n".join(line.strip() for line in raw_lines), changes
    if kind == "list":
        items = []
        item_lines = []
        item_numbers = []

        def flush():
            if item_lines:
                items.append(" ".join(part.strip() for part in item_lines))
                item_lines.clear()
                item_numbers.clear()

        for line, number in zip(raw_lines, line_numbers):
            if LIST_MARKER.match(line):
                flush()
                item_lines.append(line)
                item_numbers.append(number)
            else:
                if not item_lines:
                    item_lines.append(line)
                    item_numbers.append(number)
                else:
                    item_lines.append(line)
                    item_numbers.append(number)
        flush()
        return "\n".join(items), changes
    out = []
    out_numbers = []
    for line, number in zip(raw_lines, line_numbers):
        value = line.strip()
        if not out:
            out.append(value)
            out_numbers.append(number)
            continue
        if re.search(r"[A-Za-z]-$", out[-1]) and re.match(r"[a-z]", value):
            before = out[-1]
            merged = out[-1][:-1] + value
            changes.append({
                "kind": "dehyphenation",
                "lines": [out_numbers[-1], number],
                "before": (before[-32:] + " / " + value[:32]),
                "after": merged[-64:],
                "reason": "line-end hyphen joined before a lowercase continuation",
            })
            out[-1] = merged
            continue
        out.append(value)
        out_numbers.append(number)
    return " ".join(out), changes


def ingest(text, source_name, reflow=True):
    require(nonempty(text), "input text is empty; OCR or source retrieval is required")
    segments = []
    changes = []
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    for page_no, page in enumerate(pages, 1):
        lines = page.splitlines()
        i = 0
        block_no = 0

        def add(kind, value, start_line, end_line, extra=None):
            nonlocal block_no
            block_no += 1
            item = {
                "id": "p%04d-b%04d" % (page_no, block_no),
                "kind": kind,
                "text": value,
                "location": {"file": source_name, "page": page_no, "lines": [start_line, end_line], "line_basis": "extracted_text"},
            }
            if extra:
                item.update(extra)
            segments.append(item)

        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            start = i + 1
            if TABLE_ROW.match(line):
                j = i
                rows = []
                table_lines = []
                while j < len(lines) and TABLE_ROW.match(lines[j]):
                    table_lines.append(lines[j].strip())
                    cells = lines[j].strip()
                    if cells.startswith("|"):
                        cells = cells[1:]
                    if cells.endswith("|"):
                        cells = cells[:-1]
                    rows.append({"line": j + 1, "cells": [cell.strip() for cell in cells.split("|")]})
                    j += 1
                add("table", "\n".join(table_lines), start, j, {"table_rows": rows})
                i = j
                continue
            heading_match = HEADING.match(line)
            if heading_match:
                add("heading", line.strip(), start, start, {"heading_level": len(heading_match.group(1))})
                i += 1
                continue
            block_lines = []
            block_numbers = []
            j = i
            first_caption = bool(CAPTION.match(line))
            while j < len(lines) and lines[j].strip():
                if j > i and (TABLE_ROW.match(lines[j]) or HEADING.match(lines[j])):
                    break
                if j > i and CAPTION.match(lines[j]) and not first_caption:
                    break
                block_lines.append(lines[j])
                block_numbers.append(j + 1)
                j += 1
            if first_caption:
                kind = "caption"
            elif LIST_MARKER.match(line):
                kind = "list"
            else:
                kind = "paragraph"
            if reflow:
                value, block_changes = reflow_block(block_lines, block_numbers, source_name, page_no, kind)
            else:
                value = "\n".join(block_lines)
                block_changes = []
            for change in block_changes:
                change_line = change.pop("lines")
                changes.append({
                    "kind": change["kind"],
                    "location": {"file": source_name, "page": page_no, "lines": change_line},
                    "before": change["before"],
                    "after": change["after"],
                    "reason": change["reason"],
                })
            add(kind, value, start, block_numbers[-1])
            i = j
    require(segments, "no usable text layer; OCR or manual transcription is required before translation")
    counts = Counter(s["kind"] for s in segments)
    return {
        "document_id": Path(source_name).stem or "document",
        "source_name": source_name,
        "segments": segments,
        "changes": changes,
        "extraction_review": {
            "status": "pending",
            "notes": "",
            "segment_kinds": dict(counts),
            "ingest_reflow": bool(reflow),
            "hint": "Compare the complete requested scope, reading order, tables, captions, equations and citations against the actual source (and rendered pages for PDFs); record corrections in changes.",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--text", required=True)
    p.add_argument("--source-name", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--no-reflow", action="store_true", help="keep raw line breaks instead of reflowing paragraphs")
    p = sub.add_parser("prepare")
    p.add_argument("--source", required=True)
    p.add_argument("--glossary", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--batches", required=True)
    p.add_argument("--batch-chars", type=int, default=5000)
    p = sub.add_parser("assemble")
    p.add_argument("--plan", required=True)
    p.add_argument("--translations", required=True)
    p.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "ingest":
        source = ingest(Path(args.text).read_text(encoding="utf-8"), args.source_name, reflow=not args.no_reflow)
        write_json(args.out, source)
        print(canonical({"status": "extraction_review_pending", "segments": len(source["segments"]), "kinds": dict(Counter(s["kind"] for s in source["segments"])), "changes": len(source["changes"]), "output": args.out}))
    elif args.command == "prepare":
        plan = prepare(read_json(args.source), read_json(args.glossary))
        requests = batches(plan, args.batch_chars)
        out = Path(args.batches)
        out.mkdir(parents=True, exist_ok=True)
        require(not list(out.glob("batch-*.json")), "batch directory already contains requests; use a fresh plan directory")
        write_json(args.out, plan)
        for i, request in enumerate(requests, 1):
            write_json(out / ("batch-%04d.json" % i), request)
        print(canonical({"status": "prepared", "plan_id": plan["plan_id"], "segments": len(plan["segments"]), "batches": len(requests)}))
    else:
        result, audit = assemble(read_json(args.plan), read_json(args.translations))
        out = Path(args.out)
        write_json(out / "translation_result.json", result)
        write_json(out / "audit.json", audit)
        atomic_text(out / "bilingual.md", render_markdown(result))
        print(canonical({"status": result["status"], "coverage": result["coverage"], "errors": audit["error_count"], "mechanical_status": audit["mechanical_status"], "alignment_status": audit["alignment_status"], "output": str(out)}))
        return 2 if audit["error_count"] else 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print("translate_guard: " + str(exc), file=sys.stderr)
        sys.exit(1)
