#!/usr/bin/env python3
"""Deterministic formula evaluator with dimensional analysis and domain guarding.

Reads one JSON request (file or stdin) and writes one JSON result (stdout and,
optionally, --out). It performs the checks a paper reader needs, in order:

  1. numeric substitution of the supplied values into the expression;
  2. domain guard on the substituted expression (division by zero, log/sqrt of
     a non-positive number, complex/overflow results are never reported as a pass);
  3. unit propagation over the expression tree;
  4. dimensional consistency against an optional expected/target unit.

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
{ "status": "ok"|"inconsistent"|"not_computable"|"error",
  "numeric_value": <number|null>, "dimension_consistent": <bool|null>,
  "domain_issues": [...], "dimension_issues": [...], "warnings": [...] }

sympy is used when available for parsing and evaluation. A clear error is
returned if it is missing rather than silently degrading the check.
"""
import argparse
import json
import math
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
    "Aang": (0, 1, 0, 0, 0, 0, 0),
    "Å": (0, 1, 0, 0, 0, 0, 0),
    "angstrom": (0, 1, 0, 0, 0, 0, 0),
    # dimensionful angle units: all dimensionless (no SI dimension), but they
    # carry a scale so trig arguments converted to radians stay correct.
    "rad": (0, 0, 0, 0, 0, 0, 0),
    "deg": (0, 0, 0, 0, 0, 0, 0),
    "°": (0, 0, 0, 0, 0, 0, 0),
    "mrad": (0, 0, 0, 0, 0, 0, 0),
    "sr": (0, 0, 0, 0, 0, 0, 0),
    "1": (0, 0, 0, 0, 0, 0, 0),
    "": (0, 0, 0, 0, 0, 0, 0),
}

