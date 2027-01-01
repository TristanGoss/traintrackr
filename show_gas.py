"""Show one snapshot of where Britain's and Ireland's gas comes from.

Usage: python show_gas.py <board-ip> [seconds]

Entry sites: orange pipeline terminals and cyan LNG, bright if gas is entering.
Storage: magenta, brighter the fuller.
Gas from abroad fades its entry to white and gas leaving fades it to red, as on the power map.
White comets run along trunk routes in the direction of the estimated flow.
More flow means more frequent pulses: about 50 mscm/d every 2.4 s, 20 every 4.8 s. Routes
carrying less than 7.5 mscm/d show nothing.

Entry and export flows are measured, and storage stock is the latest daily figure. Flows along the routes are an estimate: the network is a
hand-drawn simplification, solved like a resistor circuit, with demand spread by population.
"""

import math
import sys
from collections import defaultdict

import gas_feed
from board import N_LEDS, build_request, play
from geo import load_cells, nearest_cell
from show_grid import (
    ARRIVING,
    CYCLE,
    FPS,
    LEAVING,
    PULSE,
    SLOWEST,
    SPEED,
    blend,
    line_of_cells,
    period,
    swell,
)

# kind: (bright, dim) in RGB565, in order of which wins when sites share an LED
COLOURS = {'pipe': ('7a00', '2080'), 'lng': ('3ef', '104')}
EMPTY, FULL = '2004', 'f81f'  # storage
# storage sites, largest first so that they get the closest LEDs
STORES = {
    'Rough': (53.80, 0.45),
    'Stublach': (53.22, -2.42),
    'Hornsea': (53.91, -0.15),
    'Humbly Grove': (51.17, -0.98),
    'Aldbrough': (53.83, -0.10),
    'Holford': (53.27, -2.47),
    'Hatfield Moor': (53.55, -0.95),
    'Hill Top': (53.12, -2.50),
    'Hole House Farm': (53.13, -2.42),
}
PERIOD_SCALE = 40  # one mscm/d pulses like 40 MW on the power map, which keeps the trunks legible
TAIL = 2.5  # LEDs
EASINGTON, CHESHIRE = (53.66, 0.11), (53.23, -2.45)
BACTON, GRAIN, MILFORD = (52.86, 1.46), (51.44, 0.70), (51.71, -5.05)
ST_FERGUS, TEESSIDE = (57.57, -1.84), (54.62, -1.12)
# National Gas site name: (kind, comes from abroad, position, network node)
SITES = {
    'ST FERGUS MOBIL': ('pipe', False, ST_FERGUS, 'St Fergus'),
    'ST FERGUS NSMP': ('pipe', False, ST_FERGUS, 'St Fergus'),
    'ST FERGUS SHELL': ('pipe', False, ST_FERGUS, 'St Fergus'),
    'TEESSIDE CATS': ('pipe', False, TEESSIDE, 'Teesside'),
    'TEESSIDE PX': ('pipe', False, TEESSIDE, 'Teesside'),
    'EASINGTON LANGELED': ('pipe', True, EASINGTON, 'Easington'),
    'EASINGTON DIMLINGTON': ('pipe', False, EASINGTON, 'Easington'),
    'EASINGTON ROUGH ST': ('storage', False, EASINGTON, 'Easington'),
    'ALDBROUGH': ('storage', False, (53.83, -0.10), 'Easington'),
    'HORNSEA': ('storage', False, (53.91, -0.15), 'Easington'),
    'THEDDLETHORPE': ('pipe', False, (53.37, 0.22), 'Hatton'),
    'BACTON PERENCO': ('pipe', False, BACTON, 'Bacton'),
    'BACTON SEAL': ('pipe', False, BACTON, 'Bacton'),
    'BACTON SHELL': ('pipe', False, BACTON, 'Bacton'),
    'BACTON BBL': ('pipe', True, BACTON, 'Bacton'),
    'BACTON IC': ('pipe', True, BACTON, 'Bacton'),
    'GRAIN NTS 1': ('lng', True, GRAIN, 'Grain'),
    'GRAIN NTS 2': ('lng', True, GRAIN, 'Grain'),
    'MILFORD HAVEN - DRAGON': ('lng', True, MILFORD, 'Milford'),
    'MILFORD HAVEN - SOUTH HOOK': ('lng', True, MILFORD, 'Milford'),
    'BARROW TERMINAL': ('pipe', False, (54.09, -3.17), 'Barrow'),
    'HILLTOP': ('storage', False, CHESHIRE, 'Warrington'),
    'HOLE HOUSE FARM': ('storage', False, CHESHIRE, 'Warrington'),
    'HOLFORD': ('storage', False, CHESHIRE, 'Warrington'),
    'STUBLACH': ('storage', False, CHESHIRE, 'Warrington'),
}
EXPORTS = {'Bacton BBL Export': 'Bacton', 'Bacton INT Export': 'Bacton', 'Moffat Export': 'Brighouse Bay'}
IRISH_SITES = {
    'Bellanaboy': ('pipe', False, (54.22, -9.73), 'Bellanaboy'),
    'Inch': ('pipe', False, (51.80, -8.20), 'Cork'),
    'Moffat': ('pipe', True, (53.55, -6.10), 'Loughshinny'),
}
# node: (position, share of demand, roughly by population)
BRITISH_NODES = {
    'St Fergus': (ST_FERGUS, 0),
    'Aberdeen': ((57.10, -2.25), 1),
    'Kirriemuir': ((56.67, -3.00), 1.5),
    'Avonbridge': ((55.94, -3.74), 6),
    'Moffat': ((55.33, -3.44), 0),
    'Brighouse Bay': ((54.80, -4.17), 0),
    'Carlisle': ((54.95, -2.95), 1),
    'Barrow': ((54.09, -3.17), 0.3),
    'Newcastle': ((54.97, -1.70), 4),
    'Teesside': (TEESSIDE, 2),
    'Leeds': ((53.75, -1.50), 8),
    'Easington': (EASINGTON, 1),
    'Hatton': ((53.17, -0.35), 2),
    'Warrington': ((53.40, -2.60), 11),
    'Birmingham': ((52.50, -1.90), 11),
    'Peterborough': ((52.60, -0.25), 4),
    'Bacton': (BACTON, 2),
    'London': ((51.55, -0.10), 20),
    'Grain': (GRAIN, 2),
    'Southampton': ((51.00, -1.30), 8),
    'Tirley': ((51.94, -2.23), 4),
    'Exeter': ((50.80, -3.40), 3),
    'Felindre': ((51.72, -3.97), 3),
    'Milford': (MILFORD, 0),
}
# (from, to, waypoints between)
BRITISH_EDGES = [
    ('St Fergus', 'Aberdeen', []),
    ('Aberdeen', 'Kirriemuir', []),
    ('Kirriemuir', 'Avonbridge', [(56.30, -3.50)]),
    ('Avonbridge', 'Moffat', []),
    ('Moffat', 'Brighouse Bay', [(55.05, -3.60)]),
    ('Moffat', 'Carlisle', []),
    ('Avonbridge', 'Newcastle', [(55.95, -2.50), (55.75, -2.05)]),
    ('Carlisle', 'Warrington', [(54.30, -2.75), (53.75, -2.65)]),
    ('Barrow', 'Warrington', [(54.15, -2.80), (53.75, -2.65)]),
    ('Newcastle', 'Teesside', []),
    ('Teesside', 'Leeds', []),
    ('Easington', 'Leeds', [(53.74, -0.60)]),
    ('Easington', 'Hatton', [(53.60, -0.30)]),
    ('Leeds', 'Hatton', []),
    ('Hatton', 'Warrington', [(53.15, -1.50)]),
    ('Hatton', 'Peterborough', []),
    ('Bacton', 'Peterborough', [(52.75, 0.40)]),
    ('Bacton', 'London', [(52.00, 0.90)]),
    ('Peterborough', 'London', []),
    ('Peterborough', 'Birmingham', []),
    ('Warrington', 'Birmingham', []),
    ('Birmingham', 'Tirley', []),
    ('Felindre', 'Tirley', [(51.95, -3.00)]),
    ('Milford', 'Felindre', []),
    ('Tirley', 'Southampton', [(51.55, -1.80)]),
    ('Tirley', 'London', [(51.75, -1.25)]),
    ('Tirley', 'Exeter', [(51.45, -2.55), (51.00, -3.00)]),
    ('London', 'Grain', []),
    ('London', 'Southampton', []),
]
IRISH_NODES = {
    'Bellanaboy': ((54.22, -9.73), 0),
    'Galway': ((53.30, -8.90), 1),
    'Limerick': ((52.66, -8.60), 1),
    'Cork': ((51.90, -8.47), 3),
    'Dublin': ((53.35, -6.35), 6),
    'Loughshinny': ((53.55, -6.10), 0),
}
IRISH_EDGES = [
    ('Bellanaboy', 'Galway', [(53.85, -9.30)]),
    ('Galway', 'Dublin', [(53.40, -7.90)]),
    ('Galway', 'Limerick', []),
    ('Limerick', 'Cork', []),
    ('Dublin', 'Cork', [(52.65, -7.25)]),
    ('Loughshinny', 'Dublin', []),
]


