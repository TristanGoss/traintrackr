"""How long could Great Britain carry on if it were cut off?

Run directly to print the working: python autonomy.py

No electricity interconnectors, no gas pipelines from abroad, no LNG cargoes and no exports. The
wind stays as it is now, and the daily rise and fall of demand and sun is that of the last 24 hours,
repeated indefinitely. Gas plant fills the gap, and gas comes from British fields, storage and the
LNG tanks. The answer is the time until the first half-hour that cannot be met, with what ran short:

    GAS  the stores can no longer supply fast enough
    GEN  not enough power stations, anywhere
    LDN  London and the South East: not enough local plant plus transmission into it
    NET  the same, elsewhere

This is a toy model. The demand shares by region, gas plant efficiency and the four-zone grid are
assumptions. Nothing is rationed, and nuclear and biomass never run out of fuel.
"""

import datetime as dt
import functools
import itertools
import json
import time
import urllib.parse
from collections import defaultdict
from collections.abc import Callable

import gas_feed
import grid_feed as grid
from gb_flows import north_of_border

NESO = 'https://api.neso.energy/api/3/action/'
LIMITS = '38a18ec1-9e40-465d-93fb-301e80fd1352'  # day-ahead constraint flows and limits
DEMAND = '177f6fa4-ae49-4182-81ea-0c6b35f26ca6'  # demand data update, for the small solar, a day late
EMBEDDED = 'db6c038f-98af-4570-ab60-24d71ebd0ae5'  # forecast of the small wind and solar, from now on

ZONES = ('Scotland', 'North', 'South', 'South East')  # in a chain, north to south
BOUNDARIES = ('SCOTEX', 'FLOWSTH', 'SEIMPPR23')  # NESO's names for the limits between them
DEMAND_SHARE = {'Scotland': 0.09, 'North': 0.43, 'South': 0.23, 'South East': 0.25}
SOLAR_SHARE = {'Scotland': 0.02, 'North': 0.23, 'South': 0.50, 'South East': 0.25}
EFFICIENCY = 0.48  # electricity out per unit of gas in
GWH_PER_MCM = 10.95
NORWEGIAN_AT_ST_FERGUS = 4  # mscm/d, which would be lost; from 2025 imports
BRITISH_TERMINALS = ('ST FERGUS', 'TEESSIDE', 'BACTON PERENCO', 'BACTON SEAL', 'BACTON SHELL', 'EASINGTON DIMLINGTON',
                     'THEDDLETHORPE', 'BARROW')
# greatest withdrawal, mscm/d (DESNZ National Risk Assessment 2026; Hole House Farm is not listed there)
WITHDRAWAL = {'Aldbrough': 29.9, 'Hornsea': 6.4, 'Hatfield Moor': 1.8, 'Humbly Grove': 7.2, 'Holford': 21.9,
              'Hill Top': 13.3, 'Stublach': 27.3, 'Rough': 8.0, 'Hole House Farm': 2.0}
LNG_SEND_OUT = 155  # mscm/d, the three terminals' annual capacity spread over days
HORIZON = 48 * 365  # half-hours; beyond a year, call it indefinite
NO_LIMIT = 10000  # MW: appears to mark a half-hour for which NESO set no limit on a boundary


def hourly(function: Callable) -> Callable:
    """Call `function` at most once an hour, and otherwise repeat its last answer."""
    kept = {}

    @functools.wraps(function)
    def wrapper() -> object:
        if not kept or time.monotonic() - kept['at'] > 3600:
            kept.update(value=function(), at=time.monotonic())
        return kept['value']

    return wrapper


def zone_of(lat: float, lon: float) -> str:
    """Return the zone containing a point."""
    if north_of_border(lat, lon):
        return 'Scotland'
    if lat >= 52.3:  # Sizewell, at 52.2, feeds the south
        return 'North'
    return 'South East' if lat < 52.0 and lon > -0.7 else 'South'


