# Ideas tried and discarded

The power grid, the gas network and the clock were kept (see the README). The code for these is not in the current tree.

## Aircraft time lapse

One day of ADS-B positions (adsb.lol), replayed in four minutes. There is a little structure, but mostly it shows that the sky over the south is busy in the daytime. In real time an airliner would move only one LED every 90 seconds or so. The script, `flights.py`, is in the history up to commit `fab3019`.

## Scrolling text

Jabberwocky, in letters as tall as the map from Inverness southwards. A nice effect, but too slow to read at the board's refresh rate.

## River network

Rivers from [HydroRIVERS](https://www.hydrosheds.org) drawn on the LEDs. With every river, 749 of the 768 LEDs light. Keeping only those draining 500 km2 or more still lights 352, and the picture says very little.

## Rain running to the sea

Two versions, both on HydroRIVERS, which records the next reach downstream, with modelled rainfall from [Open-Meteo](https://open-meteo.com).

The first routed five days of rain down the rivers and replayed the amounts. It was not what was wanted: the interest was in direction, not quantity.

The second took the rain of the past hour and ran pulses from where it fell to the coast. The flow was visible and very pretty, but too distracting for everyday use.

## Voting and polling maps (ruled out without trying)

Anything that follows population needs the map distorted so that people are spread evenly over the LEDs. Without that, the cities all but vanish. Not worth the trouble.
