"""Show a Casio F-91W-style clock on the map, using this computer's clock.

Usage: python clock.py <board-ip> [seconds]   # default: until stopped

Day of the week with the date under it (over Scotland), and 24-hour HH:MM (over southern England)
with a colon that flashes once a second. The positions are chosen to fit the LEDs, so they are fixed.
"""

import datetime as dt
import sys
import time

from board import N_LEDS, build_request, connect, read_reply
from geo import load_cells

# the time is the brightest thing on the board; the rest is dimmer
TIME_COLOUR, COLON_COLOUR, DAY_COLOUR, DATE_COLOUR = 'ffff', '3e0', '3ef', '7a00'
DAY_AT, DATE_AT, TIME_AT = (16, 15), (16, 21), (20, 40)  # top-left cell of each
LEAD = 0.1  # seconds to send ahead of the tick, to cover the network delay
DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']

# rows of each 3 x 5 character, top to bottom
FONT = {
    '0': '111 101 101 101 111',
    '1': '010 110 010 010 111',
    '2': '111 001 111 100 111',
    '3': '111 001 111 001 111',
    '4': '101 101 111 001 001',
    '5': '111 100 111 001 111',
    '6': '111 100 111 101 111',
    '7': '111 001 001 001 001',
    '8': '111 101 111 101 111',
    '9': '111 101 111 001 111',
    'A': '010 101 111 101 101',
    'E': '111 100 110 100 111',
    'F': '111 100 110 100 100',
    'H': '101 101 111 101 101',
    'M': '101 111 111 101 101',
    'O': '111 101 101 101 111',
    'R': '110 101 110 101 101',
    'S': '111 100 111 001 111',
    'T': '111 010 010 010 010',
    'U': '101 101 101 101 111',
    'W': '101 101 111 111 101',
}


def draw(values: list[str], cells: dict, origin: tuple[int, int], text: str, colour: str) -> None:
    """Draw text with a one-column gap between characters, its top-left at `origin`."""
    for slot, char in enumerate(text):
        for y, row in enumerate(FONT[char].split()):
            for x, bit in enumerate(row):
                if bit == '1':
                    values[cells[origin[0] + 4 * slot + x, origin[1] + y]] = colour


def face(cells: dict, now: dt.datetime) -> list[str]:
    """Return the frame for one moment."""
    values = ['0'] * N_LEDS
    draw(values, cells, DAY_AT, DAYS[now.weekday()], DAY_COLOUR)
    draw(values, cells, DATE_AT, f'{now.day:02d}', DATE_COLOUR)
    left, top = TIME_AT
    draw(values, cells, TIME_AT, f'{now.hour:02d}', TIME_COLOUR)
    draw(values, cells, (left + 8, top), f'{now.minute:02d}', TIME_COLOUR)
    if now.microsecond < 500_000:  # lit for the first half of each second
        for y in (1, 3):
            values[cells[left + 7, top + y]] = COLON_COLOUR
    return values


def main() -> None:
    """Send a new face every half second."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    end = time.time() + float(sys.argv[2]) if len(sys.argv) > 2 else float('inf')
    cells = load_cells()
    sock = None
    while time.time() < end:
        tick = (int((time.time() + LEAD) * 2) + 1) / 2
        try:
            sock = sock or connect(host)  # open early, so only the data crosses on the tick
            time.sleep(max(0, tick - LEAD - time.time()))
            sock.sendall(build_request(host, face(cells, dt.datetime.fromtimestamp(tick))))
            read_reply(sock)
        except OSError as error:
            print(f'send failed: {error}', flush=True)
            time.sleep(1)
        sock = None


if __name__ == '__main__':
    main()
