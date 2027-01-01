"""The moving parts shared by the power and gas maps, so that the two read alike."""

import math

from board import N_LEDS
from geo import to_grid

FPS = 5
CYCLE = 48  # frames; every comet period and link slot divides it
SPEED = 0.5  # LEDs per frame
GAMMA = 1.8  # LEDs are linear and eyes are not, so fades are shaped to look even
# (at least this many MW, frames between pulses)
PERIODS = ((6000, 6), (3000, 8), (1500, 12), (750, 16), (300, 24))
SLOWEST = 48
LEAVING, ARRIVING, PULSE = 'f800', 'ffff', 'ffff'


def period(megawatts: float) -> int:
    """Return the number of frames between pulses for a flow."""
    return next((frames for threshold, frames in PERIODS if abs(megawatts) >= threshold), SLOWEST)


def comet(behind: float, gap: int, tail: float) -> float:
    """Return the brightness, 0 to 1, of an LED this many LEDs behind the nearest comet head.

    Heads are `gap` LEDs apart. The last LED of a gap brightens as the next head arrives.
    """
    return max(1 - behind / tail, behind - (gap - 1), 0.0)


def swell(step: int, length: int) -> float:
    """Return a smooth rise and fall from 0 to 1 and back over `length` frames."""
    return math.sin(math.pi * (step + 0.5) / length) ** 2


def breathe(net: dict, threshold: float, scale: float = 1) -> list[dict]:
    """Return the fades for {cell: flow}, white where it is arriving (+) and red where leaving (-).

    Flows no greater than `threshold` are ignored. `scale` turns a flow into the MW that sets its pace.
    """
    frames = [{} for _ in range(CYCLE)]
    for cell, flow in net.items():
        if abs(flow) <= threshold:
            continue
        length = period(flow * scale)
        for step in range(CYCLE):
            frames[step][cell] = (ARRIVING if flow > 0 else LEAVING, swell(step % length, length))
    return frames


def line_of_cells(cells: dict, waypoints: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """Return the LEDs passed through, in order, by straight lines between waypoints."""
    path = []
    for start, end in zip(waypoints, waypoints[1:]):
        (c0, r0), (c1, r1) = to_grid(*start), to_grid(*end)
        steps = int(max(abs(c1 - c0), abs(r1 - r0)) * 2) + 1
        for i in range(steps + 1):
            c, r = c0 + (c1 - c0) * i / steps, r0 + (r1 - r0) * i / steps
            cell = min(cells, key=lambda x: (x[0] - c) ** 2 + (x[1] - r) ** 2)
            if cell not in path:
                path.append(cell)
    return path


def blend(base: str, colour: str, strength: float) -> str:
    """Cross-fade between two RGB565 hex colours."""
    amount = strength**GAMMA
    a, b = int(base, 16), int(colour, 16)
    mixed = 0
    for shift, mask in ((11, 31), (5, 63), (0, 31)):
        low, high = (a >> shift) & mask, (b >> shift) & mask
        mixed |= round(low + amount * (high - low)) << shift
    return format(mixed, 'x')


def compose(cells: dict, base: dict, overlays: list[list[dict]]) -> list[list[str]]:
    """Return one cycle of pictures: the {cell: colour} base with the moving overlays faded over it."""
    still = ['0'] * N_LEDS
    for cell, colour in base.items():
        still[cells[cell]] = colour
    pictures = []
    for step in range(CYCLE):
        values = still.copy()
        for overlay in overlays:
            for cell, (colour, strength) in overlay[step].items():
                values[cells[cell]] = blend(values[cells[cell]], colour, strength)
        pictures.append(values)
    return pictures