def potentials(nodes: dict, edges: list, injection: dict) -> dict[str, float]:
    """Solve the resistor network: resistance is length, and injections are currents summing to zero."""
    names = list(nodes)[1:]  # the first node is earth
    matrix = {a: {b: 0.0 for b in names} for a in names}
    for a, b, _ in edges:
        (lat_a, lon_a), (lat_b, lon_b) = nodes[a][0], nodes[b][0]
        conductance = 1 / math.hypot(lat_a - lat_b, (lon_a - lon_b) * math.cos(math.radians(lat_a)))
        for here, there in ((a, b), (b, a)):
            if here in matrix:
                matrix[here][here] += conductance
                if there in matrix:
                    matrix[here][there] -= conductance
    right = {n: injection.get(n, 0.0) for n in names}
    for i, pivot in enumerate(names):  # Gaussian elimination
        for row in names[i + 1 :]:
            factor = matrix[row][pivot] / matrix[pivot][pivot]
            for column in names[i:]:
                matrix[row][column] -= factor * matrix[pivot][column]
            right[row] -= factor * right[pivot]
    solved = {list(nodes)[0]: 0.0}
    for i in reversed(range(len(names))):
        row = names[i]
        rest = sum(matrix[row][n] * solved[n] for n in names[i + 1 :])
        solved[row] = (right[row] - rest) / matrix[row][row]
    return solved


