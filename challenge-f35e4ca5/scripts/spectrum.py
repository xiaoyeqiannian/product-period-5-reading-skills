"""One isolated positive peak per supplied window."""
import json
import math
import sys
from calibrate import fit_axis, convert, finite_number


def peak(points):
    h = max(y for x, y in points)
    indices = [i for i, (_, y) in enumerate(points) if math.isclose(y, h, rel_tol=0, abs_tol=8*math.ulp(max(abs(z) for _, z in points)))]
    i, j = indices[0], indices[-1]
    if not i or j == len(points)-1 or j-i+1 != len(indices):
        raise ValueError("unresolved or clipped peak")
    return dict(height=h, position_interval=[points[i][0], points[j][0]])


def width(points, apex):
    if apex is None:
        return dict(fwhm=None, fwhm_reason="unknown_background")
    h = apex["height"]
    if h <= 0:
        return dict(fwhm=None, fwhm_reason="nonpositive_peak")
    half = h / 2
    center = max(range(len(points)), key=lambda i: points[i][1])

    def crossing(step):
        for i in range(center, len(points)-1 if step == 1 else 0, step):
            x, y = points[i]
            u, v = points[i+step]
            if v <= half < y:
                return x + (u-x) * ((y-half)/(y-v))
        return None

    left, right = crossing(-1), crossing(1)
    if left is None or right is None:
        return dict(fwhm=None, fwhm_reason="missing_half_height_crossing")
    if not left < right or not math.isfinite(right-left):
        return dict(fwhm=None, fwhm_reason="unresolved_width")
    return dict(fwhm=right-left, left_half_x=left, right_half_x=right, half_height=half)


def read(req):
    x, y = [fit_axis(req["axes"][k], k) for k in "xy"]
    mode = req.get("mode", "unknown")
    if mode not in ("unknown", "reference", "corrected"):
        raise ValueError("invalid mode")
    source = req.get("source")
    if mode != "unknown" and (not isinstance(source, str) or not source.strip()):
        raise ValueError("missing background evidence")
    raw, corrected = [], []
    for row in req["rows"]:
        def value(k, axis):
            return finite_number(convert(finite_number(row[k], k), 0, axis)[0], k)
        t, h = value("x", x), value("sample", y)
        raw.append((t, h))
        if mode == "reference":
            corrected.append((t, finite_number(h-value("reference", y), "difference")))
    raw.sort()
    if len(set(t for t, h in raw)) != len(raw):
        raise ValueError("duplicate wavelength")
    apparent = peak(raw)
    result = dict(status="answered", apparent=apparent, mode=mode, source=source,
                corrected=peak(sorted(corrected)) if corrected else
                apparent if mode == "corrected" else None)
    result.update(width(sorted(corrected) if corrected else raw, result["corrected"]))
    return result


if __name__ == "__main__":
    try:
        with open(sys.argv[1]) as f:
            print(json.dumps(read(json.load(f)), allow_nan=False))
    except (ValueError, KeyError, TypeError, ArithmeticError, IndexError) as e:
        print(json.dumps(dict(status="insufficient_evidence", reason=str(e))))
        sys.exit(2)
