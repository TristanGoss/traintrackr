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

## Display modes

Candidates for a future service. Each is a separate script today.

| Mode | Script | State |
|---|---|---|
| Power grid | `show_grid.py` | works, one snapshot |
| Clock | `clock.py` | works |
| Aircraft time lapse | `flights.py` | parked, not interesting enough |

## Clock

Modelled on the Casio F-91W: day of the week with the date under it (over Scotland) and 24-hour `HH:MM` (over southern England). The time is white, the brightest; the day is blue, the date orange, and the green colon flashes once a second. It uses the host computer's local time.

```bash
python clock.py <board-ip> [seconds]   # default: until stopped
```

The positions are fixed by where the digits fit: only one patch of the board is wide enough for `HH:MM` on a line.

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

`geo.py` maps latitude and longitude to LEDs. `georef.py` derives its constants from coastlines (needs numpy, scipy and Pillow).

## Aircraft time lapse (parked)

`flights.py` replays one day of aircraft over the British Isles in four minutes, at 360 times real speed. It needs numpy.

```bash
python flights.py extract <day.tar.aa> <day.tar.ab> cache/flights.npz
python flights.py replay <board-ip> cache/flights.npz [loops]
```

The archives are [adsb.lol's daily releases](https://github.com/adsblol/globe_history_2026/releases) (ODbL 1.0). A day is about 3.6 GB, and cutting it down to the British Isles took around ten minutes on one core, leaving 38 MB.

Tried with 8 December 2026 and set aside: there is a little structure, but mostly it shows that the sky over the south is busy in the daytime. In real time an airliner would move only one LED every 90 seconds or so.

## How this was established

Indices were lit in blocks of 32 using six cycling colours, with the first LED of each block in white, and the board was photographed. LED positions and colours were extracted from the photo. 737 of the 744 non-white LEDs matched the rule, and the other 7 were low-confidence colour readings. Horizontal stripes drawn through the resulting map then appeared as clean bands on the board, which also confirms the order of the strings.

## Example

`stripes.py` draws horizontal rainbow stripes for five minutes (standard library only):

```bash
python stripes.py <board-ip>
```