def available_plant() -> dict:
    """Return {fuel group: {zone: MW declared available now}}."""
    now = dt.datetime.now(dt.timezone.utc)
    day, period = grid.settlement_period(now)
    declared = grid.api(f'/balancing/physical/all?dataset=MELS&settlementDate={day}&settlementPeriod={period}')
    declared.sort(key=lambda r: (r.get('notificationTime') or '', r.get('notificationSequence') or 0))
    places = grid.unit_locations()
    groups = {'CCGT': 'gas', 'OCGT': 'gas', 'BIOMASS': 'biomass', 'NUCLEAR': 'nuclear', 'NPSHYD': 'hydro',
              'PS': 'pumped'}
    plant = defaultdict(lambda: defaultdict(float))
    for unit, megawatts in grid.in_force(declared, now).items():
        info = places.get(unit)
        if info and info['fuel'] in groups and info['lat'] is not None:
            plant[groups[info['fuel']]][zone_of(info['lat'], info['lon'])] += max(megawatts, 0)
    return plant


@hourly
def wind_shares() -> dict[str, float]:
    """Return the share of the metered wind now coming from each zone."""
    places = grid.unit_locations()
    wind = defaultdict(float)
    for unit, megawatts in grid.unit_levels(dt.datetime.now(dt.timezone.utc)).items():
        info = places.get(unit)
        if info and info['fuel'] == 'WIND' and info['lat'] is not None:
            wind[zone_of(info['lat'], info['lon'])] += max(megawatts, 0)
    total = sum(wind.values())
    return {zone: wind[zone] / total for zone in ZONES}


def neso(resource: str, **query) -> list[dict]:
    """Return records from a NESO dataset, newest first unless `sort` says otherwise."""
    query = urllib.parse.urlencode({'resource_id': resource, 'sort': '_id desc', **query})
    return json.loads(grid.fetch(f'{NESO}datastore_search?{query}'))['result']['records']


def small_wind_now(now: dt.datetime) -> float:
    """Return the forecast MW, for the present, of the wind farms too small to be metered nationally."""
    rows = neso(EMBEDDED, limit=100, sort='_id asc')

    def distance(row: dict) -> float:
        when = dt.datetime.fromisoformat(f"{row['DATE_GMT'][:10]}T{row['TIME_GMT']}+00:00")
        return abs((when - now).total_seconds())

    return min(rows, key=distance)['EMBEDDED_WIND_FORECAST']


@hourly
def solar_by_period() -> dict[int, float]:
    """Return {settlement period: MW of small solar} for the latest full day published."""
    actual = neso(DEMAND, filters=json.dumps({'FORECAST_ACTUAL_INDICATOR': 'A'}), limit=48)
    return {r['SETTLEMENT_PERIOD']: r['EMBEDDED_SOLAR_GENERATION'] for r in actual}


