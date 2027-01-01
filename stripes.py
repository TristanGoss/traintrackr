"""Draw horizontal rainbow stripes on the map.

Usage: python stripes.py <board-ip> [seconds]
"""

from board import N_LEDS, arguments, loop
from geo import load_cells

BAND_ROWS = 3
RESEND_SECONDS = 3
# red, orange, green, cyan, blue, magenta (RGB565, dimmed)
COLOURS = ['7800', '7a00', '3e0', '3ef', 'f', '780f']


def main() -> None:
    """Send the picture repeatedly until the time is up."""
    host, seconds = arguments(__doc__)
    values = ['0'] * N_LEDS
    for (_, row), led in load_cells().items():
        values[led] = COLOURS[(row // BAND_ROWS) % len(COLOURS)]
    loop(host, [values], 1 / RESEND_SECONDS, seconds)


if __name__ == '__main__':
    main()
