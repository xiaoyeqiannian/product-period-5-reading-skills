"""One isolated positive peak per supplied window (optional multi-peak mode)."""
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


def _peaks_option(req):
    if "peaks" not in req:
        return None
    raw = req["peaks"]
    if raw is False:
        return None
    if raw is True:
        return dict(min_separation=0.0, min_prominence=0.0)
    if not isinstance(raw, dict):
        raise ValueError("invalid peaks option")
    unknown = set(raw) - {"min_separation", "min_prominence"}
    if unknown:
        raise ValueError("unknown peaks option: " + sorted(unknown)[0])
    out = dict(min_separation=0.0, min_prominence=0.0)
    for key in out:
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("invalid peaks " + key)
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError("invalid peaks " + key)
        out[key] = value
    return out


def _detect_peaks(points, mode, min_separation, min_prominence):
    n = len(points)
    ys = [y for _, y in points]
    tol = 8 * math.ulp(max(abs(y) for y in ys))
    groups = []
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(ys[j+1] - ys[i]) <= tol:
            j += 1
        groups.append((i, j))
        i = j + 1

    maxima = []
    for i, j in groups:
        if i > 0 and j < n - 1 and ys[i-1] < ys[i] and ys[j+1] < ys[j]:
            maxima.append((i, j))
        elif i == 0 and j == n - 1:
            raise ValueError("no resolved local maximum")
        elif i == 0 and ys[j+1] < ys[j]:
            raise ValueError("unresolved or clipped peak at window boundary")
        elif j == n - 1 and ys[i-1] < ys[i]:
            raise ValueError("unresolved or clipped peak at window boundary")
    if not maxima:
        raise ValueError("no resolved local maximum")
    for L, R in maxima:
        if ys[L] <= 0:
            raise ValueError("nonpositive_peak")

    if min_separation > 0:
        centers = [(points[L][0] + points[R][0]) / 2 for L, R in maxima]
        for a, b in zip(centers, centers[1:]):
            if b - a < min_separation:
                raise ValueError("peaks closer than min_separation")

    valleys = []
    for k in range(len(maxima) - 1):
        a = maxima[k][1] + 1
        b = maxima[k+1][0] - 1
        if a > b:
            raise ValueError("unresolved adjacent peaks")
        low = min(ys[a:b+1])
        idxs = [t for t in range(a, b+1) if abs(ys[t] - low) <= tol]
        valleys.append((idxs[0], idxs[-1]))

    def crossing(L, R, lb, rb, half):
        def walk(start, step, bound):
            prev_i = start
            prev_y = ys[start]
            t = start + step
            while (t >= bound) if step == -1 else (t <= bound):
                y = ys[t]
                if y <= half:
                    if y == half:
                        return points[t][0]
                    if prev_y == half:
                        return points[prev_i][0]
                    x0, x1 = points[prev_i][0], points[t][0]
                    return x0 + (x1 - x0) * ((prev_y - half) / (prev_y - y))
                prev_i, prev_y = t, y
                t += step
            return None
        left = walk(L, -1, lb)
        right = walk(R, 1, rb)
        if left is None or right is None:
            return dict(fwhm=None, fwhm_reason="missing_half_height_crossing")
        if not left < right or not math.isfinite(right - left):
            return dict(fwhm=None, fwhm_reason="unresolved_width")
        return dict(fwhm=right-left, left_half_x=left, right_half_x=right,
                    half_height=half)

    def prominence(L, R, h):
        def side(start, step):
            best = None
            t = start
            while 0 <= t < n:
                y = ys[t]
                if y > h + tol:
                    break
                best = y if best is None else min(best, y)
                t += step
            return best
        left_min = side(L - 1, -1)
        right_min = side(R + 1, 1)
        if left_min is None or right_min is None:
            return None
        return h - max(left_min, right_min)

    all_peaks, peaks, excluded = [], [], []
    for k, (L, R) in enumerate(maxima):
        h = ys[L]
        lb = 0 if k == 0 else valleys[k-1][1]
        rb = n - 1 if k == len(maxima) - 1 else valleys[k][0]
        entry = {
            "position_interval": [points[L][0], points[R][0]],
            "height": h,
            "prominence": prominence(L, R, h),
        }
        if mode == "unknown":
            entry.update(fwhm=None, fwhm_reason="unknown_background")
        else:
            entry.update(crossing(L, R, lb, rb, h / 2))
        all_peaks.append(entry)
        if (min_prominence > 0 and entry["prominence"] is not None
                and entry["prominence"] <
                min_prominence - 1e-12 * max(1.0, abs(min_prominence))):
            excluded.append(dict(entry, excluded_reason="below_min_prominence"))
        else:
            peaks.append(entry)
    if not peaks:
        raise ValueError("no peak above min_prominence")
    return peaks, excluded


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
    peaks_option = _peaks_option(req)
    if peaks_option is not None:
        effective = sorted(corrected) if corrected else raw
        peaks, excluded = _detect_peaks(
            effective, mode, peaks_option["min_separation"],
            peaks_option["min_prominence"])
        return dict(status="answered", mode=mode, source=source,
                    peaks=peaks, excluded_peaks=excluded)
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
