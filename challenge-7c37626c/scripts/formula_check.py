#!/usr/bin/env python3
"""Deterministic formula evaluator with dimensional analysis.

Reads one JSON request (file or stdin) and writes one JSON result (stdout and,
optionally, --out). It performs three checks that a paper reader needs:

  1. numeric substitution of the supplied values into the expression;
  2. unit propagation over the same expression tree;
  3. dimensional consistency against an optional expected/target unit.

No network access and no hidden state. Missing values are never treated as 0:
if a symbol has no supplied value the result status is "not_computable".

Request schema
--------------
{
  "expression": "rho * v**2 / 2",
  "substitutions": {"rho": {"value": 1.225, "unit": "kg/m^3"},
                     "v":   {"value": 10,    "unit": "m/s"}},
  "constants":     {"pi": {"value": 3.141592653589793, "unit": "1"}},
  "expected_unit": "Pa",
  "intermediates": ["v**2", "rho*v**2"]
}

Result schema
-------------
{ "status": "ok"|"inconsistent"|"not_computable"|"error", ... }

sympy is used when available for robust parsing; a clear error is returned if it
is missing rather than silently degrading the check.
"""
import argparse
import json
import sys

BASE_DIMS = ("kg", "m", "s", "A", "K", "mol", "cd")

_DERIVED = {
    "N": (1, 1, -2, 0, 0, 0, 0),
    "J": (1, 2, -2, 0, 0, 0, 0),
    "W": (1, 2, -3, 0, 0, 0, 0),
    "Pa": (1, -1, -2, 0, 0, 0, 0),
    "Hz": (0, 0, -1, 0, 0, 0, 0),
    "C": (0, 0, 1, 1, 0, 0, 0),
    "V": (1, 2, -3, -1, 0, 0, 0),
    "Ohm": (1, 2, -3, -2, 0, 0, 0),
    "T": (1, 0, -2, -1, 0, 0, 0),
    "eV": (1, 2, -2, 0, 0, 0, 0),
    "keV": (1, 2, -2, 0, 0, 0, 0),
    "meV": (1, 2, -2, 0, 0, 0, 0),
    "Aang": (0, 1, 0, 0, 0, 0, 0),
    "Å": (0, 1, 0, 0, 0, 0, 0),
    "angstrom": (0, 1, 0, 0, 0, 0, 0),
    "rad": (0, 0, 0, 0, 0, 0, 0),
    "1": (0, 0, 0, 0, 0, 0, 0),
    "": (0, 0, 0, 0, 0, 0, 0),
}

# multiplicative scale to kg for mass-like bases, applied together with dims.
_PREFIX = {"k": 1e3, "M": 1e6, "G": 1e9, "c": 1e-2, "m": 1e-3,
           "u": 1e-6, "n": 1e-9, "p": 1e-12, "d": 1e-1}


def _dim(scale, dims):
    return {"scale": scale, "dims": tuple(dims)}


def _parse_factor(token):
    token = token.strip()
    if not token:
        return _dim(1.0, (0,) * 7)
    # numeric literal factor
    try:
        return _dim(float(token), (0,) * 7)
    except ValueError:
        pass
    name, _, exp = token.partition("^")
    if exp == "":
        name, _, exp = token.partition("**")
    exponent = 1.0
    if exp:
        try:
            exponent = float(exp)
        except ValueError:
            raise ValueError("bad exponent in unit token: %r" % token)
    if name in _DERIVED:
        base = _dim(1.0, _DERIVED[name])
    elif name in BASE_DIMS:
        base = _dim(1.0, [1 if d == name else 0 for d in BASE_DIMS])
    elif name == "g":
        base = _dim(1e-3, (1, 0, 0, 0, 0, 0, 0))
    elif len(name) > 1 and name[0] in _PREFIX and _known(name[1:]):
        sub = _parse_factor(name[1:])
        base = _dim(_PREFIX[name[0]] * sub["scale"], sub["dims"])
    else:
        raise ValueError("unknown unit %r" % name)
    dims = tuple(x * exponent for x in base["dims"])
    # fractional powers of a unit are allowed; keep them explicit.
    return {"scale": base["scale"] ** exponent, "dims": dims}


def _known(name):
    return name in _DERIVED or name in BASE_DIMS or name == "g"


def parse_unit(text):
    """Parse a unit product/quotient like 'kg*m/s^2' into a dimension vector."""
    if text is None:
        return None
    text = str(text).replace("·", "*").replace("µ", "u").replace(" ", "")
    if text in _DERIVED or text in BASE_DIMS or text == "g":
        return _parse_factor(text)
    result = _dim(1.0, (0.0,) * 7)
    sign = 1.0
    for maybe in _split_product(text):
        if maybe == "/":
            sign = -1.0
            continue
        if maybe == "*":
            sign = 1.0
            continue
        factor = _parse_factor(maybe)
        result = _dim(result["scale"] * (factor["scale"] ** sign),
                      tuple(a + sign * b for a, b in zip(result["dims"], factor["dims"])))
    return result


