"""Show one snapshot of the British and Irish grids on the map.

Usage: python show_grid.py <board-ip> [seconds]

Generating sites: coloured by main fuel, bright if generating and dim if not.
Flows use one scale everywhere: the more power, the more often an LED pulses.
    6 GW or more: every 1.2 s.  3 GW: 1.6 s.  1.5 GW: 2.4 s.  750 MW: 3.2 s.
    300 MW: 4.8 s.  Less: 9.6 s for undersea links, and nothing on the internal routes.
Within Great Britain: white comets run along two routes in the direction of the estimated flow.
Undersea links: each end fades to red if power is leaving that shore, and to white if arriving.
    Links to the continent have only their British end on the board.
An LED shared with a generator cross-fades from the generator's colour and back.
"""

import datetime as dt
import math
import sys
from collections import defaultdict

import ie_feed
from board import N_LEDS, build_request, play
from gb_flows import ROUTES, southward_flows
from geo import load_cells, nearest_cell, to_grid
from grid_feed import INTERCONNECTORS, snapshot

FPS = 5
CYCLE = 48  # frames; every comet period and link slot divides it
SPEED = 0.5  # LEDs per frame
GAMMA = 1.8  # LEDs are linear and eyes are not, so fades are shaped to look even
# (at least this many MW, frames between pulses)
PERIODS = ((6000, 6), (3000, 8), (1500, 12), (750, 16), (300, 24))
SLOWEST = 48
LEAVING, ARRIVING, PULSE = 'f800', 'ffff', 'ffff'
# fuel group: (bright, dim) in RGB565
COLOURS = {
    'wind': ('3e0', '100'),
    'gas': ('7a00', '2080'),
    'nuclear': ('780f', '2004'),
    'biomass': ('7be0', '2100'),
    'hydro': ('f', '4'),
    'pumped': ('3ef', '104'),
}
GROUPS = {
    'WIND': 'wind',
    'CCGT': 'gas',
    'OCGT': 'gas',
    'NUCLEAR': 'nuclear',
    'BIOMASS': 'biomass',
    'NPSHYD': 'hydro',
    'PS': 'pumped',
}
# far ends of the links that come ashore elsewhere on this board
IRISH_ENDS = {'INTIRL': (54.83, -5.77), 'INTEW': (53.52, -6.09), 'INTGRNL': (52.28, -6.99)}


def generator_cells(cells: dict, units: list[dict]) -> dict:
    """Return {cell: (colour, is_on)} for every located generating unit."""
    output, capacity = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    for u in units:
        group = GROUPS.get(u['fuel'])
        if group and u['lat'] is not None:
            cell = nearest_cell(cells, u['lat'], u['lon'])
            output[cell][group] += max(u['mw'], 0)
            capacity[cell][group] += u['capacity']

    shown = {}
    for cell, by_group in output.items():
        on = sum(by_group.values()) > 1
        ranking = by_group if on else capacity[cell]
        shown[cell] = (COLOURS[max(ranking, key=ranking.get)][0 if on else 1], on)
    return shown


