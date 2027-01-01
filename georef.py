"""Fit the projection in geo.py by matching real coastlines to the LED positions.

A one-off: run it only to re-derive the constants. Needs numpy, scipy and Pillow.
Coastlines are Natural Earth (public domain), downloaded once into cache/.
"""

import json

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.optimize import minimize

from geo import load_cells
from grid_feed import cached

LAND = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_map_units.geojson'
COLS, ROWS = 36, 54
LON0, LAT0, RES = -11.5, 61.5, 100  # raster origin and pixels per degree
SAMPLES = (np.arange(5) - 2) / 5  # sample points across each cell


def land_raster() -> np.ndarray:
    """Draw the British Isles finely in plain longitude and latitude."""
    canvas = Image.new('L', (int(14.0 * RES), int(12.0 * RES)), 0)
    draw = ImageDraw.Draw(canvas)
    for feature in json.loads(cached('land.geojson', LAND))['features']:
        geometry = feature['geometry']
        polygons = geometry['coordinates'] if geometry['type'] == 'MultiPolygon' else [geometry['coordinates']]
        for polygon in polygons:
            ring = np.array(polygon[0])
            lon, lat = ring.mean(axis=0)[:2]
            if -11 < lon < 2.0 and 49.8 < lat < 61 and not (lat < 50.0 and lon > -3):  # leave out France
                draw.polygon([((x - LON0) * RES, (LAT0 - y) * RES) for x, y in ring[:, :2]], fill=255)
    return np.asarray(canvas, float) / 255


def mercator(lat: float) -> float:
    """Return the Mercator ordinate in degrees."""
    return np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


def coverage(params: np.ndarray, land: np.ndarray) -> np.ndarray:
    """Return the land fraction of every grid cell for (lon0, mercator0, deg/col, deg/row, shear)."""
    lon0, y0, dx, dy, shear = params
    cols, rows = np.meshgrid(*[(np.arange(n)[:, None] + SAMPLES).ravel() for n in (COLS, ROWS)])
    lon = lon0 + dx * cols + shear * rows
    lat = np.degrees(2 * np.arctan(np.exp(np.radians(y0 - dy * rows))) - np.pi / 2)
    values = ndimage.map_coordinates(land, [(LAT0 - lat) * RES, (lon - LON0) * RES], order=1)
    return values.reshape(ROWS, len(SAMPLES), COLS, len(SAMPLES)).mean((1, 3))


def main() -> None:
    """Fit from several starting points and print the best constants."""
    mask = np.zeros((ROWS, COLS))
    for col, row in load_cells():
        mask[row, col] = 1
    land = land_raster()

    top, bottom = mercator(60.75), mercator(50.1)
    start = np.array([-10.4, top, 12.0 / (COLS - 1), (top - bottom) / (ROWS - 1), 0.0])
    rng = np.random.default_rng(0)
    best = None
    for trial in range(8):
        jitter = rng.normal(0, [0.3, 0.3, 0.012, 0.008, 0.005]) if trial else 0
        result = minimize(
            lambda p: ((coverage(p, land) - mask) ** 2).mean(),
            start + jitter,
            method='Nelder-Mead',
            options={'maxiter': 2500, 'xatol': 1e-5, 'fatol': 1e-7},
        )
        if best is None or result.fun < best.fun:
            best = result

    fit = coverage(best.x, land) > 0.5
    overlap = (fit & (mask > 0)).sum() / (fit | (mask > 0)).sum()
    names = ('LON_AT_COL_0', 'MERCATOR_AT_ROW_0', 'DEG_PER_COL', 'MERCATOR_DEG_PER_ROW', 'SHEAR_DEG_PER_ROW')
    for name, value in zip(names, best.x):
        print(f'{name} = {value:.4f}')
    print(f'overlap between land and LEDs (IoU): {overlap:.3f}')


if __name__ == '__main__':
    main()
