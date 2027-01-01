"""Show a Casio F-91W-style clock on the map, using this computer's clock.

Usage: python clock.py <board-ip> [seconds]   # default: until stopped

Day of the week with the date under it (over Scotland), and 24-hour HH:MM (over southern England)
with a colon that flashes once a second. The positions are chosen to fit the LEDs, so they are fixed.

Over Ireland: how long Great Britain could carry on if cut off, as worked out by autonomy.py, in
days (D), or hours (H) below two days. It alternates with what would run short first, and takes
that colour: orange GAS, red GEN (power stations), magenta LDN (London) or NET (the grid).
"""

import datetime as dt
import sys
import threading
import time

import autonomy
from board import N_LEDS, build_request, connect, read_reply
from geo import load_cells

# the time is the brightest thing on the board; the rest is dimmer
TIME_COLOUR, COLON_COLOUR, DAY_COLOUR, DATE_COLOUR = 'ffff', '3e0', '3ef', '7a00'
DAY_AT, DATE_AT, TIME_AT = (16, 15), (16, 21), (20, 40)  # top-left cell of each
AUTONOMY_AT = (1, 32)
LIMIT_COLOURS = {'GAS': '7a00', 'GEN': '7800', 'LDN': '780f', 'NET': '780f', None: '3e0'}
REFRESH, STALE = 1800, 6 * 3600  # seconds between recalculations, and before a figure is dropped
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
    'D': '110 101 101 101 110',
    'E': '111 100 110 100 111',
    'F': '111 100 110 100 100',
    'G': '111 100 101 101 111',
    'H': '101 101 111 101 101',
    'L': '100 100 100 100 111',
    'M': '101 111 111 101 101',
    'N': '101 111 111 111 101',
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
        if char == ' ':
            continue
        for y, row in enumerate(FONT[char].split()):
            for x, bit in enumerate(row):
                if bit == '1':
                    values[cells[origin[0] + 4 * slot + x, origin[1] + y]] = colour


def duration(hours: float) -> str:
    """Return three characters: hours below two days, then days, no more than 99."""
    return f'{int(hours):2d}H' if hours < 48 else f'{min(int(hours / 24), 99):2d}D'


def watch_autonomy(latest: dict) -> None:
    """Recalculate the autonomy figure for ever, leaving the last good one in `latest`."""
    while True:
        try:
            result = autonomy.current()
            latest.update(hours=result['hours'], limit=result['limit'], at=time.time())
            print(f"cut off: {result['hours']:.0f} hours, limited by {result['limit']}", flush=True)
        except Exception as error:  # any failing feed must not stop the clock
            print(f'autonomy failed: {type(error).__name__} {error}', flush=True)
        time.sleep(REFRESH)


def face(cells: dict, now: dt.datetime, latest: dict) -> list[str]:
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
    if latest and now.timestamp() - latest['at'] < STALE:
        limit = latest['limit']
        # the figure for four seconds, then what limits it for two
        text = limit if limit and now.second % 6 >= 4 else duration(latest['hours'])
        draw(values, cells, AUTONOMY_AT, text, LIMIT_COLOURS[limit])
    return values


def main() -> None:
    """Send a new face every half second."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    end = time.time() + float(sys.argv[2]) if len(sys.argv) > 2 else float('inf')
    cells = load_cells()
    sock = None
    latest = {}
    threading.Thread(target=watch_autonomy, args=(latest,), daemon=True).start()
    while time.time() < end:
        tick = (int((time.time() + LEAD) * 2) + 1) / 2
        try:
            sock = sock or connect(host)  # open early, so only the data crosses on the tick
            time.sleep(max(0, tick - LEAD - time.time()))
            sock.sendall(build_request(host, face(cells, dt.datetime.fromtimestamp(tick), latest)))
            read_reply(sock)
        except OSError as error:
            print(f'send failed: {error}', flush=True)
            time.sleep(1)
        sock = None


if __name__ == '__main__':
    main()
