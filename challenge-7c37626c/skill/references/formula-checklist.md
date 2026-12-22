# Formula parsing checklist

Use before writing `result.json`.

## Structure
- [ ] Subscripts and superscripts preserved, including nested/stacked ones.
- [ ] Bracket hierarchy preserved (`()`, `[]`, `{}`, `\left...\right`).
- [ ] Fractions, roots, sums/products (with limits), integrals (with bounds) intact.
- [ ] Matrices/vectors, piecewise definitions, and equation numbers intact.
- [ ] Greek letters, primes, dots, hats, bars, and operators distinct.
- [ ] Delimiters balanced; every source symbol appears once; term count matches.

## Symbols
- [ ] Every formula symbol appears once in `symbols`.
- [ ] Each definition has a locator and, where possible, a verbatim quote.
- [ ] `provenance` separates source definitions from contextual inference and
      common knowledge.
- [ ] Missing definition/unit/range is `unknown`, not guessed.

## Derivation
- [ ] Each step names its operation, assumptions, approximations, boundary
      conditions, and cross-formula dependencies.
- [ ] `basis` marks each step `reported_step` or `inferred_step`.
- [ ] A derivation the source does not supply is `insufficient_evidence`, not
      reconstructed silently.

## XML / MathML cross-check
- [ ] Both `publisher-source.xml` and `source-formulas.xml` converted with
      `scripts/xml_check.py convert`.
- [ ] `scripts/xml_check.py crosscheck` matched by `source_id`, not display number.
- [ ] Every `mismatched` and `missing_in_publisher` id carried into `uncertainty`.
- [ ] Multi-row `<mtable>` counted as one formula; grouped by owning `source_id`.
- [ ] `semantics` primary vs `annotation` conflict recorded, not silently resolved.
- [ ] `<mphantom>` and invisible operators preserved / noted, not dropped.

## Numeric verification
- [ ] Every substitution has a value, a unit, and a source.
- [ ] `scripts/formula_check.py` was run and its JSON retained.
- [ ] Unit check performed; `inconsistent` is reported as such.
- [ ] Domain guard: division by zero, `log(<=0)`, `sqrt(<0)` or overflow return
      `error` with `domain_issues`, never a numeric pass.
- [ ] Order-of-magnitude and sign checked against the described regime.
- [ ] Missing value or unit gives `not_computable`; never substitute 0.

## Honesty
- [ ] `coverage` accounts for every requested object exactly once.
- [ ] `status` reflects the weakest unresolved object.
- [ ] Identifiers copied exactly; `result.json` parses.
