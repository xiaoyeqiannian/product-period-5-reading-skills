"""Read isolated solid markers or a capped vertical stem crossed by a line."""
from statistics import median
from calibrate import convert_axis
from units import convert


class Unreadable(ValueError):
    """Insufficient pixel support for a reading."""


def span(rows):
    if not rows or rows[-1]-rows[0]+1 != len(rows):
        raise Unreadable('missing or ambiguous run')
    return (rows[0]+rows[-1])/2


def locate(mask, x, window, feature, radius):
    """mask is a binary PIL image, window a half-open row interval."""
    top, end = window
    auto = radius == 'auto' and feature == 'interval'
    if auto:
        if not (0 < x < mask.width-1 and 0 <= top < end <= mask.height):
            raise ValueError('window outside image')
        # Tick rounding may pick the column adjacent to a thin stem.
        def support(k):
            return [y for y in range(top,end) if mask.getpixel((k,y))]
        rows = support(x)
        if not rows or len(rows) != rows[-1]-rows[0]+1:
            options = [k for k in (x-1,x+1) if (r := support(k)) and len(r)==r[-1]-r[0]+1]
            if len(options)!=1:
                raise Unreadable('ambiguous stem')
            x = options[0]
            rows = support(x)
        def reach(y, step):
            n = 0
            while 0 <= x+step*(n+1) < mask.width and mask.getpixel((x+step*(n+1),y)):
                n += 1
            return n
        centers = [x+(reach(y,1)-reach(y,-1))/2 for y in (rows[0],rows[-1])]
        if abs(centers[0]-centers[1]) > 1 or abs(median(centers)-x)>1.5:
            raise Unreadable('unaligned caps')
        x = round(median(centers))
        rows = support(x)
        span(rows)
        half = min(reach(y,d) for y in (rows[0],rows[-1]) for d in (-1,1))
        radius = round(0.8*half)
        if radius < 3:
            raise Unreadable('insufficient cap width')
    if not (2 <= radius < x < mask.width-radius-1 and 0 <= top < end <= mask.height):
        raise ValueError('window outside image')

    def column(dx):
        rows = [y for y in range(top,end) if mask.getpixel((x+dx,y))]
        center = span(rows)
        if rows[0] == top or rows[-1] == end-1:
            raise Unreadable('feature clipped')
        return rows, center

    stem, center = column(0)
    if feature == 'marker':
        if len(stem) < 2*radius+1 or any(len(column(i)[0]) < radius for i in (-radius,radius)):
            raise Unreadable('insufficient marker support')
        if all(len(column(i)[0]) > len(stem) for i in (-radius,radius)):
            raise Unreadable('possible occlusion at marker center')
        return center
    if feature != 'interval':
        raise ValueError('unknown feature')
    caps = [y for y in stem if all(mask.getpixel((x+i,y)) for i in range(-radius,radius+1))]
    gaps = [i for i in range(1,len(caps)) if caps[i] > caps[i-1]+1]
    if (len(gaps)!=1 and not (auto and len(gaps)==2)) or caps[0]!=stem[0] or caps[-1]!=stem[-1]:
        raise Unreadable('need two distinct end caps')
    upper, lower = caps[:gaps[0]], caps[gaps[-1]:]
    if auto:
        # Fit each arm outside both caps, including steep turns.
        def intercept(direction):
            pts = []
            for i in range(half+2, 3*half+3):
                k = x+direction*i
                if not 0 <= k < mask.width:
                    break
                ys = support(k)
                if not ys or ys[0]==top or ys[-1]==end-1:
                    break
                pts.append((k-median(centers), span(ys)))
            if len(pts)<5:
                raise Unreadable('short arm')
            u,v = (sum(z)/len(pts) for z in zip(*pts))
            slope = sum((a-u)*(b-v) for a,b in pts)/sum((a-u)**2 for a,b in pts)
            c = v-slope*u
            if max(abs(b-c-slope*a) for a,b in pts)>1:
                raise Unreadable('nonlinear arm')
            for i in range(1,half+2):
                k = x+direction*i
                expected = c+slope*(k-median(centers))
                if not any(abs(y-expected)<=1+abs(slope) for y in support(k)):
                    raise Unreadable('broken arm')
            # At a turn the thick stroke can span the cap detector.
            # Check all interior ink off the stem against this arm.
            if len(gaps)==2:
                for i in range(max(2, half//2), radius+1):
                    k = x+direction*i
                    expected = c+slope*(k-median(centers))
                    ink = [y for y in support(k) if upper[-1]<y<lower[0]]
                    span(ink)
                    if abs(median(ink)-expected)>1 or len(ink)>len(support(x+direction*(half+2)))+1:
                        raise Unreadable('unexplained interior stroke')
            return c
        left,right = intercept(-1),intercept(1)
        center = (left+right)/2
        if abs(left-right)>2 or not upper[-1]<center<lower[0]:
            raise Unreadable('inconsistent intersection')
        return center, span(upper), span(lower)
    def crossing(i):
        return span([y for y in range(upper[-1]+1,lower[0]) if mask.getpixel((x+i,y))])
    center = median((crossing(i)+crossing(-i))/2 for i in (radius-1,radius))
    return center, span(upper), span(lower)


def answer(source, label, axes, side, mask, x, window, part='marker', radius=3,
           target=None, allowance=1.5, *, agg_tick_px=None):
    if agg_tick_px is not None and (type(agg_tick_px) is not int or agg_tick_px < 1):
        raise ValueError('need rounded positive Agg tick stroke width in pixels')
    axis = axes[side]
    if allowance <= 0:
        raise ValueError('need positive reading allowance')
    def value(y):
        return convert_axis(y,1,axis,'y')[0]
    if part == 'marker':
        y = locate(mask,x,window,part,radius)
    else:
        mid, a, b = locate(mask,x,window,'interval',radius)
        low, high = sorted((a,b),key=value)
        y = {'center':mid,'lower':low,'upper':high}[part]
    # Odd snapped ticks have a half-pixel phase relative to unsnapped lines.
    phase = .5 if part == 'center' and agg_tick_px and agg_tick_px % 2 else 0
    y_read = y + phase if phase else y
    v = value(y_read)
    error = max(abs(value(y_read+i)-v) for i in (-allowance,allowance))
    unit = convert_axis(y,1,axis,'y')[3]
    if target and target != unit:
        converted = convert(dict(source=unit,target=target,value=v,error=error))
        v,error = converted['value'],converted['error']
    return dict(value=v,unit=target or unit,source=source,
                locator=f'{label}, {part} x={x}, y={y:g}',
                uncertainty=error,
                reason=f'{side} axis ({unit}) to {target or unit}, {part} from mask, max shift at ±{allowance} px, not statistical error' + ('; unsnapped line mapped to odd Agg ticks (+0.5 px)' if phase else ''))


def read_slot(source, label, axes, side, mask, x, window, part='marker',
              radius=3, target=None, allowance=1.5, *, limitations, occluder=None, agg_tick_px=None):
    """For ordered contracts allowing unknown values and partial results."""
    if part not in ('marker', 'center', 'lower', 'upper'):
        raise ValueError('unknown part')
    try:
        return answer(source, label, axes, side, mask, x, window, part,
                      radius, target, allowance, agg_tick_px=agg_tick_px)
    except Unreadable as exc:
        locator = f'{label}, {part} x={x}'
        reason = f'{side} axis: {exc}'
        limitations.append(f'{source} {locator}: {reason}')
        slot = dict(value='unknown', unit=target or axes[side]['unit'],
                    source=source, locator=locator, uncertainty=None, reason=reason)

        if part == 'marker' and occluder is not None:
            bound = marker_bound(mask, occluder, x, window, radius, axes[side], target, allowance)
            if bound is not None:
                slot['marker_bound'] = bound
        return slot


def marker_bound(mask, cover, x, window, radius, axis, target, allowance):
    # Every possible solid center must be foreground or covered at this x.
    if mask.size != cover.size:
        raise ValueError('mask size mismatch')
    if axis['segmented']:
        return None
    top, end = window
    visible = {y for y in range(top,end) if mask.getpixel((x,y))}
    hidden = {y for y in range(top,end) if cover.getpixel((x,y))}
    rows = sorted(visible | hidden)
    if (len(visible)<2 or not hidden or visible & hidden or
        len(rows)<2*radius+1 or rows[-1]-rows[0]+1 != len(rows)
        or rows[0]==top or rows[-1]==end-1):
        return None
    # Require visible shoulders on both sides of the central fragment.
    for dx in (-radius,radius):
        if sum(bool(mask.getpixel((x+dx,y))) for y in visible) < 2:
            return None
    values = []
    for y in (rows[0]-allowance, rows[-1]+allowance):
        v,_,_,unit = convert_axis(y,1,axis,'y')
        if target and target != unit:
            v = convert(dict(source=unit,target=target,value=v,error=0))['value']
        values.append(v)
    return dict(upper=max(values), rows=[rows[0],rows[-1]], allowance=allowance)


def maximum_slot(samples, *, limitations):
    """Maximum value over all expected markers on one calibrated series."""
    rows = list(samples)
    if not rows:
        raise ValueError('expected sample positions required')
    first = rows[0]
    if any((r['source'], r['unit']) != (first['source'], first['unit']) for r in rows):
        raise ValueError('inconsistent series source or unit')
    missing = [r['locator'] for r in rows if r['value'] == 'unknown']
    readable = [r for r in rows if r['value'] != 'unknown']
    best = max(readable, key=lambda r: r['value'], default=None)
    proof = []
    if missing and best:
        floor = best['value'] - best['uncertainty']
        for row in rows:
            if row['value'] != 'unknown':
                continue
            bound = row.get('marker_bound')
            if not bound or not bound['upper'] < floor:
                break
            proof.append(f"{row['locator']} visible+covered y={bound['rows']} ±{bound['allowance']} px, "
                         f"upper {bound['upper']!r} < {floor!r} {first['unit']}")
    if missing and len(proof) != len(missing):
        reason = 'Maximum depends on unreadable samples: ' + ', '.join(missing)
        limitations.append(first['source'] + ' ' + reason)
        return dict(value='unknown', unit=first['unit'], source=first['source'],
                    locator='maximum over supplied samples', uncertainty=None, reason=reason)
    # A different marker can set the upper bound of the maximum.
    upper = max(r['value'] + r['uncertainty'] for r in readable)
    return dict(best, uncertainty=max(best['uncertainty'], upper-best['value']),
                reason=f"Maximum of {len(readable)} sample estimates, allowing for competing upper bounds. "
                       + best['reason'] + ''.join('. ' + p for p in proof))


def compare_cell(slot, rows, group, column, table, unit, *, convert_units=False, strict_bounds=False):
    """Compare a plot slot with a uniquely keyed numeric CSV cell or confirmed strict bound."""
    from cell_values import classify
    from decimal import Decimal
    from math import isfinite

    evidence = dict(plot=slot, table=table, group=group, column=column,
                    status='unresolved')
    if not rows or not rows[0] or rows[0][1:].count(column) != 1:
        return dict(evidence, reason='missing or ambiguous column')
    matches = [(i, row) for i, row in enumerate(rows[1:], 2) if row and row[0] == group]
    if len(matches) != 1 or len(matches[0][1]) != len(rows[0]):
        return dict(evidence, reason='missing, ambiguous or malformed row')
    line, row = matches[0]
    raw = row[rows[0].index(column, 1)]
    evidence.update(row_number=line, raw=raw, table_unit=unit)
    cell = classify(raw, {})
    bound = (strict_bounds is True and cell['kind'] in ('upper_bound', 'lower_bound')
             and 'limit' in cell)
    if not bound and (cell['kind'] != 'measured' or 'uncertainty' in cell):
        return dict(evidence, reason='not a single reported number')
    value, error = slot.get('value'), slot.get('uncertainty')
    if not unit or (slot.get('unit') != unit and convert_units is not True):
        return dict(evidence, reason='check units before comparison')
    number = cell['limit' if bound else 'value']
    if any(type(x) not in (float, int) or not isfinite(x)
           for x in (value, error, number)) or error < 0:
        return dict(evidence, reason='missing reading or error bound')
    reported = Decimal(str(number))
    if slot.get('unit') != unit:
        from units import conversion_exponent
        from decimal import DecimalException
        try:
            exponent = conversion_exponent(unit, slot.get('unit'))
            reported = reported.scaleb(exponent)
            scaled = float(reported)
            if not isfinite(scaled) or (number and not scaled):
                raise ValueError()
        except (DecimalException, ValueError, OverflowError):
            return dict(evidence, reason='incompatible units or conversion out of range')
        if not bound:
            evidence['table_in_plot_unit'] = scaled
        evidence.update(comparison_unit=slot['unit'], scale_exponent=exponent)
    if bound:
        from fractions import Fraction
        center, radius = Fraction(str(value)), Fraction(str(error))
        low, high = center - radius, center + radius
        limit = Fraction(reported)
        upper = cell['kind'] == 'upper_bound'
        outside = low >= limit if upper else high <= limit
        inside = high < limit if upper else low > limit
        return dict(evidence, relation='<' if upper else '>',
                    limit_in_plot_unit=float(reported),
                    status='conflict' if outside else 'compatible' if inside else 'unresolved',
                    reason='reading interval violates strict bound' if outside else
                           'entire interval satisfies bound, exact value unknown' if inside else
                           'interval includes allowed and excluded values')
    delta = Decimal(str(value)) - reported
    if not isfinite(float(delta)):
        return dict(evidence, reason='difference out of range')
    status = ('match' if not delta else 'within_reading_error'
              if abs(delta) <= Decimal(str(error)) else 'conflict')
    return dict(evidence, status=status, plot_minus_table=float(delta))


def compare_metric(slot, rows, group, metric, table, *, strict_bounds=False):
    """Resolve a literal metric (unit) header after confirming shared conditions."""
    import re
    matches = []
    if rows and rows[0] and isinstance(metric, str) and metric.strip():
        for label in rows[0][1:]:
            parsed = re.fullmatch(r'(.+?)\s*\(([^()]+)\)', label.strip())
            if parsed and parsed[1].strip() == metric.strip():
                matches.append((label, parsed[2].strip()))
            elif label.strip() == metric.strip():
                matches.append((label, ''))
    if len(matches) != 1 or not matches[0][1]:
        return dict(plot=slot, table=table, group=group, metric=metric,
                    status='unresolved', reason='missing or ambiguous metric or unit')
    column, unit = matches[0]
    return dict(compare_cell(slot, rows, group, column, table, unit,
                             convert_units=True, strict_bounds=strict_bounds), metric=metric)


def scatter_slots(image, labels, color, xs, x_unit, y_unit, *, limitations,
                  side='left', allowance=1.5, legend_bbox=None, occluder_colors=None):
    """Isolated opaque circles in a single framed plot. xs in displayed units."""
    from pathlib import Path
    from math import isfinite
    from pixel_probe import analyze
    from scatter import extract
    from autoscale import classify_ticks
    from calibrate import prepare_axis

    if side not in ('left', 'right') or not isfinite(allowance) or allowance <= 0:
        raise ValueError('invalid axis or pixel allowance')
    path = Path(image).resolve()
    probe = analyze(dict(image=str(path), labels=labels), path)
    def axis(key, name, unit):
        fit = classify_ticks(probe['labeled_ticks'][key])
        if fit['status'] != 'answered':
            raise Unreadable(f'check {key} tick labels and scale')
        return prepare_axis(dict(fit, unit=unit), name)

    horizontal = axis('bottom', 'x', x_unit)
    vertical = axis(side, 'y', y_unit)
    box = [round(v) for v in probe['plot_bbox']]
    marks = extract(dict(image=str(path), plot_bbox=box, series_color=color,
                         antialiased=True, legend_bbox=legend_bbox, occluder_colors=occluder_colors))
    if legend_bbox is not None:
        limitations.append(f'{image}: excluded legend {legend_bbox}, hidden points cannot be assessed')

    def covers(lo, hi, x):
        a, b = sorted(convert_axis(p, 1, horizontal, 'x')[0]
                      for p in (lo-allowance, hi+allowance))
        return a <= x <= b

    xs = list(xs)
    if any(type(x) not in (int, float) or not isfinite(x) for x in xs):
        raise ValueError('finite numeric x required')
    matches = {x: [] for x in xs}
    for p in marks['points']:
        targets = [x for x in matches if covers(p['x_pixel'], p['x_pixel'], x)]
        for x in targets:
            matches[x].append((p, len(targets)))
    slots = []
    for x in xs:
        hits = matches[x]
        blocked = any(covers(l, r-1, x) for l, _, r, _ in marks['ambiguous'])
        loc = f'x={x} {x_unit}, RGB={color}, {side}'
        shared = any(n > 1 for _, n in hits)
        if len(hits) != 1 or blocked or shared:
            reason = f'{len(hits)} matching circles, ambiguous ink={blocked}'
            if shared:
                reason += '; same circle matches distinct requested x values'
            limitations.append(f'{image} {loc}: {reason}')
            slots.append(dict(source=str(image), locator=loc, value='unknown',
                              unit=y_unit, uncertainty=None, reason=reason))
            continue
        p, _ = hits[0]
        y = p['y_pixel']
        if p.get('occluded_pixels'):
            loc += f", fitted visible arc, {p['occluded_pixels']} pixels occluded"
            limitations.append(f'{image} {loc}: partial overlap, verify visible arc')
        def at(row):
            return convert_axis(row, 1, vertical, 'y')[0]
        v = at(y)
        slots.append(dict(source=str(image), locator=f"{loc}, px=({p['x_pixel']},{y})",
                          value=v, unit=y_unit,
                          uncertainty=max(abs(at(y+d)-v) for d in (-allowance, allowance)),
                          reason=f'unique circle within ±{allowance} px on x; '
                                 f'y shift ±{allowance} px, not statistical error'))
    return slots
