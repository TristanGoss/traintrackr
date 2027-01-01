"""Count from 1 to 100 over southern England at 5 frames/s and report delivery timing.

Usage: python count.py <board-ip>
"""

import sys

import numpy as np

from board import N_LEDS, build_request, play
from geo import load_cells

FPS = 5
LEFT, TOP = 22, 40  # grid cell of the top-left of an 11 x 7 patch
RED, GREEN = '7800', '3e0'

# seven-segment digits on a 3 x 7 cell
SEGMENTS = {
    'a': [(0, 0), (1, 0), (2, 0)],
    'b': [(2, 0), (2, 1), (2, 2), (2, 3)],
    'c': [(2, 3), (2, 4), (2, 5), (2, 6)],
    'd': [(0, 6), (1, 6), (2, 6)],
    'e': [(0, 3), (0, 4), (0, 5), (0, 6)],
    'f': [(0, 0), (0, 1), (0, 2), (0, 3)],
    'g': [(0, 3), (1, 3), (2, 3)],
}
DIGITS = ['abcdef', 'bc', 'abged', 'abgcd', 'fgbc', 'afgcd', 'afgedc', 'abc', 'abcdefg', 'abcdfg']

CELLS = load_cells()


def request_for(host: str, number: int, colour: str) -> bytes:
    """Build the frame that shows a right-aligned number and blanks everything else."""
    values = ['0'] * N_LEDS
    for slot, char in enumerate(str(number).rjust(3)):
        if char == ' ':
            continue
        for segment in DIGITS[int(char)]:
            for x, y in SEGMENTS[segment]:
                values[CELLS[(LEFT + 4 * slot + x, TOP + y)]] = colour
    return build_request(host, values)


def main() -> None:
    """Run a countdown, then the timed count, and print the timing."""
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    host = sys.argv[1]
    play(host, [request_for(host, n, RED) for n in range(12, 0, -1)], 1)
    acks, retries = play(host, [request_for(host, n, GREEN) for n in range(1, 101)], FPS)

    acks = np.array(acks)
    gaps = np.diff(acks) * 1000
    late = (acks - np.arange(len(acks)) / FPS) * 1000
    print(f'100 frames, first to last acknowledgement {acks[-1] - acks[0]:.2f} s (ideal 19.80 s), retries {retries}')
    print(f'gap between frames: median {np.median(gaps):.0f} ms, min {gaps.min():.0f}, max {gaps.max():.0f} (ideal 200)')
    print(f'tick to acknowledgement: median {np.median(late):.0f} ms, p95 {np.percentile(late, 95):.0f}, max {late.max():.0f}')


if __name__ == '__main__':
    main()
