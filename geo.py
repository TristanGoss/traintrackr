"""Place longitude/latitude on the board's grid.

The constants come from georef.py, which fits a Mercator projection to the LED positions
using Natural Earth coastlines (86% overlap between real land and LED cells).
"""

import csv
import math
from pathlib import Path

LON_AT_COL_0 = -10.274
MERCATOR_AT_ROW_0 = 75.8589
DEG_PER_COL = 0.3288
MERCATOR_DEG_PER_ROW = 0.3384
SHEAR_DEG_PER_ROW = 0.0049


def load_cells() -> dict[tuple[int, int], int]:
    """Return {(col, row): led index} for every LED."""
    with (Path(__file__).parent / 'uk_map_leds.csv').open(newline='') as f:
        return {(int(d['col_from_west']), int(d['row_from_north'])): int(d['led']) for d in csv.DictReader(f)}


def to_grid(lat: float, lon: float) -> tuple[float, float]:
    """Return the fractional (col, row) of a point."""
    mercator = math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))
    row = (MERCATOR_AT_ROW_0 - mercator) / MERCATOR_DEG_PER_ROW
    col = (lon - LON_AT_COL_0 - SHEAR_DEG_PER_ROW * row) / DEG_PER_COL
    return col, row


def nearest_cell(cells: dict, lat: float, lon: float) -> tuple[int, int]:
    """Return the LED cell closest to a point. Offshore sites land on the nearest coast."""
    col, row = to_grid(lat, lon)
    return min(cells, key=lambda c: (c[0] - col) ** 2 + (c[1] - row) ** 2)
