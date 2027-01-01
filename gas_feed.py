"""Live gas flows into and out of the British and Irish transmission networks (no keys needed).

Run directly to print a summary: python gas_feed.py

Britain: National Gas instantaneous flows, every two minutes, and storage stock, daily.
Ireland: the hourly figures behind Gas Networks Ireland's own map. That feed is undocumented.
All flows are in million standard cubic metres a day (mscm/d).
"""

import datetime as dt
import json

from grid_feed import fetch

NATIONAL_GAS = 'https://api.nationalgas.com/operationaldata/v1/instantaneousflow/sites'
PUBLICATIONS = 'https://api.nationalgas.com/operationaldata/v1/publications/gasday'
GNI = 'https://www.gasnetworks.ie/api/v1/map'
# National Gas publication ids of each storage site's (stock held, space still free)
STORES = {
    'Humbly Grove': ('PUBOBJ2361', 'PUBOBJ2425'),
    'Hornsea': ('PUBOBJ2362', 'PUBOBJ2426'),
    'Rough': ('PUBOBJ2364', 'PUBOBJ2428'),
    'Hatfield Moor': ('PUBOBJ2365', 'PUBOBJ2429'),
    'Hole House Farm': ('PUBOBJ2366', 'PUBOBJ2430'),
    'Aldbrough': ('PUBOBJ2367', 'PUBOBJ2431'),
    'Holford': ('PUBOBJ2368', 'PUBOBJ2432'),
    'Hill Top': ('PUBOBJ2369', 'PUBOBJ2433'),
    'Stublach': ('PUBOBJ2370', 'PUBOBJ2434'),
}
LNG_STOCK = 'PUBOB1859'
SMOOTHED = 6  # readings averaged, to steady the two-minute jitter


def british() -> dict:
    """Return entry flows by site, exports by name, the flow into storage, and demand outside power stations."""
    body = json.loads(fetch(NATIONAL_GAS))
    groups = {
        group['description']: {
            site['siteName']: sum(r['flowRate'] for r in site['siteGasDetail'][-SMOOTHED:])
            / len(site['siteGasDetail'][-SMOOTHED:])
            for site in group['sites']
        }
        for group in body['instantaneousFlow']
    }
    entry = dict(groups['Supply from entry points'])
    entry['BARROW TERMINAL'] = groups['Supply from terminals']['BARROW TERMINAL']  # not listed as an entry point
    return {
        'time': dt.datetime.fromisoformat(body['publishedTime']),
        'entry': entry,
        'exports': groups['Demand from interconnectors'],
        'injection': groups['Demand by category']['Storage Demand Flow'],
        'other_demand': groups['Demand by category']['LDZ Offtake Flow']
        + groups['Demand by category']['Industrial Demand Flow'],
    }


def publications(ids: list[str]) -> dict[str, dict[str, float]]:
    """Return {publication id: {gas day: value}} for the last ten days."""
    today = dt.datetime.now(dt.timezone.utc).date()
    query = {
        'fromDate': str(today - dt.timedelta(days=10)),
        'toDate': str(today),
        'publicationIds': ids,
        'latestValue': 'Y',
    }
    return {
        item['publicationId']: {day['applicableFor']: float(day['value']) for day in item['publications']}
        for item in json.loads(fetch(PUBLICATIONS, query))
    }


def stocks() -> tuple[dict[str, tuple[float, float]], float]:
    """Return {storage site: (TWh held, TWh of space free)} and the TWh in the LNG terminals' tanks.

    Both are for the latest day published.
    """
    series = publications([LNG_STOCK, *(publication for pair in STORES.values() for publication in pair)])
    sites = {}
    for name, (held, free) in STORES.items():
        day = max(set(series[held]) & set(series[free]))
        sites[name] = (series[held][day] / 1e9, series[free][day] / 1e9)  # published in kWh
    lng = series[LNG_STOCK]
    return sites, lng[max(lng)] / 1000  # published in GWh


def storage() -> dict[str, float]:
    """Return how full each storage site is, from 0 to 1."""
    return {name: min(max(held / (held + free), 0.0), 1.0) for name, (held, free) in stocks()[0].items()}


def irish() -> dict:
    """Return the latest hour's entry flows."""
    body = json.loads(fetch(GNI))
    entry = {}
    for name, point in body['entryPoints'].items():
        kwh = float(point['gasQuantity'].split()[0])
        kwh_per_m3 = float(point['calorificValue'].split()[0]) / 3.6
        entry[name] = kwh * 24 / kwh_per_m3 / 1e6 if kwh else 0.0
    return {'time': dt.datetime.fromtimestamp(body['valid_to'] / 1000, dt.timezone.utc), 'entry': entry}


def main() -> None:
    """Print the current flows."""
    for label, state in (('Great Britain', british()), ('Ireland', irish())):
        print(f"{label} at {state['time']:%H:%M} UTC, mscm/d")
        for name, flow in sorted(state['entry'].items(), key=lambda item: -item[1]):
            print(f'  {name:30}{flow:7.1f}')
        for name, flow in state.get('exports', {}).items():
            print(f'  {name:30}{-flow:7.1f}')
    print('Storage, share full')
    for name, fill in sorted(storage().items(), key=lambda item: -item[1]):
        print(f'  {name:30}{fill:7.0%}')


if __name__ == '__main__':
    main()
