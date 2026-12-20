"""Read signed segment contributions from calibrated vertical boundaries."""
import json
import sys
from pathlib import Path
from calibrate import prepare_axis, convert_axis, finite_number


def measure(row, axis):
    try:
        if axis['segmented']:
            raise ValueError('segmented stacks require separate review')
        ends = [finite_number(row.get(key), key) for key in ('top_pixel', 'bottom_pixel')]
        if ends[0] > ends[1]:
            raise ValueError('expected top before bottom in raster coordinates')
        top, bottom = [convert_axis(y, 0, axis, 'y')[0] for y in ends]
        return dict(id=row['id'], status='answered', top=top, bottom=bottom,
                    contribution=top-bottom, unit=axis['fit']['unit'], pixels=ends)
    except ValueError as error:
        return dict(id=row['id'], status='insufficient_evidence', reason=str(error))


if __name__ == '__main__':
    data = json.loads(Path(sys.argv[1]).read_text())
    axis = prepare_axis(data['axes']['y'], 'y')
    results = [measure(row, axis) for row in data['bars']]
    print(json.dumps(results, allow_nan=False))
    sys.exit(2 if any(r['status'] != 'answered' for r in results) else 0)