def day_ahead() -> list[dict]:
    """Return {'demand', 'wind', 'solar'} in MW for each of the next 48 half-hours.

    Demand and sun take their daily shape from the last 24 hours. Wind has no daily shape, so it
    is held where it is now, and the figure responds as soon as the wind changes.
    """
    now = dt.datetime.now(dt.timezone.utc)
    end = now.replace(minute=30 * (now.minute // 30), second=0, microsecond=0)
    start = end - dt.timedelta(hours=24)
    rows = grid.fuelinst(start, end)
    readings = defaultdict(lambda: defaultdict(list))
    for r in rows:
        slot = int((grid.parse_time(r['startTime']) - start) / dt.timedelta(minutes=30))
        if 0 <= slot < 48:
            readings[slot][r['fuelType']].append(r['generation'])

    sunshine = solar_by_period()
    metered_now = [r for r in rows if r['fuelType'] == 'WIND']
    metered_now = [r['generation'] for r in sorted(metered_now, key=lambda r: r['startTime'])[-6:]]
    metered_now = sum(metered_now) / len(metered_now)
    # the small farms follow the large ones, so their present ratio stands in for the past day's
    small_ratio = small_wind_now(now) / metered_now if metered_now else 0
    wind_now = metered_now * (1 + small_ratio)

    day = []
    for slot in range(48):
        mean = {fuel: sum(v) / len(v) for fuel, v in readings[slot].items()} or None
        if mean is None:  # a gap in the feed: repeat the half-hour before
            day.append(day[-1])
            continue
        _, period = grid.settlement_period(start + dt.timedelta(minutes=30 * slot + 1))
        solar = sunshine.get(period, 0)
        # imports count as positive and exports as negative
        demand = sum(mean.values()) + mean.get('WIND', 0) * small_ratio + solar
        day.append({'demand': demand, 'wind': wind_now, 'solar': solar})
    return day


@hourly
def transfer_limits() -> list[float]:
    """Return the typical current limit, MW, on each boundary."""
    # 800 rows is several days of these three
    rows = neso(LIMITS, limit=800, filters=json.dumps({'Constraint Group': list(BOUNDARIES)}))
    limits = []
    for name in BOUNDARIES:
        values = sorted(float(r['Limit_MW']) for r in rows if r['Constraint Group'] == name and r['Limit_MW'])
        values = [v for v in values if v != NO_LIMIT] or values
        limits.append(values[len(values) // 2])
    return limits


def worst_shortfall(need: dict, limits: list[float]) -> tuple[float, tuple]:
    """Return the most that some group of zones is short, and that group.

    `need` is demand less local supply. On a chain this is the whole max-flow problem: a group
    can be helped only by what crosses its edges.
    """
    worst, group = 0.0, ()
    for size in range(1, len(ZONES) + 1):
        for zones in itertools.combinations(ZONES, size):
            crossing = sum(
                limit for limit, a, b in zip(limits, ZONES, ZONES[1:]) if (a in zones) != (b in zones)
            )
            short = sum(need[z] for z in zones) - crossing
            if short > worst + 1e-6 or (short > worst - 1e-6 and short > 0 and len(zones) > len(group)):
                worst, group = short, zones
    return worst, group


def dispatch(half_hour: dict, plant: dict, wind_share: dict, limits: list[float]) -> tuple[float, str | None]:
    """Return the MW of gas-fired power needed, and what is short if demand cannot be met."""
    must_run = {
        z: half_hour['demand'] * DEMAND_SHARE[z]
        - half_hour['wind'] * wind_share[z]
        - half_hour['solar'] * SOLAR_SHARE[z]
        - plant['nuclear'][z]
        - plant['hydro'][z]
        for z in ZONES
    }
    flexible = {z: plant['gas'][z] + plant['biomass'][z] + plant['pumped'][z] for z in ZONES}
    short, group = worst_shortfall({z: must_run[z] - flexible[z] for z in ZONES}, limits)
    failure = None
    if short > 0:
        failure = 'GEN' if len(group) >= 3 else 'LDN' if 'South East' in group else 'NET'
    # the least that must be burnt or released, wherever the wind has got stuck
    required, _ = worst_shortfall(must_run, limits)
    return max(required - sum(plant['biomass'].values()), 0), failure


@hourly
def gas_stores() -> dict[str, list[float]]:
    """Return {store: [TWh held, greatest withdrawal in mscm/d]}."""
    sites, lng = gas_feed.stocks()
    stores = {name: [held, WITHDRAWAL[name]] for name, (held, _) in sites.items()}
    stores['LNG tanks'] = [lng, LNG_SEND_OUT]
    return stores


def gas_supply() -> tuple[float, float, dict]:
    """Return British production and non-power demand in mscm/d, and {store: [TWh, mscm/d]}."""
    state = gas_feed.british()
    production = sum(flow for site, flow in state['entry'].items() if site.startswith(BRITISH_TERMINALS))
    return production - NORWEGIAN_AT_ST_FERGUS, state['other_demand'], gas_stores()


def draw_down(stores: dict, wanted: float) -> bool:
    """Take `wanted` TWh from the stores for one half-hour, or return False if they cannot give it.

    Each gives in proportion to what it holds, so that they run down together, unless its
    withdrawal rate stops it, when the others make up the difference.
    """
    most = {name: min(held, rate * GWH_PER_MCM / 1000 / 48) for name, (held, rate) in stores.items()}
    if sum(most.values()) < wanted - 1e-9:
        return False
    open_stores = set(stores)
    while wanted > 1e-9:
        held = sum(stores[name][0] for name in open_stores)
        share = {name: wanted * stores[name][0] / held for name in open_stores}
        capped = {name for name in open_stores if share[name] > most[name]}
        for name in capped or open_stores:
            taken = most[name] if capped else share[name]
            stores[name][0] -= taken
            wanted -= taken
        open_stores -= capped or open_stores
    return True


def simulate(day: list, plant: dict, wind_share: dict, limits: list, gas: tuple) -> tuple[float, str | None]:
    """Step forward in half-hours until something runs short. Return hours survived and what did."""
    production, other_demand, stores = gas
    stores = {name: list(store) for name, store in stores.items()}
    outcomes = [dispatch(h, plant, wind_share, limits) for h in day]
    for step in range(HORIZON):
        gas_mw, failure = outcomes[step % len(outcomes)]
        if failure:
            return step / 2, failure
        burnt = gas_mw / EFFICIENCY * 24 / 1000 / GWH_PER_MCM  # mscm/d
        wanted = (other_demand + burnt - production) * GWH_PER_MCM / 1000 / 48  # TWh this half-hour
        if wanted <= 0:
            continue
        if not draw_down(stores, wanted):
            return step / 2, 'GAS'
    return HORIZON / 2, None


def current() -> dict:
    """Fetch everything and run the model."""
    plant, wind_share = available_plant(), wind_shares()
    day, limits, gas = day_ahead(), transfer_limits(), gas_supply()
    hours, limit = simulate(day, plant, wind_share, limits, gas)
    return {'hours': hours, 'limit': limit, 'day': day, 'plant': plant, 'wind_share': wind_share,
            'limits': limits, 'gas': gas}


def main() -> None:
    """Print the working."""
    result = current()
    day, plant, (production, other, stores) = result['day'], result['plant'], result['gas']
    print('demand GW  %.1f to %.1f' % (min(h['demand'] for h in day) / 1000, max(h['demand'] for h in day) / 1000))
    print('wind GW    %.1f, held' % (day[0]['wind'] / 1000))
    print('available GW by zone    ' + ''.join(f'{z:>12}' for z in ZONES))
    for group, zones in plant.items():
        print(f'  {group:22}' + ''.join(f'{zones[z] / 1000:12.1f}' for z in ZONES))
    print('  wind share            ' + ''.join(f'{result["wind_share"][z]:12.0%}' for z in ZONES))
    print('transfer limits GW      ', [round(x / 1000, 1) for x in result['limits']])
    burnt = [dispatch(h, plant, result['wind_share'], result['limits'])[0] for h in day]
    print(f'gas: {production:.0f} produced, {other:.0f} used outside power stations, '
          f'{sum(burnt) / 48 / EFFICIENCY * 24 / 1000 / GWH_PER_MCM:.0f} for power, mscm/d')
    print(f'stores: {sum(s[0] for s in stores.values()):.1f} TWh')
    spare = min(
        result['limits'][-1]
        - (h['demand'] * DEMAND_SHARE['South East'] - h['wind'] * result['wind_share']['South East']
           - h['solar'] * SOLAR_SHARE['South East'] - plant['gas']['South East'])
        for h in day
    )
    print(f'spare transmission into London and the South East at its worst: {spare / 1000:.1f} GW')
    hours = result['hours']
    print(f'=> {hours:.0f} hours ({hours / 24:.1f} days), limited by {result["limit"]}')


if __name__ == '__main__':
    main()
