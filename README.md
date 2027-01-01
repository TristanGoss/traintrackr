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

The legends below cover the three displays drawn by this code. The precipitation and sun maps are Traintrackr's own, and their colours are not documented here.

Still to find out: whether the LAN interface can choose between the board's own maps.

Other ideas are recorded in [IDEAS.md](IDEAS.md).

## Clock

Modelled on the Casio F-91W. It uses the host computer's local time.

| Where | Shows | Colour |
|---|---|---|
| Southern England | 24-hour `HH:MM` | white, the brightest thing on the board |
| Southern England | the colon, lit for the first half of each second | green |
| Scotland, upper | day of the week: `MO` `TU` `WE` `TH` `FR` `SA` `SU` | cyan |
| Scotland, lower | day of the month | orange |
| Ireland | how long Britain would last if cut off | the colour of what runs short first (below) |

```bash
python clock.py <board-ip> [seconds]   # default: until stopped
```

The positions are fixed by where the digits fit: only one patch of the board is wide enough for `HH:MM` on a line.

### How long if cut off?

Over Ireland the clock shows how long Great Britain could carry on with no electricity interconnectors, no gas from abroad and no exports. It is recalculated every 5 minutes, and `python autonomy.py` prints the working.

The figure shows for four seconds, then the name of what would run short first for two, both in that cause's colour. `17D` is 17 days. Below two days it counts hours, as in `30H`. It is rounded down and stops at `99D`.

| Colour and name | What runs short first |
|---|---|
| orange `GAS` | gas in store, or how fast it can be withdrawn |
| red `GEN` | power stations |
| magenta `LDN` | plant in London and the South East plus transmission into it |
| magenta `NET` | the same, elsewhere |
| green `99D`, no name | nothing within a year |
| blank | not yet calculated, or no successful calculation for six hours |

The assumption is that everything carries on as now, indefinitely and with nothing rationed. The wind stays at its current level. Demand and sun rise and fall each day as they did over the last 24 hours, so that an evening peak the system could not meet counts even if it is quiet now. The figure therefore responds to the wind within minutes, and falls sharply when it drops.

It is a toy model. The grid is four zones in a chain, joined by NESO's day-ahead transfer limits. The regional shares of demand, the efficiency of gas plant (48%) and the share of St Fergus gas that is Norwegian are assumptions. Gas held in the pipes is ignored, nuclear and biomass never run out of fuel, and pumped storage never runs dry. Batteries are not counted, nor is anything but electricity and gas: road fuel, water and food are ignored. The figure is for Great Britain alone, although it is drawn over Ireland. Storage withdrawal rates are from the [2026 National Risk Assessment on Security of Gas Supply](https://assets.publishing.service.gov.uk/media/6adb6893d798ae11e9bc5c6e/National_Risk_Assessment_on_Security_of_Gas_Supply_2026.pdf). The model uses the same feeds as the power and gas maps, plus NESO's constraint limits and demand data.

## Reading flows on the power and gas maps

The two maps move in the same way.

**A fade** is one LED swelling from its own colour (or from dark) to another and back. **White means arriving** from abroad and **red means leaving**. Where imports and exports share an LED, it shows the net.

**A comet** is a white head with a fading tail, running along a route in the direction of the flow. All comets move at the same speed, 2.5 LEDs a second. A bigger flow has more of them, closer together.

The size of a flow sets how often an LED pulses, whether from a fade or a passing comet. It goes in steps:

| One pulse every | Power | Gas, million m³/day | Between comets |
|---|---|---|---|
| 1.2 s | 6 GW or more | 150 or more | 3 LEDs |
| 1.6 s | 3 to 6 GW | 75 to 150 | 4 LEDs |
| 2.4 s | 1.5 to 3 GW | 37.5 to 75 | 6 LEDs |
| 3.2 s | 750 MW to 1.5 GW | 18.75 to 37.5 | 8 LEDs |
| 4.8 s | 300 to 750 MW | 7.5 to 18.75 | 12 LEDs |
| 9.6 s (fades only) | under 300 MW | under 7.5 | no comets |

## Live power grid

A snapshot of the British and Irish grids on the map. It needs only the standard library, and no API keys.

```bash
python show_grid.py <board-ip> [seconds]   # default 300
python grid_feed.py                        # Great Britain summary
python ie_feed.py                          # Ireland and Northern Ireland summary
```

| LED | Meaning |
|---|---|
| green | wind |
| orange | gas or oil |
| magenta | nuclear |
| yellow | biomass |
| blue | hydro |
| cyan | pumped storage |
| fading to white and back | an undersea link bringing power ashore here |
| fading to red and back | an undersea link taking power away from here |
| white comet | estimated flow inside Great Britain |
| dark | nothing drawn here |

**Brightness** of a generating site has two levels and does not show how much it is producing. Bright means more than 1 MW. Dim, between an eighth and a quarter as strong, means 1 MW or less, which for pumped storage includes when it is pumping.

**An LED covers about 20 km**, so it may hold several units. A bright one takes the colour of the fuel producing most there. A dim one takes the colour of the fuel with the most capacity (in Ireland, the most units).

**Undersea links** to France, the Netherlands and Belgium come ashore on the south and south-east coasts, Norway's in north-east England and Denmark's in Lincolnshire. Only their British ends are on the board. The three links to Ireland have both ends, so one fades white while the other fades red. A link carrying 10 MW or less is still. Where a link or a comet crosses a generating site, the LED fades from the generator's colour and back.

**Comets** run only in Britain, along two north to south routes, and only where the flow is at least 300 MW.