def _split_product(text):
    out, buf = [], ""
    for ch in text:
        if ch in "*/":
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _format_unit(dims):
    num, den = [], []
    for name, power in zip(BASE_DIMS, dims):
        if abs(power) < 1e-12:
            continue
        target = num if power > 0 else den
        magnitude = abs(power)
        target.append(name if abs(magnitude - 1) < 1e-12 else "%s^%s" % (name, _fmt(magnitude)))
    if not num and not den:
        return "1"
    top = "*".join(num) if num else "1"
    if not den:
        return top
    return "%s/(%s)" % (top, "*".join(den))


def _fmt(value):
    if abs(value - round(value)) < 1e-12:
        return str(int(round(value)))
    return ("%g" % value)


def evaluate(request):
    try:
        import sympy  # noqa: F401
    except Exception as exc:  # pragma: no cover - environment guard
        return {"status": "error", "error": "sympy unavailable: %s" % exc}
    import sympy as sp

    expression = request.get("expression")
    if not expression:
        return {"status": "error", "error": "expression is required"}
    substitutions = request.get("substitutions") or {}
    constants = request.get("constants") or {}
    expected_unit = request.get("expected_unit")

    symbols = {}
    for name, spec in list(constants.items()) + list(substitutions.items()):
        if isinstance(spec, dict):
            symbols[name] = spec
        else:
            symbols[name] = {"value": spec, "unit": None}

    try:
        expr = sp.sympify(expression, locals={name: sp.Symbol(name) for name in symbols})
    except Exception as exc:
        return {"status": "error", "error": "cannot parse expression: %s" % exc}

    used = {str(s) for s in expr.free_symbols}
    missing = sorted(name for name in used if name not in symbols or symbols[name].get("value") is None)
    if missing:
        return {"status": "not_computable", "expression": expression,
                "missing_values": missing,
                "reason": "no supplied value for: %s; unknown is not treated as 0" % ", ".join(missing)}

    # numeric substitution
    numeric = expr
    warnings = []
    for name, spec in symbols.items():
        numeric = numeric.subs(sp.Symbol(name), spec["value"])
    try:
        value = float(numeric.evalf())
    except Exception as exc:
        return {"status": "error", "error": "numeric evaluation failed: %s" % exc}

    # unit propagation
    def unit_of(node):
        if node.is_Symbol:
            return parse_unit(symbols[str(node)].get("unit"))
        if node.is_Number:
            return _dim(1.0, (0.0,) * 7)
        if node.is_Add:
            parts = [unit_of(a) for a in node.args]
            first = parts[0]
            for other in parts[1:]:
                if None in (first, other):
                    return None
                if any(abs(a - b) > 1e-9 for a, b in zip(first["dims"], other["dims"])):
                    warnings.append("adding terms with different dimensions: %s" % node)
                    return None
            return first
        if node.is_Mul:
            scale, dims = 1.0, (0.0,) * 7
            for a in node.args:
                part = unit_of(a)
                if part is None:
                    return None
                scale *= part["scale"]
                dims = tuple(x + y for x, y in zip(dims, part["dims"]))
            return _dim(scale, dims)
        if node.is_Pow:
            base, exp = node.args
            part = unit_of(base)
            if part is None or not exp.is_Number:
                return None
            power = float(exp)
            return _dim(part["scale"] ** power, tuple(x * power for x in part["dims"]))
        if node.is_Function:
            for a in node.args:
                part = unit_of(a)
                if part is not None and any(abs(x) > 1e-9 for x in part["dims"]):
                    warnings.append("function %s applied to a dimensioned argument" % node.func)
            return _dim(1.0, (0.0,) * 7)
        return None

    unit = unit_of(expr)
    computed_unit = _format_unit(unit["dims"]) if unit else None
    expected = parse_unit(expected_unit) if expected_unit else None
    consistent = None
    if unit and expected:
        consistent = all(abs(a - b) < 1e-9 for a, b in zip(unit["dims"], expected["dims"]))
    if unit and not expected and any(abs(x) > 1e-9 for x in unit["dims"]):
        warnings.append("no expected_unit supplied; computed unit %s was not checked" % computed_unit)

    intermediates = []
    for label in request.get("intermediates") or []:
        try:
            sub = sp.sympify(label, locals={name: sp.Symbol(name) for name in symbols})
            for name, spec in symbols.items():
                sub = sub.subs(sp.Symbol(name), spec["value"])
            intermediates.append({"label": label, "value": float(sub.evalf())})
        except Exception as exc:
            intermediates.append({"label": label, "error": str(exc)})

    status = "ok" if consistent is not False else "inconsistent"
    return {
        "status": status,
        "expression": expression,
        "numeric_value": value,
        "computed_unit": computed_unit,
        "expected_unit": expected_unit,
        "dimension_consistent": consistent,
        "intermediates": intermediates,
        "warnings": warnings,
        "missing_values": [],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Formula evaluator with dimensional analysis")
    parser.add_argument("--input", "-i", help="JSON request path; default stdin")
    parser.add_argument("--out", "-o", help="JSON result path; default stdout")
    args = parser.parse_args(argv)
    if args.input:
        with open(args.input, "r", encoding="utf-8") as handle:
            request = json.load(handle)
    else:
        request = json.load(sys.stdin)
    try:
        result = evaluate(request)
    except Exception as exc:  # keep the contract even on unexpected failure
        result = {"status": "error", "error": str(exc)}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0 if result.get("status") in ("ok", "inconsistent", "not_computable") else 1


if __name__ == "__main__":
    raise SystemExit(main())