def route_flows(nodes: dict, edges: list, supply: dict, exports: dict, storing: dict) -> list[tuple]:
    """Return (upstream, downstream, waypoints, mscm/d) for each edge."""
    # whatever is not exported or stored is taken to be used, spread by each node's share
    used = sum(supply.values()) - sum(exports.values()) - sum(storing.values())
    total = sum(share for _, share in nodes.values())
    injection = {
        n: supply.get(n, 0) - exports.get(n, 0) - storing.get(n, 0) - used * share / total
        for n, (_, share) in nodes.items()
    }
    level = potentials(nodes, edges, injection)
    flows = []
    for a, b, via in edges:
        (lat_a, lon_a), (lat_b, lon_b) = nodes[a][0], nodes[b][0]
        conductance = 1 / math.hypot(lat_a - lat_b, (lon_a - lon_b) * math.cos(math.radians(lat_a)))
        flow = (level[a] - level[b]) * conductance
        flows.append((a, b, via, flow) if flow >= 0 else (b, a, via[::-1], -flow))
    return sorted(flows, key=lambda f: -level[f[0]])  # upstream first


def route_pulses(cells: dict, nodes: dict, flows: list, clear: set) -> list[dict]:
    """Return, for each frame of the cycle, {cell: (colour, strength)} for comets, leaving `clear` cells alone."""
    frames = [{} for _ in range(CYCLE)]
    start, feeder, carried = defaultdict(int), defaultdict(float), {}
    for upstream, downstream, via, flow in flows:
        path = line_of_cells(cells, [nodes[upstream][0], *via, nodes[downstream][0]])
        if flow > feeder[downstream]:  # comets carry on in step from the largest feeder
            feeder[downstream], start[downstream] = flow, start[upstream] + len(path) - 1
        frequency = period(flow * PERIOD_SCALE)
        if frequency >= SLOWEST:
            continue
        gap = int(frequency * SPEED)
        for k, cell in enumerate(path):
            if cell in clear or flow <= carried.get(cell, 0):  # where routes share an LED, the larger flow shows
                continue
            carried[cell] = flow
            for step in range(CYCLE):
                behind = (SPEED * step - start[upstream] - k) % gap
                frames[step][cell] = (PULSE, max(1 - behind / TAIL, behind - (gap - 1), 0.0))
    return frames


def entry_cells(cells: dict, entries: list[tuple]) -> dict:
    """Return {cell: colour} for entry sites, given (kind, position, mscm/d)."""
    order = list(COLOURS)
    by_cell = defaultdict(lambda: defaultdict(float))
    for kind, position, flow in entries:
        by_cell[nearest_cell(cells, *position)][kind] += flow
    shown = {}
    for cell, kinds in by_cell.items():
        active = [k for k in kinds if kinds[k] > 0.05]
        kind = min(active or kinds, key=order.index)
        shown[cell] = COLOURS[kind][0 if active else 1]
    return shown