| Data | Source | What it is |
|---|---|---|
| British unit output | Elexon PN and BOALF | declared plan plus grid instructions, not metered |
| British fuel mix and links | Elexon FUELINST | metered, every 5 minutes |
| Irish unit output | SEMO report BM-163 | 15-minute schedule, not metered |
| Irish totals (summary only) | EirGrid Smart Grid Dashboard | metered |
| British unit locations | [chrsphr/gb-grid](https://github.com/chrsphr/gb-grid) (MIT) | downloaded into `cache/` |
| Irish unit locations | [jimboyle/gb-power-flow](https://github.com/jimboyle/gb-power-flow) (MIT) | downloaded into `cache/` |

Contains BMRS data (c) Elexon Limited.

### What it does not show

Figures are as checked on 1 January 2027.

- **Solar**, in either country. Nearly all British solar is connected to local networks, where no live output is published for each site; only estimates exist. NESO puts its capacity at 25 GW.
- **Small wind farms** on local networks, 5.9 GW of capacity in Britain, and other small generators there.
- **Batteries.**
- **Demand.** Nothing shows where the power is used.
- **Most of the grid.** There are two north to south routes in Britain, which stand for many lines including the subsea cable down the west coast. Nothing runs east to west, and no flows are drawn inside Ireland or Northern Ireland.
- **Sites with no known location**, about 0.2 GW of output in Britain and 0.1 GW in Ireland when checked.

### Limits

- **Internal flows are estimates.** No feed used here measures them. The flow across a line is the generation plus imports north of it, minus the demand north of it, and the regional share of demand is an assumption based roughly on population (`gb_flows.py`). On the evening of 31 December 2026 the Scotland to England figure was within 10 MW of NESO's day-ahead forecast for one half hour. That closeness was partly chance, and no other boundary has been checked.
- **Unseen generation skews them.** Solar and small wind farms appear to the estimate as lower demand, spread by population. On a sunny day, with most solar in the south, the flow south is probably overstated.
- The two routes are drawn with the same flow. Nothing splits it between them.
- One LED covers about 20 km, and offshore wind farms are drawn on the nearest coast.
- It is one snapshot. Nothing refreshes it yet.

`effects.py` holds the pulses, comets and fades that the power and gas maps share. `geo.py` maps latitude and longitude to LEDs. `georef.py` derives its constants from coastlines (needs numpy, scipy and Pillow).

## Live gas network

A snapshot of where Britain's and Ireland's gas comes from and what is in store. It needs only the standard library, and no API keys.

```bash
python show_gas.py <board-ip> [seconds]    # default 300
python gas_feed.py                         # flows and storage summary
```

| LED | Meaning |
|---|---|
| orange | pipeline entry point: St Fergus, Teesside, Easington, Theddlethorpe, Bacton and Barrow; in Ireland Bellanaboy, Inch and the landing from Scotland north of Dublin |
| cyan | liquefied natural gas (LNG) terminal: Isle of Grain and Milford Haven |
| magenta | storage site |
| fading to white and back | gas arriving from abroad: Norway at Easington, the continent at Bacton, LNG terminals, and Ireland's landing |
| fading to red and back | gas being exported: from Bacton to the continent, and from south-west Scotland to Ireland, Northern Ireland and the Isle of Man |
| white comet | estimated flow along a trunk pipe |
| dark | nothing drawn here |

**Brightness of an entry point** has two levels: bright if more than 0.05 million m³/day is entering, dim if not.

**Brightness of a storage site** shows how full it is, from a faint purple when empty to full magenta when full. It is never off. The steps are shaped so that they look roughly even to the eye.

**Comets** run only on routes carrying at least 7.5 million m³/day, and do not cross entry or storage LEDs. Where two routes share an LED, the larger flow shows.

| Data | Source | What it is |
|---|---|---|
| British entry and export flows | [National Gas](https://data.nationalgas.com/apis/rest-apis) instantaneous flows | measured, every 2 minutes |
| British storage stock and space | National Gas publications | daily |
| Irish entry flows | the feed behind [Gas Networks Ireland's](https://www.gasnetworks.ie/about/data-transparency) map | hourly, undocumented, may change without notice |

### What it does not show

- **Who is using the gas.** Homes, industry and power stations are not drawn.
- **Whether a store is filling or emptying.** Its LED shows only the stock, which updates daily. Gas going in or out is counted in the route estimates, so the comets reflect its effect, but they do not show which store it is.
- **LNG held in the terminals' tanks.**
- **Gas held in the pipes**, which is a store in its own right.
- **Local distribution networks**, and the biomethane fed into them. Only a simplified set of trunk pipes is drawn.
- **Northern Ireland.**
- **Norwegian gas at St Fergus** as an import. The site figures do not separate it, so it gets no white fade.

### Limits

- **Route flows are estimates and unchecked.** The trunk network in `show_gas.py` is a hand-drawn simplification, solved like a resistor circuit, with demand spread roughly by population. Compressors and the gas stored in the pipes are ignored.
- Gas going into store is published only as a national total, and is split equally between Easington and Cheshire.
- Where several sites are close, each storage site is moved to a neighbouring LED of its own.
- It is one snapshot. Nothing refreshes it yet.

## How this was established

Indices were lit in blocks of 32 using six cycling colours, with the first LED of each block in white, and the board was photographed. LED positions and colours were extracted from the photo. 737 of the 744 non-white LEDs matched the rule, and the other 7 were low-confidence colour readings. Horizontal stripes drawn through the resulting map then appeared as clean bands on the board, which also confirms the order of the strings.

## Example

`stripes.py` draws horizontal rainbow stripes for five minutes (standard library only):

```bash
python stripes.py <board-ip>
```
