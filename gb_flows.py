"""Estimate how much power is moving north to south inside Great Britain.

No public feed measures this, but energy conservation gives it: the flow south across a line is
the generation plus imports north of it, minus the demand north of it. Generation and imports are
live. The share of demand north of each line is the assumption, taken roughly from population.

Losses, embedded generation and east-west detail are ignored.
"""

from grid_feed import GENERATING_FUELS, INTERCONNECTORS


def north_of_border(lat: float, lon: float) -> bool:
    """Return True north of a straight line from Gretna to Berwick."""
    return lat > 55.0 + (lon + 3.05) * (0.77 / 1.05)


# name: (is this point north of the line?, share of GB demand north of it)
BOUNDARIES = {
    'north Scotland': (lambda lat, lon: lat > 56.2, 0.02),
    'Scotland-England': (north_of_border, 0.09),
    'North-Midlands': (lambda lat, lon: lat > 53.0, 0.32),
    'Midlands-South': (lambda lat, lon: lat > 52.2, 0.52),
}

# Two routes through real substations, each a list of (boundary it crosses, waypoints from north to south)
ROUTES = {
    'west': [
        ('north Scotland', [(57.45, -4.50), (56.00, -3.90)]),
        ('Scotland-England', [(56.00, -3.90), (55.70, -4.00), (54.95, -2.95), (54.20, -2.75)]),
        ('North-Midlands', [(54.20, -2.75), (53.75, -2.72), (53.40, -2.40), (52.70, -2.00)]),
        ('Midlands-South', [(52.70, -2.00), (52.20, -1.60), (51.60, -0.60)]),
    ],
    'east': [
        ('north Scotland', [(57.50, -1.90), (57.23, -2.35), (56.50, -2.95), (56.00, -3.50)]),
        ('Scotland-England', [(56.00, -3.50), (55.97, -2.45), (54.97, -1.75), (54.55, -1.30)]),
        ('North-Midlands', [(54.55, -1.30), (53.74, -1.00), (53.36, -0.81), (52.75, -0.60)]),
        ('Midlands-South', [(52.75, -0.60), (52.20, -0.20), (51.65, -0.10)]),
    ],
}


def southward_flows(units: list[dict], mix: dict) -> dict[str, float]:
    """Return {boundary: MW flowing south across it}. Negative means northwards."""
    placed = [u for u in units if u['lat'] is not None and u['fuel'] in GENERATING_FUELS - {'OTHER'}]
    links = [(lat, lon, mix.get(code, 0)) for code, (_, lat, lon) in INTERCONNECTORS.items()]
    demand = sum(u['mw'] for u in placed) + sum(mw for _, _, mw in links)
    flows = {}
    for name, (is_north, share) in BOUNDARIES.items():
        generation = sum(u['mw'] for u in placed if is_north(u['lat'], u['lon']))
        imports = sum(mw for lat, lon, mw in links if is_north(lat, lon))
        flows[name] = generation + imports - share * demand
    return flows
