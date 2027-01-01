"""Send frames to the board at a steady rate."""

import socket
import time

N_LEDS = 768


def build_request(host: str, values: list[str]) -> bytes:
    """Build the HTTP request for one frame of RGB565 hex values."""
    path = f'/send-data?data=pixels-v5,{",".join(values)}'
    return f'GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n'.encode()


def connect(host: str) -> socket.socket:
    """Open a connection ahead of the tick that will use it."""
    return socket.create_connection((host, 80), timeout=5)


def read_reply(sock: socket.socket) -> bytes:
    """Read until the board closes the connection."""
    reply = b''
    while chunk := sock.recv(1024):
        reply += chunk
    sock.close()
    return reply


def play(host: str, frames: list[bytes], fps: float) -> tuple[list[float], int]:
    """Send every frame on a fixed schedule, returning acknowledgement times and the retry count."""
    acks, retries = [], 0
    sock = connect(host)
    start = time.perf_counter() + 0.3
    for k, frame in enumerate(frames):
        time.sleep(max(0, start + k / fps - time.perf_counter()))
        for attempt in range(3):
            try:
                sock.sendall(frame)
                if b'Data received' in read_reply(sock):
                    break
            except OSError as error:
                print(f'frame {k} attempt {attempt}: {error}', flush=True)
            retries += 1
            sock = connect(host)
        acks.append(time.perf_counter() - start)
        sock = connect(host)
    sock.close()
    return acks, retries