def crossing_fades(cells: dict, crossings: list[tuple]) -> list[dict]:
    """Return, for each frame of the cycle, the fades for gas arriving (+) or leaving (-) at positions."""
    net = defaultdict(float)
    for position, flow in crossings:
        net[nearest_cell(cells, *position)] += flow
    frames = [{} for _ in range(CYCLE)]
    for cell, flow in net.items():
        if abs(flow) <= 0.1:
            continue
        length = period(flow * PERIOD_SCALE)
        for step in range(CYCLE):
            frames[step][cell] = (ARRIVING if flow > 0 else LEAVING, swell(step % length, length))
    return frames


def storage_cells(cells: dict, fills: dict, taken: set) -> dict:
    """Return {cell: colour}, giving every store an LED of its own near where it is."""
    shown = {}
    for name, position in STORES.items():
        free = {cell: led for cell, led in cells.items() if cell not in taken and cell not in shown}
        shown[nearest_cell(free, *position)] = blend(EMPTY, FULL, fills[name])
    return shown


def scene(cells: dict, british: dict, irish: dict, fills: dict) -> tuple[dict, list, list]:
    """Return the entry colours, the overlays and the route flows for one moment."""
    entries, crossings, supply, irish_supply = [], [], defaultdict(float), defaultdict(float)
    for table, state, totals in ((SITES, british, supply), (IRISH_SITES, irish, irish_supply)):
        for name, flow in state['entry'].items():
            if name not in table:
                if name != 'Gormanston':  # the link to Northern Ireland, for which there is no figure
                    print(f'unplaced entry point: {name} {flow:.1f}')
                continue
            kind, abroad, position, node = table[name]
            if kind != 'storage':  # stores show their stock instead
                entries.append((kind, position, flow))
            totals[node] += flow
            if abroad:
                crossings.append((position, flow))

    exports = defaultdict(float)
    for name, node in EXPORTS.items():
        exports[node] += british['exports'][name]
        crossings.append((BRITISH_NODES[node][0], -british['exports'][name]))
    storing = {'Easington': british['injection'] / 2, 'Warrington': british['injection'] / 2}

    gb_flows = route_flows(BRITISH_NODES, BRITISH_EDGES, supply, exports, storing)
    ie_flows = route_flows(IRISH_NODES, IRISH_EDGES, irish_supply, {}, {})
    shown = entry_cells(cells, entries)
    shown.update(storage_cells(cells, fills, set(shown)))
    overlays = [
        route_pulses(cells, BRITISH_NODES, gb_flows, set(shown)),
        route_pulses(cells, IRISH_NODES, ie_flows, set(shown)),
        crossing_fades(cells, crossings),
    ]
    return shown, overlays, gb_flows + ie_flows


def pictures(cells: dict, entries: dict, overlays: list) -> list[list[str]]:
    """Return one cycle of frames as RGB565 values."""
    base = ['0'] * N_LEDS
    for cell, colour in entries.items():
        base[cells[cell]] = colour
    frames = []
    for step in range(CYCLE):
        values = base.copy()
        for overlay in overlays:
            for cell, (colour, strength) in overlay[step].items():
                values[cells[cell]] = blend(values[cells[cell]], colour, strength)
        frames.append(values)
    return frames


def main() -> None:
    """Fetch the flows once and animate them."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 300

    cells = load_cells()
    british, irish, fills = gas_feed.british(), gas_feed.irish(), gas_feed.storage()
    entries, overlays, flows = scene(cells, british, irish, fills)
    print('Storage: ' + ', '.join(f'{name} {fill:.0%}' for name, fill in fills.items()))
    print(f"Britain at {british['time']:%H:%M} UTC, Ireland to {irish['time']:%H:%M} UTC. Estimated route flows:")
    for upstream, downstream, _, flow in sorted(flows, key=lambda f: -f[3]):
        print(f'  {upstream:>13} to {downstream:13}{flow:6.1f} mscm/d', flush=True)

    cycle = [build_request(host, values) for values in pictures(cells, entries, overlays)]
    frames = (cycle * (int(seconds * FPS) // CYCLE + 1))[: int(seconds * FPS)]
    acks, retries = play(host, frames, FPS)
    print(f'sent {len(acks)} frames with {retries} retries')


if __name__ == '__main__':
    main()
