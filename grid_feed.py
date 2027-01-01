"""Live state of the GB power grid from Elexon's public Insights API (no key needed).

Run directly to print a summary: python grid_feed.py

Unit output is its physical notification (PN, the declared plan) overridden by any balancing
acceptance (BOALF) in force. That is near real time but is not metered output.

Unit locations come from chrsphr/gb-grid (MIT licence), downloaded once into cache/.
Contains BMRS data (c) Elexon Limited.
"""

import datetime as dt
import functools
import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path

ELEXON = 'https://data.elexon.co.uk/bmrs/api/v1'
LOCATIONS = 'https://raw.githubusercontent.com/chrsphr/gb-grid/main/src/gb_grid/migrations/0016.bmu_refresh_fix.sql'
CACHE = Path(__file__).parent / 'cache'
GENERATING_FUELS = {'WIND', 'CCGT', 'OCGT', 'NUCLEAR', 'BIOMASS', 'NPSHYD', 'PS', 'OIL', 'OTHER'}

# interconnector code: (name, GB landing latitude, longitude)
INTERCONNECTORS = {
    'INTFR': ('IFA (France)', 51.10, 0.98),
    'INTIFA2': ('IFA2 (France)', 50.81, -1.21),
    'INTELEC': ('ElecLink (France)', 51.10, 1.13),
    'INTNED': ('BritNed (Netherlands)', 51.44, 0.71),
    'INTNEM': ('Nemo (Belgium)', 51.31, 1.34),
    'INTNSL': ('North Sea Link (Norway)', 55.13, -1.51),
    'INTVKL': ('Viking (Denmark)', 52.93, -0.19),
    'INTIRL': ('Moyle (N. Ireland)', 55.07, -4.98),
    'INTEW': ('East-West (Ireland)', 53.23, -3.07),
    'INTGRNL': ('Greenlink (Ireland)', 51.68, -4.99),
}


def fetch(url: str, body: dict | None = None) -> bytes:
    """GET a public URL, or POST `body` to it as JSON."""
    headers, data = {'User-Agent': 'traintrackr-grid'}, None
    if body is not None:
        headers['Content-Type'], data = 'application/json', json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def cached(name: str, url: str) -> str:
    """Return a slow-changing download, fetching it only the first time."""
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        path.write_bytes(fetch(url))
    return path.read_text(encoding='utf-8')


def api(path: str) -> list[dict]:
    """Call an Elexon endpoint and return its rows."""
    body = json.loads(fetch(ELEXON + path))
    return body['data'] if isinstance(body, dict) else body


def parse_time(text: str) -> dt.datetime:
    """Parse an API timestamp."""
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00'))


def settlement_period(now: dt.datetime) -> tuple[dt.date, int]:
    """Return the GB settlement date and half-hour period, allowing for British Summer Time."""

    def clock_change(year: int, month: int) -> dt.datetime:
        last = dt.datetime(year, month, 31, 1, tzinfo=dt.timezone.utc)
        return last - dt.timedelta(days=(last.weekday() + 1) % 7)

    def offset(moment: dt.datetime) -> dt.timedelta:
        summer = clock_change(moment.year, 3) <= moment < clock_change(moment.year, 10)
        return dt.timedelta(hours=int(summer))

    day = (now + offset(now)).date()
    midnight = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
    midnight -= offset(midnight - dt.timedelta(hours=1))
    return day, int((now - midnight) / dt.timedelta(minutes=30)) + 1


def level_at(segment: dict, now: dt.datetime) -> float:
    """Linearly interpolate a PN or BOALF segment."""
    start, end = parse_time(segment['timeFrom']), parse_time(segment['timeTo'])
    fraction = (now - start) / (end - start) if end > start else 0
    return segment['levelFrom'] + fraction * (segment['levelTo'] - segment['levelFrom'])


def in_force(segments: list[dict], now: dt.datetime) -> dict[str, float]:
    """Return {unit id: MW now}. Where segments overlap, the later in the list wins."""
    return {
        s['nationalGridBmUnit']: level_at(s, now)
        for s in segments
        if parse_time(s['timeFrom']) <= now <= parse_time(s['timeTo'])
    }