# multiplicative scale to the canonical form for value conversion; applied only
# to the *numeric* path for angle units, kept separate from dimension vectors.
_ANGLE_TO_RAD = {
    "rad": 1.0,
    "deg": math.pi / 180.0,
    "°": math.pi / 180.0,
    "mrad": 1e-3,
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
    return {"scale": base["scale"] ** exponent, "dims": dims}


def _known(name):
    return name in _DERIVED or name in BASE_DIMS or name == "g"


def parse_unit(text):
    """Parse a unit product/quotient like 'kg*m/s^2' into a dimension vector.

    Spaces are treated as product separators, so 'm s' (metre-second) is kept
    distinct from 'ms' (millisecond): whitespace is NOT silently stripped.
    """
    if text is None:
        return None
    text = str(text).replace("·", "*").replace("⋅", "*").replace("µ", "u").replace("μ", "u")
    # keep the space/product-vs-prefix distinction: a space is multiplication.
    text = text.replace(" ", "*").replace("\u00a0", "*")
    if text in _DERIVED or text in BASE_DIMS or text == "g":
        return _parse_factor(text)
    result = _dim(1.0, (0.0,) * 7)
    sign = 1.0
    for maybe in _split_product(text):
        if maybe in ("/", "*"):
            if maybe == "/":
                sign = -1.0
            else:
                sign = 1.0
            continue
        factor = _parse_factor(maybe)
        result = _dim(result["scale"] * (factor["scale"] ** sign),
                      tuple(a + sign * b for a, b in zip(result["dims"], factor["dims"])))
    return result


def _split_product(text):
    out, buf = [], ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "*/":
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        else:
            buf += ch
        i += 1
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
        # evaluate=False keeps x/x as a division instead of simplifying to 1,
        # so a 0/0 hole at x=0 is caught by the domain guard rather than hidden.
        expr = sp.sympify(
            expression,
            locals={name: sp.Symbol(name) for name in symbols},
            evaluate=False,
        )
    except Exception as exc:
        return {"status": "error", "error": "cannot parse expression: %s" % exc}

    used = {str(s) for s in expr.free_symbols}
    missing = sorted(name for name in used if name not in symbols or symbols[name].get("value") is None)
    if missing:
        return {"status": "not_computable", "expression": expression,
                "missing_values": missing,
                "reason": "no supplied value for: %s; unknown is not treated as 0" % ", ".join(missing)}

    # numeric substitution with angle conversion for trig arguments.
    numeric = expr
    warnings = []
    domain_issues = []
    angle_symbols = _angle_symbols(expr)

    for name, spec in symbols.items():
        val = spec["value"]
        unit = spec.get("unit")
        # if this symbol feeds a trig function and carries an angle unit,
        # convert to radians so sin(30 deg) is sin(pi/6), not sin(30 rad).
        if unit in _ANGLE_TO_RAD and name in angle_symbols:
            val = float(val) * _ANGLE_TO_RAD[unit]
            warnings.append("converted angle %s from %s to radians" % (name, unit))
        numeric = numeric.subs(sp.Symbol(name), val)

    numeric_value = None
    try:
        evald = numeric.evalf()
        if evald.is_infinite or evald is sp.nan or evald is sp.zoo:
            domain_issues.append(
                "non-finite result (division by zero / overflow / log(<=0) / sqrt(<0)): %s" % evald)
        elif evald.is_complex and abs(evald.as_real_imag()[1]) > 1e-15:
            domain_issues.append("evaluation left the real domain (complex result): %s" % evald)
        else:
            fval = float(evald.as_real_imag()[0] if evald.is_complex else evald)
            if not math.isfinite(fval):
                domain_issues.append(
                    "non-finite result (division by zero / overflow / log(<=0) / sqrt(<0)): %s" % evald)
            else:
                numeric_value = fval
    except Exception as exc:
        domain_issues.append("numeric evaluation failed (likely domain error): %s" % exc)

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
            if part is None:
                return None
            if not exp.is_Number:
                warnings.append("exponent is not a constant; unit not propagated: %s" % node)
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
    dimension_issues = [w for w in warnings if "dimension" in w or "function" in w]
    expected = parse_unit(expected_unit) if expected_unit else None
    consistent = None
    if unit and expected:
        consistent = all(abs(a - b) < 1e-9 for a, b in zip(unit["dims"], expected["dims"]))
        if not consistent:
            dimension_issues.append(
                "computed unit %s is inconsistent with expected %s" % (computed_unit, expected_unit))
    if unit and not expected and any(abs(x) > 1e-9 for x in unit["dims"]):
        warnings.append("no expected_unit supplied; computed unit %s was not checked" % computed_unit)

    intermediates = []
    for label in request.get("intermediates") or []:
        try:
            sub = sp.sympify(label, locals={name: sp.Symbol(name) for name in symbols})
            for name, spec in symbols.items():
                sub = sub.subs(sp.Symbol(name), spec["value"])
            iv = float(sub.evalf())
            if not math.isfinite(iv):
                raise ValueError("non-finite intermediate")
            intermediates.append({"label": label, "value": iv})
        except Exception as exc:
            intermediates.append({"label": label, "error": str(exc)})

    if domain_issues:
        status = "error"
    elif consistent is False:
        status = "inconsistent"
    else:
        status = "ok"
    return {
        "status": status,
        "expression": expression,
        "numeric_value": numeric_value,
        "computed_unit": computed_unit,
        "expected_unit": expected_unit,
        "dimension_consistent": consistent,
        "domain_issues": domain_issues,
        "dimension_issues": dimension_issues,
        "intermediates": intermediates,
        "warnings": warnings,
        "missing_values": [],
    }


def _angle_symbols(expr):
    """Return the set of symbol names that appear as an argument of a trig /
    inverse-trig function evaluated in radians by sympy."""
    import sympy as sp
    trig = (sp.sin, sp.cos, sp.tan, sp.asin, sp.acos, sp.atan, sp.atan2)
    found = set()
    def walk(node):
        if isinstance(node, trig):
            for a in node.args:
                for s in a.free_symbols:
                    found.add(str(s))
        for a in getattr(node, "args", []):
            walk(a)
    walk(expr)
    return found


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