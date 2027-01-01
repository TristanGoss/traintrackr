"""Replay one day of aircraft over the British Isles as a time lapse. A feasibility test.

Usage:
    python flights.py extract <day.tar.aa> <day.tar.ab> <out.npz>   # cut a global archive down
    python flights.py replay <board-ip> <out.npz> [loops]

Archives are adsb.lol's daily globe_history releases (ODbL 1.0). Needs numpy.
Colour shows height: orange below 10,000 ft, blue above. Brightness shows how much traffic is there.
Two digits over the Highlands give the hour (UTC).
"""

import gzip
import json
import sys
import tarfile

import numpy as np

from board import N_LEDS, build_request, play
from geo import load_cells, to_grid

LAT_RANGE, LON_RANGE = (49.0, 62.0), (-12.0, 3.5)
FPS = 5
FRAMES = 1200  # one day in four minutes, 72 s per frame
MAX_GAP = 600  # seconds; longer gaps in a track are not interpolated
LOW_FEET = 10_000
PERSISTENCE = 0.55  # share of each LED's glow carried to the next frame
PEAK = 0.8  # of full LED output
LOW_COLOUR, HIGH_COLOUR = np.array([1.0, 0.35, 0.0]), np.array([0.0, 0.45, 1.0])
CLOCK_LEFT, CLOCK_TOP, CLOCK_COLOUR = 18, 15, '4208'
SEGMENTS = {
    'a': [(0, 0), (1, 0), (2, 0)],
    'b': [(2, 0), (2, 1), (2, 2)],
    'c': [(2, 2), (2, 3), (2, 4)],
    'd': [(0, 4), (1, 4), (2, 4)],
    'e': [(0, 2), (0, 3), (0, 4)],
    'f': [(0, 0), (0, 1), (0, 2)],
    'g': [(0, 2), (1, 2), (2, 2)],
}
DIGITS = ['abcdef', 'bc', 'abged', 'abgcd', 'fgbc', 'afgcd', 'afgedc', 'abc', 'abcdefg', 'abcdfg']


class Joined:
    """Read several files as one stream, as the archive is published in parts."""

    def __init__(self, paths: list[str]) -> None:
        self.files = [open(p, 'rb') for p in paths]

    def read(self, size: int) -> bytes:
        """Return up to `size` bytes, moving to the next part when one runs out."""
        data = b''
        while self.files and len(data) < size:
            chunk = self.files[0].read(size - len(data))
            if not chunk:
                self.files.pop(0).close()
            data += chunk
        return data


def extract(parts: list[str], out: str) -> None:
    """Keep every airborne position inside the British Isles box, without unpacking the archive to disk."""
    ids, times, lats, lons, alts = [], [], [], [], []
    aircraft = seen = 0
    with tarfile.open(fileobj=Joined(parts), mode='r|') as archive:
        for member in archive:
            if not (member.isfile() and 'trace_full_' in member.name):
                continue
            raw = archive.extractfile(member).read()
            trace = json.loads(gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw)
            seen += 1
            kept = [
                (trace['timestamp'] + p[0], p[1], p[2], p[3])
                for p in trace['trace']
                if isinstance(p[3], (int, float))  # skips aircraft on the ground and unknown heights
                and LAT_RANGE[0] < p[1] < LAT_RANGE[1]
                and LON_RANGE[0] < p[2] < LON_RANGE[1]
            ]
            if kept:
                t, lat, lon, alt = zip(*kept)
                ids += [aircraft] * len(kept)
                times += t
                lats += lat
                lons += lon
                alts += alt
                aircraft += 1
            if seen % 10000 == 0:
                print(f'{seen} tracks read, {aircraft} over the box', flush=True)
    np.savez_compressed(
        out,
        id=np.array(ids, np.int32),
        time=np.array(times, np.float64),
        lat=np.array(lats, np.float32),
        lon=np.array(lons, np.float32),
        alt=np.array(alts, np.float32),
    )
    print(f'{seen} tracks read; {aircraft} over the box, {len(ids)} positions')