def unit_levels(now: dt.datetime) -> dict[str, float]:
    """Return {unit id: MW now} from PNs, overridden by the latest acceptance in force."""
    day, period = settlement_period(now)
    query = f'settlementDate={day}&settlementPeriod={period}'
    notifications = api(f'/balancing/physical/all?dataset=PN&{query}')
    acceptances = api(f'/balancing/acceptances/all?{query}')
    acceptances.sort(key=lambda a: (a['acceptanceTime'], a['acceptanceNumber']))

    return in_force(notifications + acceptances, now)


@functools.cache
def unit_locations() -> dict[str, dict]:
    """Return {unit id: name, fuel, lat, lon} from the gb-grid reference table."""
    units = {}
    for line in cached('bmu_locations.sql', LOCATIONS).splitlines():
        if not line.startswith("('"):
            continue
        fields = [m[0] or m[1] for m in re.findall(r"'((?:[^']|'')*)'|(NULL|-?[\d.]+)", line)]
        unit, _, bmrs_fuel, reg_fuel, lat, lon, _, name = fields[:8]
        units[unit] = {
            'name': name.replace("''", "'"),
            'fuel': bmrs_fuel if bmrs_fuel != 'NULL' else reg_fuel,
            'lat': None if lat == 'NULL' else float(lat),
            'lon': None if lon == 'NULL' else float(lon),
        }
    return units


@functools.cache
def capacities() -> dict[str, float]:
    """Return {unit id: registered generation capacity in MW}."""
    rows = json.loads(cached('bmunits.json', f'{ELEXON}/reference/bmunits/all'))
    return {r['nationalGridBmUnit']: float(r['generationCapacity'] or 0) for r in rows if r['nationalGridBmUnit']}


def fuelinst(start: dt.datetime, end: dt.datetime) -> list[dict]:
    """Return the five-minute national MW by fuel type published between two times."""
    stamp = '%Y-%m-%dT%H:%MZ'
    return api(f'/datasets/FUELINST?publishDateTimeFrom={start:{stamp}}&publishDateTimeTo={end:{stamp}}')


def fuel_mix(now: dt.datetime) -> dict[str, float]:
    """Return the latest national MW by fuel type. Interconnectors are positive when importing."""
    rows = fuelinst(now - dt.timedelta(minutes=30), now)
    latest = max(r['publishTime'] for r in rows)
    return {r['fuelType']: r['generation'] for r in rows if r['publishTime'] == latest}


def snapshot() -> dict:
    """Return every generating unit with a current plan, plus the national fuel mix."""
    now = dt.datetime.now(dt.timezone.utc)
    levels, locations, capacity = unit_levels(now), unit_locations(), capacities()
    units = []
    for unit, megawatts in levels.items():
        info = locations.get(unit)
        if info and info['fuel'] in GENERATING_FUELS:
            units.append({'unit': unit, 'mw': megawatts, 'capacity': capacity.get(unit, 0), **info})
    return {'time': now, 'units': units, 'mix': fuel_mix(now)}


def main() -> None:
    """Print how the unit-level data compares with the national totals."""
    state = snapshot()
    totals, located, count, running = (defaultdict(float) for _ in range(4))
    for u in state['units']:
        output = max(u['mw'], 0)
        totals[u['fuel']] += output
        count[u['fuel']] += 1
        running[u['fuel']] += u['mw'] > 0.5
        if u['lat'] is not None:
            located[u['fuel']] += output
    print(f"{state['time']:%Y-%m-%d %H:%M} UTC, {len(state['units'])} generating units")
    print(f"{'fuel':9}{'units':>6}{'on':>5}{'unit MW':>9}{'placed':>8}{'national MW':>13}")
    for fuel in sorted(totals, key=totals.get, reverse=True):
        share = located[fuel] / totals[fuel] if totals[fuel] else 1
        national = state['mix'].get(fuel, float('nan'))
        print(f'{fuel:9}{count[fuel]:6.0f}{running[fuel]:5.0f}{totals[fuel]:9.0f}{share:8.0%}{national:13.0f}')
    print('interconnectors (+ import, - export)')
    for code, (name, _, _) in INTERCONNECTORS.items():
        print(f"  {name:26}{state['mix'].get(code, 0):7.0f} MW")


if __name__ == '__main__':
    main()
