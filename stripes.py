"""Draw horizontal rainbow stripes on the map.

Usage: python stripes.py <board-ip> [seconds]
"""

import csv
import sys
import time
from pathlib import Path
from urllib.request import urlopen

BAND_ROWS = 3
RESEND_SECONDS = 3
# red, orange, green, cyan, blue, magenta (RGB565, dimmed)
COLOURS = ['7800', '7a00', '3e0', '3ef', 'f', '780f']


def stripe_frame() -> str:
    """Build a pixels-v5 frame that colours each LED by its row."""
    with (Path(__file__).parent / 'uk_map_leds.csv').open(newline='') as f:
        rows = {int(led['led']): int(led['row_from_north']) for led in csv.DictReader(f)}
    values = [COLOURS[(rows[i] // BAND_ROWS) % len(COLOURS)] for i in range(len(rows))]
    return 'pixels-v5,' + ','.join(values)


def main() -> None:
    """Send the frame repeatedly until the time is up."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 300
    url = f'http://{host}/send-data?data={stripe_frame()}'
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with urlopen(url, timeout=5) as response:
            print(response.read().decode())
        time.sleep(RESEND_SECONDS)


if __name__ == '__main__':
    main()