def line_of_cells(cells: dict, waypoints: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """Return the LEDs passed through, in order, by straight lines between waypoints."""
    path = []
    for start, end in zip(waypoints, waypoints[1:]):
        (c0, r0), (c1, r1) = to_grid(*start), to_grid(*end)
        steps = int(max(abs(c1 - c0), abs(r1 - r0)) * 2) + 1
        for i in range(steps + 1):
            c, r = c0 + (c1 - c0) * i / steps, r0 + (r1 - r0) * i / steps
            cell = min(cells, key=lambda x: (x[0] - c) ** 2 + (x[1] - r) ** 2)
            if cell not in path:
                path.append(cell)
    return path


def period(megawatts: float) -> int:
    """Return the number of frames between pulses for a flow."""
    return next((frames for threshold, frames in PERIODS if abs(megawatts) >= threshold), SLOWEST)


def comet(behind: float, gap: int) -> float:
    """Return the brightness, 0 to 1, of an LED this many LEDs behind the nearest comet head."""
    if behind > gap - 1:  # the next head is about to arrive
        return behind - (gap - 1)
    return max(0.0, 1 - behind / (gap - 1.5))


def route_pulses(cells: dict, flows: dict) -> list[dict]:
    """Return, for each frame of the cycle, {cell: (colour, strength)} for flows inside Great Britain."""
    frames = [{} for _ in range(CYCLE)]
    for legs in ROUTES.values():
        position, seen = 0, set()  # position runs on across legs so comets cross boundaries smoothly
        for boundary, waypoints in legs:
            megawatts = flows[boundary]
            # comets this far apart, moving at SPEED, pass each LED once per period
            gap = int(period(megawatts) * SPEED) if period(megawatts) < SLOWEST else 0
            direction = 1 if megawatts >= 0 else -1
            for cell in line_of_cells(cells, waypoints):
                if cell in seen:
                    continue
                seen.add(cell)
                for step in range(CYCLE):
                    if gap:
                        behind = (SPEED * step - direction * position) % gap
                        frames[step][cell] = (PULSE, comet(behind, gap))
                position += 1
    return frames


def swell(step: int, length: int) -> float:
    """Return a smooth rise and fall from 0 to 1 and back over `length` frames."""
    return math.sin(math.pi * (step + 0.5) / length) ** 2


def link_fades(cells: dict, mix: dict) -> list[dict]:
    """Return, for each frame of the cycle, {cell: (colour, strength)} for the undersea links."""
    arriving = defaultdict(float)  # landing cell -> MW coming ashore there, negative if leaving
    for code, (_, lat, lon) in INTERCONNECTORS.items():
        megawatts = mix.get(code, 0)
        arriving[nearest_cell(cells, lat, lon)] += megawatts
        if code in IRISH_ENDS:
            arriving[nearest_cell(cells, *IRISH_ENDS[code])] -= megawatts

    frames = [{} for _ in range(CYCLE)]
    for cell, megawatts in arriving.items():
        if abs(megawatts) <= 10:
            continue
        length = period(megawatts)
        for step in range(CYCLE):
            frames[step][cell] = (ARRIVING if megawatts > 0 else LEAVING, swell(step % length, length))
    return frames


def blend(base: str, colour: str, strength: float) -> str:
    """Cross-fade between two RGB565 hex colours."""
    amount = strength**GAMMA
    a, b = int(base, 16), int(colour, 16)
    mixed = 0
    for shift, mask in ((11, 31), (5, 63), (0, 31)):
        low, high = (a >> shift) & mask, (b >> shift) & mask
        mixed |= round(low + amount * (high - low)) << shift
    return format(mixed, 'x')


def animation(host: str, cells: dict, generators: dict, overlays: list[list[dict]]) -> list[bytes]:
    """Build one cycle of frames: the static generators with the moving overlays faded over them."""
    base = ['0'] * N_LEDS
    for cell, (colour, _) in generators.items():
        base[cells[cell]] = colour
    frames = []
    for step in range(CYCLE):
        values = base.copy()
        for overlay in overlays:
            for cell, (colour, strength) in overlay[step].items():
                values[cells[cell]] = blend(values[cells[cell]], colour, strength)
        frames.append(build_request(host, values))
    return frames


def main() -> None:
    """Fetch both grids once and animate them."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 300

    cells = load_cells()
    gb = snapshot()
    irish_units, _ = ie_feed.units(dt.datetime.now(dt.timezone.utc))
    generators = generator_cells(cells, gb['units'] + irish_units)
    flows = southward_flows(gb['units'], gb['mix'])
    print(f"{gb['time']:%H:%M} UTC: {sum(on for _, on in generators.values())} of {len(generators)} generator LEDs on")
    for name, megawatts in flows.items():
        print(f'  {name:18}{megawatts:7.0f} MW southwards', flush=True)

    cycle = animation(host, cells, generators, [route_pulses(cells, flows), link_fades(cells, gb['mix'])])
    frames = (cycle * (int(seconds * FPS) // CYCLE + 1))[: int(seconds * FPS)]
    acks, retries = play(host, frames, FPS)
    print(f'sent {len(acks)} frames with {retries} retries')


if __name__ == '__main__':
    main()
