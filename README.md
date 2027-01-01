# traintrackr

Driving a [Traintrackr UK and Ireland colour map (large)](https://www.traintrackr.co.uk/product/uk-map4) over the local network: 768 RGB LEDs on a 36 x 54 grid. This records how its LEDs are numbered.

## Sending a frame

Enable LAN access in the board's settings, then send one HTTP GET:

```
http://<board-ip>/send-data?data=pixels-v5,f800,0,7e0
```

Each value after `pixels-v5` is an RGB565 colour in hex, one per LED in index order, and `0` is off. A short frame changes only the LEDs it covers. The protocol is documented in [rjmunro/traintrackr](https://github.com/rjmunro/traintrackr/blob/main/traintrackr-LAN-Guide.md).

On firmware 3.1.25 the board replied `Data received` to frames of up to 2000 values. If server polling is left enabled, live weather updates should overwrite your frame, so the example resends it every few seconds.

## LED numbering

The board behaves as 32 strings of 24 LEDs. A frame lists the first LED of every string, then the second of every string, and so on, so consecutive indices are not neighbours.

Count the LEDs column by column from west to east, going south to north within each column, starting at `n = 0`. Gaps in a column are skipped. Then:

```
index = 32 * (n % 24) + n // 24
```

In reverse, LED `index` is number `24 * (index % 32) + index // 32` in that count.

[uk_map_leds.csv](uk_map_leds.csv) applies this to every LED. `col_from_west` runs from 0 to 35 and `row_from_north` from 0 to 53.

## Update rate

Measured on firmware 3.1.25 over home Wi-Fi.

Sent back to back, one new connection per frame, the board acknowledged about 7 frames/s. Median request time over 60 requests was about 120 ms whether the frame held 1 LED or 768, so sending fewer LEDs does not help.

The delay is in reaching the board: pings to it averaged about 50 ms, against 2 ms to the router. Wi-Fi power saving on the board is the likely cause, but that is unconfirmed.

At 5 frames/s, `count.py` counted from 1 to 100 with every number visibly shown. The rhythm is not exact: gaps between acknowledgements ranged from 100 to 310 ms around a 204 ms median. It opens each frame's connection before it is needed, so only the data crosses on the tick.

```bash
python count.py <board-ip>   # needs numpy
```

## Planned service

The aim is one service that cycles between five displays. It has not been started.

| Display | Drawn by | State |
|---|---|---|
| Clock | `clock.py` | works |
| Power grid | `show_grid.py` | works, one snapshot |
| Gas network | `show_gas.py` | works, one snapshot |
| Mixed precipitation map | the board's own Traintrackr map | built in |
| Sun map | the board's own Traintrackr map | built in |

Still to find out: whether the LAN interface can choose between the board's own maps.

Other ideas are recorded in [IDEAS.md](IDEAS.md).

## Clock

Modelled on the Casio F-91W: day of the week with the date under it (over Scotland) and 24-hour `HH:MM` (over southern England). The time is white, the brightest; the day is blue, the date orange, and the green colon flashes once a second. It uses the host computer's local time.

```bash
python clock.py <board-ip> [seconds]   # default: until stopped
```

The positions are fixed by where the digits fit: only one patch of the board is wide enough for `HH:MM` on a line.

### How long if cut off?

Over Ireland the clock shows how long Great Britain could carry on with no electricity interconnectors, no gas from abroad and no exports, alternating with what would run short first. It is in days, or hours below two days, and is recalculated every 5 minutes. `python autonomy.py` prints the working.

| Shows | Runs short first |
|---|---|
| `GAS`, orange | gas in store, or how fast it can be withdrawn |
| `GEN`, red | power stations |
| `LDN`, magenta | plant in London and the South East plus transmission into it |
| `NET`, magenta | the same, elsewhere |

The assumption is that everything carries on as now, indefinitely and with nothing rationed. The wind stays at its current level. Demand and sun rise and fall each day as they did over the last 24 hours, so that an evening peak the system could not meet counts even if it is quiet now. The figure therefore responds to the wind within minutes, and falls sharply when it drops.

It is a toy model. The grid is four zones in a chain, joined by NESO's day-ahead transfer limits. The regional shares of demand, the efficiency of gas plant (48%) and the share of St Fergus gas that is Norwegian are assumptions. Gas held in the pipes is ignored, nuclear and biomass never run out of fuel, and pumped storage never runs dry. Storage withdrawal rates are from the [2026 National Risk Assessment on Security of Gas Supply](https://assets.publishing.service.gov.uk/media/6adb6893d798ae11e9bc5c6e/National_Risk_Assessment_on_Security_of_Gas_Supply_2026.pdf). The model uses the same feeds as the power and gas maps, plus NESO's constraint limits and demand data.

## Live power grid

A snapshot of the British and Irish grids on the map. It needs only the standard library, and no API keys.

```bash
python show_grid.py <board-ip> [seconds]   # default 300
python grid_feed.py                        # Great Britain summary
python ie_feed.py                          # Ireland and Northern Ireland summary
```

**Generating sites** are coloured by main fuel: green wind, orange gas and oil, magenta nuclear, yellow biomass, blue hydro, cyan pumped storage. Bright is generating, dim is 1 MW or less. Batteries and solar are left out.

**Flows** share one scale, so more power means more frequent pulses, from every 9.6 s below 300 MW to every 1.2 s at 6 GW. Comets show the estimated flow along two north to south routes in Britain. Each end of an undersea link fades to red if power is leaving that shore and to white if arriving.

| Data | Source | What it is |
|---|---|---|
| British unit output | Elexon PN and BOALF | declared plan plus grid instructions, not metered |
| British fuel mix and links | Elexon FUELINST | metered, every 5 minutes |
| Irish unit output | SEMO report BM-163 | 15-minute schedule, not metered |
| Irish totals (summary only) | EirGrid Smart Grid Dashboard | metered |
| British unit locations | [chrsphr/gb-grid](https://github.com/chrsphr/gb-grid) (MIT) | downloaded into `cache/` |
| Irish unit locations | [jimboyle/gb-power-flow](https://github.com/jimboyle/gb-power-flow) (MIT) | downloaded into `cache/` |

Contains BMRS data (c) Elexon Limited.

### Limits

- **Internal flows are estimates.** No feed used here measures them. The flow across a line is the generation plus imports north of it, minus the demand north of it, and the regional share of demand is an assumption based roughly on population (`gb_flows.py`). On the evening of 31 December 2026 the Scotland to England figure was within 10 MW of NESO's day-ahead forecast for one half hour. That closeness was partly chance, and no other boundary has been checked.
- The two routes are drawn with the same flow. Nothing splits it between them.
- One LED covers about 20 km, and offshore wind farms are drawn on the nearest coast.
- Some sites have no known location and are not drawn, mostly in Ireland and small British hydro.
- It is one snapshot. Nothing refreshes it yet.

`effects.py` holds the pulses, comets and fades that the power and gas maps share. `geo.py` maps latitude and longitude to LEDs. `georef.py` derives its constants from coastlines (needs numpy, scipy and Pillow).

## Live gas network

A snapshot of where Britain's and Ireland's gas comes from and what is in store. It needs only the standard library, and no API keys.

```bash
python show_gas.py <board-ip> [seconds]    # default 300
python gas_feed.py                         # flows and storage summary
```

**Entry sites** are orange for pipeline terminals and cyan for LNG, bright if gas is entering. **Storage** is magenta, brighter the fuller. Gas arriving from abroad fades its entry to white and gas leaving fades it to red, as on the power map. Comets run along the trunk routes, more often for more gas; routes carrying less than 7.5 million cubic metres a day show nothing.

| Data | Source | What it is |
|---|---|---|
| British entry and export flows | [National Gas](https://data.nationalgas.com/apis/rest-apis) instantaneous flows | measured, every 2 minutes |
| British storage stock and space | National Gas publications | daily |
| Irish entry flows | the feed behind [Gas Networks Ireland's](https://www.gasnetworks.ie/about/data-transparency) map | hourly, undocumented, may change without notice |

### Limits

- **Route flows are estimates and unchecked.** The trunk network in `show_gas.py` is a hand-drawn simplification, solved like a resistor circuit, with demand spread roughly by population. Compressors and the gas stored in the pipes are ignored.
- Northern Ireland is not drawn, for want of a figure.
- Where several sites are close, each storage site is moved to a neighbouring LED of its own.
- It is one snapshot. Nothing refreshes it yet.

## How this was established

Indices were lit in blocks of 32 using six cycling colours, with the first LED of each block in white, and the board was photographed. LED positions and colours were extracted from the photo. 737 of the 744 non-white LEDs matched the rule, and the other 7 were low-confidence colour readings. Horizontal stripes drawn through the resulting map then appeared as clean bands on the board, which also confirms the order of the strings.

## Example

`stripes.py` draws horizontal rainbow stripes for five minutes (standard library only):

```bash
python stripes.py <board-ip>
```