def sample(data: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate every track at each frame time. Return frame, lat, lon and alt arrays."""
    start = np.floor(np.median(data['time']) / 86400) * 86400  # midnight UTC of the day
    ticks = start + np.arange(FRAMES) * 86400 / FRAMES
    order = np.lexsort((data['time'], data['id']))
    ids, time, lat, lon, alt = (data[k][order] for k in ('id', 'time', 'lat', 'lon', 'alt'))
    out = [[], [], [], []]
    edges = np.r_[0, np.nonzero(np.diff(ids))[0] + 1, len(ids)]
    for a, b in zip(edges[:-1], edges[1:]):
        t = time[a:b]
        after = np.searchsorted(t, ticks)
        inside = (after > 0) & (after < len(t))
        frames = np.nonzero(inside)[0]
        frames = frames[t[after[frames]] - t[after[frames] - 1] <= MAX_GAP]
        if len(frames):
            out[0].append(frames)
            for column, values in zip(out[1:], (lat, lon, alt)):
                column.append(np.interp(ticks[frames], t, values[a:b]))
    return tuple(np.concatenate(c) for c in out)


def densities(frames: np.ndarray, lat: np.ndarray, lon: np.ndarray, alt: np.ndarray, cells: dict) -> np.ndarray:
    """Share each aircraft between its four surrounding LEDs, so movement is smooth.

    Returns an array of (frame, low or high, led).
    """
    grid = np.array([to_grid(a, o) for a, o in zip(lat, lon)])
    base = np.floor(grid).astype(int)
    part = grid - base
    lookup = np.full((60, 44), -1)  # [row + 3, col + 4]
    for (col, row), led in cells.items():
        lookup[row + 3, col + 4] = led
    total = np.zeros((FRAMES, 2, N_LEDS))
    band = (alt >= LOW_FEET).astype(int)
    for dc in (0, 1):
        for dr in (0, 1):
            weight = np.abs(1 - dc - part[:, 0]) * np.abs(1 - dr - part[:, 1])
            col, row = base[:, 0] + dc + 4, base[:, 1] + dr + 3
            inside = (col >= 0) & (col < 44) & (row >= 0) & (row < 60)
            led = np.where(inside, lookup[np.clip(row, 0, 59), np.clip(col, 0, 43)], -1)
            on_board = led >= 0  # aircraft over the sea have nowhere to show
            np.add.at(total, (frames[on_board], band[on_board], led[on_board]), weight[on_board])
    return total


def render(density: np.ndarray, cells: dict, host: str) -> list[bytes]:
    """Turn densities into frames with a short glow, log-scaled so airports do not drown everything else."""
    glow = np.zeros_like(density[0])
    glows = np.empty_like(density)
    for k, now in enumerate(density):
        glow = PERSISTENCE * glow + (1 - PERSISTENCE) * now
        glows[k] = glow
    amount = glows.sum(axis=1)
    full = np.percentile(amount[amount > 0.05], 98)
    level = np.clip(np.log1p(4 * amount / full) / np.log1p(4), 0, 1)
    low_share = glows[:, 0] / np.maximum(amount, 1e-9)
    rgb = (LOW_COLOUR * low_share[..., None] + HIGH_COLOUR * (1 - low_share[..., None])) * (PEAK * level**1.4)[..., None]
    r, g, b = (np.round(rgb[..., i] * top).astype(int) for i, top in enumerate((31, 63, 31)))
    values = (r << 11) | (g << 5) | b

    requests = []
    for k in range(FRAMES):
        frame = [format(v, 'x') for v in values[k]]
        hour = f'{k * 24 // FRAMES:02d}'
        for x in range(7):
            for y in range(5):
                frame[cells[CLOCK_LEFT + x, CLOCK_TOP + y]] = '0'
        for slot, digit in enumerate(hour):
            for segment in DIGITS[int(digit)]:
                for x, y in SEGMENTS[segment]:
                    frame[cells[CLOCK_LEFT + 4 * slot + x, CLOCK_TOP + y]] = CLOCK_COLOUR
        requests.append(build_request(host, frame))
    return requests


def replay(host: str, path: str, loops: int) -> None:
    """Render the day, print its shape and play it."""
    cells = load_cells()
    with np.load(path) as data:
        frames, lat, lon, alt = sample(data)
    per_frame = np.bincount(frames, minlength=FRAMES)
    print('aircraft airborne in the box, hourly:', [int(h) for h in per_frame.reshape(24, -1).mean(1).round()])
    requests = render(densities(frames, lat, lon, alt, cells), cells, host)
    print(f'playing {FRAMES / FPS:.0f} s per day, {loops} time(s)', flush=True)
    for _ in range(loops):
        acks, retries = play(host, requests, FPS)
        print(f'loop took {acks[-1]:.0f} s with {retries} retries', flush=True)


if __name__ == '__main__':
    if len(sys.argv) == 5 and sys.argv[1] == 'extract':
        extract(sys.argv[2:4], sys.argv[4])
    elif len(sys.argv) in (4, 5) and sys.argv[1] == 'replay':
        replay(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) == 5 else 1)
    else:
        sys.exit(__doc__)
