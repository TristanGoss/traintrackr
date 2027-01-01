"""Live state of the all-island (Ireland and Northern Ireland) grid.

Run directly to print a summary: python ie_feed.py

Unit output is SEMO's 15-minute operational schedule (report BM-163): planned, not metered.
EirGrid's dashboard gives metered totals to check it against.
Unit names and locations come from jimboyle/gb-power-flow (MIT licence), downloaded once into cache/.
"""

import datetime as dt
import json
import re
from collections import defaultdict

from grid_feed import cached, fetch, settlement_period

SEMO = 'https://reports.sem-o.com'
EIRGRID = 'https://www.smartgriddashboard.com/api/chart/?region=ALL&chartType=default&dateRange=day'
LOCATIONS = 'https://raw.githubusercontent.com/jimboyle/gb-power-flow/main/data/ie_units.json'
# their fuel names to ours; storage and solar are left out, as they are for Great Britain
FUELS = {'Wind': 'WIND', 'Gas': 'CCGT', 'Oil': 'OCGT', 'Hydro': 'NPSHYD', 'Biomass': 'BIOMASS'}


def schedule(now: dt.datetime) -> dict[str, float]:
    """Return {unit id: scheduled MW} for the quarter hour containing now."""
    listing = json.loads(
        fetch(f'{SEMO}/api/v1/documents/static-reports?DPuG_ID=BM-163&page_size=12&sort_by=PublishTime&order_by=DESC')
    )
    quarter = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    start = f'StartTime="{quarter:%Y-%m-%dT%H:%M:%S}"'
    for item in listing['items']:
        text = fetch(f"{SEMO}/documents/{item['ResourceName']}").decode('utf-8')
        output = {}
        for row in re.findall(r'<PUB_RTCOperationalSchedule ([^>]*)>', text):
            unit = re.search(r'ResourceName="(GU_\d+)"', row)
            if start in row and unit:
                output[unit[1]] = float(re.search(r'ScheduledQuantity="([^"]+)"', row)[1])
        if output:
            return output
    raise RuntimeError(f'no recent schedule covers {quarter:%H:%M} UTC')


def units(now: dt.datetime) -> tuple[list[dict], float]:
    """Return located generating units, and the MW scheduled on units with no known location."""
    locations = json.loads(cached('ie_units.json', LOCATIONS))
    found, unplaced = [], 0.0
    for unit, megawatts in schedule(now).items():
        name, fuel, lat, lon = locations.get(unit, [unit, None, None, None])
        if lat is None or fuel not in FUELS:
            unplaced += max(megawatts, 0) if fuel in FUELS or fuel is None else 0
            continue
        found.append(
            {'unit': unit, 'name': name, 'fuel': FUELS[fuel], 'mw': megawatts, 'capacity': 1, 'lat': lat, 'lon': lon}
        )
    return found, unplaced


def metered(now: dt.datetime) -> dict[str, float]:
    """Return EirGrid's latest all-island totals in MW."""
    day = f'{settlement_period(now)[0]:%d-%b-%Y}'  # Irish clock time matches British
    totals = {}
    for area in ('generationactual', 'windactual', 'interconnection'):
        rows = json.loads(fetch(f'{EIRGRID}&dateFrom={day}&dateTo={day}&areas={area}'))['Rows']
        for row in rows:
            if row['Value'] is not None:
                totals[row['FieldName']] = row['Value']  # rows are in time order, so the last wins
    return totals


def main() -> None:
    """Print how the unit schedule compares with EirGrid's metered totals."""
    now = dt.datetime.now(dt.timezone.utc)
    found, unplaced = units(now)
    by_fuel = defaultdict(float)
    for u in found:
        by_fuel[u['fuel']] += max(u['mw'], 0)
    print(f'{now:%Y-%m-%d %H:%M} UTC, {len(found)} located units, {sum(u["mw"] > 0.5 for u in found)} on')
    for fuel, megawatts in sorted(by_fuel.items(), key=lambda item: -item[1]):
        print(f'  {fuel:8}{megawatts:7.0f} MW')
    print(f'  located total {sum(by_fuel.values()):.0f} MW, unlocated {unplaced:.0f} MW')
    print('EirGrid metered:', {k: v for k, v in metered(now).items()})


if __name__ == '__main__':
    main()
