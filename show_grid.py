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
from collections import defaultdict

import ie_feed
from board import arguments, loop
from effects import CYCLE, FPS, PULSE, SLOWEST, SPEED, breathe, comet, compose, line_of_cells, period
from gb_flows import ROUTES, southward_flows
from geo import load_cells, nearest_cell
from grid_feed import INTERCONNECTORS, snapshot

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
                        frames[step][cell] = (PULSE, comet(behind, gap, gap - 1.5))
                position += 1
    return frames


def link_fades(cells: dict, mix: dict) -> list[dict]:
    """Return, for each frame of the cycle, {cell: (colour, strength)} for the undersea links."""
    arriving = defaultdict(float)  # landing cell -> MW coming ashore there, negative if leaving
    for code, (_, lat, lon) in INTERCONNECTORS.items():
        megawatts = mix.get(code, 0)
        arriving[nearest_cell(cells, lat, lon)] += megawatts
        if code in IRISH_ENDS:
            arriving[nearest_cell(cells, *IRISH_ENDS[code])] -= megawatts
    return breathe(arriving, 10)


def main() -> None:
    """Fetch both grids once and animate them."""
    host, seconds = arguments(__doc__)
    cells = load_cells()
    gb = snapshot()
    irish_units, _ = ie_feed.units(dt.datetime.now(dt.timezone.utc))
    generators = generator_cells(cells, gb['units'] + irish_units)
    flows = southward_flows(gb['units'], gb['mix'])
    print(f"{gb['time']:%H:%M} UTC: {sum(on for _, on in generators.values())} of {len(generators)} generator LEDs on")
    for name, megawatts in flows.items():
        print(f'  {name:18}{megawatts:7.0f} MW southwards', flush=True)

    base = {cell: colour for cell, (colour, _) in generators.items()}
    overlays = [route_pulses(cells, flows), link_fades(cells, gb['mix'])]
    loop(host, compose(cells, base, overlays), FPS, seconds)


if __name__ == '__main__':
    main()
