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

## Numeric verification
- [ ] Every substitution has a value, a unit, and a source.
- [ ] `scripts/formula_check.py` was run and its JSON retained.
- [ ] Unit check performed; `inconsistent` is reported as such.
- [ ] Order-of-magnitude and sign checked against the described regime.
- [ ] Missing value or unit gives `not_computable`; never substitute 0.

## Honesty
- [ ] `coverage` accounts for every requested object exactly once.
- [ ] `status` reflects the weakest unresolved object.
- [ ] Identifiers copied exactly; `result.json` parses.
