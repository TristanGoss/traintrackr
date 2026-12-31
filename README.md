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

## How this was established

Indices were lit in blocks of 32 using six cycling colours, with the first LED of each block in white, and the board was photographed. LED positions and colours were extracted from the photo. 737 of the 744 non-white LEDs matched the rule, and the other 7 were low-confidence colour readings. Horizontal stripes drawn through the resulting map then appeared as clean bands on the board, which also confirms the order of the strings.

## Example

`stripes.py` draws horizontal rainbow stripes for five minutes (standard library only):

```bash
python stripes.py <board-ip>
```
