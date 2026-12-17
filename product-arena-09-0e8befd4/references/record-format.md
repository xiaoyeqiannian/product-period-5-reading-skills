# Canonical internal record v1

This is the helper interface, not a replacement for a supplied output contract. UTF-8 JSON, finite numbers, no Markdown fences or duplicate keys. Missing values use null or an explained empty array, never fabricated defaults.

Top-level fields:

| Field | Type | Meaning |
|---|---|---|
| schema_version | string | `1.0` |
| case_id | string | Copy from the actual input unchanged |
| status | enum | success / partial / unable_to_determine / failed |
| sources | array | Indexed sources described below |
| claims | array | Reviewed claim records; no arbitrary fixed count |
| uncertainty | array of strings | Missing metadata, access limits, ambiguous text, unresolved contradictions |
| coverage | object | `requested_scope`, `reviewed_scope`, `omissions` (array); explain selection and missing work |
| change_records | array of objects | Actual changes with `action` and `reason`; do not invent prior runs |

Source: `source_id`, absolute `path`, `sha256` of original indexed bytes, `format`, `extraction` (`method`, `text_sha256`), `metadata` and `pages` (objects with one-based `page`, original `text`). Source IDs are based on file content. Identical inputs are deduplicated. Hashes identify the exact local version; they are not public persistent identifiers. PDF page indices are distinct from printed page labels; record printed labels separately when known.

Metadata: `title` string/null, `authors` array of reported names, `year` integer/null, `doi` string/null, `version` string/null. Optional `url`, `section_ids`, `page_labels` and `derivation` are allowed. For converted/OCR sources, derivation must state actual original file/hash, extraction method, tool version if known, image paths/page mapping and visual-review status. Do not fill bibliographic fields from a likely paper match without verification. Metadata has no automatic truth validation.

Claim fields (all required unless stated optional):

| Field | Meaning |
|---|---|
| claim_id | Unique stable local ID; use descriptive `c001`, etc., keep it stable across corrections |
| assertion | One independently testable, condition-preserving sentence |
| subject, object | Each `{ "label": "...", "identifier": null }`; verified identifier may be an absolute URI |
| predicate | associated_with, increases, decreases, causes, predicts, interacts_with, measured_as, located_in, part_of, defined_as, no_detected_effect_on, observed_with, other |
| predicate_label | Required nonempty string only for `other`; exact scientific relationship |
| polarity | affirmative / negative / uncertain; statistical non-detection is not proof of absence |
| epistemic_status | observed / inferred / hypothesized; what kind of statement this is in the paper |
| qualifiers | Object: preserve relevant population, system, intervention, comparator, dose, time, design, sample_size, units, effect_measure, effect_size, uncertainty_interval, adjustment, p_value. Omit irrelevant fields; null for specifically requested but unreported values. Each value may be a JSON scalar/list/object. |
| review_status | supported / contradicted / conflicting / insufficient / not_reported |
| evidence | Array of locators, with roles `support`, `contradiction`, `context` |
| entailment | Nonempty explanation of whether evidence supports the whole assertion, or exactly what is missing |
| confidence | `{ "level": "high|medium|low|undetermined", "basis": ["concrete reason"] }`; extraction confidence, not scientific truth |
| review_notes | Array: scope, causal caution, unresolved author/reference ambiguity, search scope for absence claims |

An evidence locator contains `source_id`, `page`, `start`, `end`, `quote`, `role`, optionally `explanation`, `prefix`, `suffix`, `line_start`, `line_end`, `match_mode`, `medium`. Offsets are zero-based Python Unicode character indices into that indexed page's exact text; end is exclusive. A quote must equal `text[start:end]`, with no ellipses or cleanup. Pages and lines start at 1. `locate` emits the correct coordinates; `check` recomputes `line_start`/`line_end` from the page offsets and rejects a mismatch (including a cross-line quote whose end line was replaced by its start line). `prefix`/`suffix` aid disambiguation; they are not a substitute for the exact hash and location. `medium` is one of `text`, `ocr`, `manual-transcription`, `table`, `figure` (default `text`); use the specific medium for a reviewed OCR or manual transcription rather than copying the default. Multiple evidence spans preserve independent locations, and each span should state its own contribution in `explanation`.

Status rules: supported requires at least one supporting span; contradicted requires a contradicting span; conflicting requires both. A `supported` claim must not retain a contradiction role. A `contradicted` claim that also keeps supporting evidence must explain in `review_notes` why the support does not prevail. `conflicting` should note whether the conflict is unresolved or tied to a correction/version. A requested but unsupported claim stays in the review ledger with its status. `not_reported` requires bounded search notes; naming the inspected `source_id` or file in those notes keeps the absence traceable. The absence of one keyword is not proof that the full paper lacks a claim. If the supplied task is verification, successfully identifying a false claim may still complete that task: run status and scientific support status are separate.

Exports: `claims.jsonl` carries each claim plus its referenced source metadata and hashes, together with the record-level `record_status`, `uncertainty`, `coverage` and `change_records`; `record-summary.json` always carries those record-level fields even for a zero-claim partial record; the full canonical file retains page text. `nanopublications.trig` is a dataset of local nanopublications. Four graphs per claim: head identifies the nanopublication and its assertion/provenance/publication-info graphs; assertion describes a reified, qualified statement; provenance links source versions and exact quote selectors; publication info records this export's real timestamp, run status, coverage, uncertainty, change records and software agent. Predicates in the `urn:nanopub-evidence:v1:` vocabulary are local terms, not validated external ontology mappings. Entity identifiers are not inferred. Assertion/provenance/evidence graph IDs are deterministic content hashes (stable across export times); the nanopublication, head and publication-info IDs also include the real `created_at`, so re-exporting the same content at another time creates a distinct publication version rather than mutating one identifier. They are not trusty URIs or signatures.
