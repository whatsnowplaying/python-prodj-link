#!/usr/bin/env python3
"""
Print a line whenever a playing deck's track metadata becomes available.

Usage:
    python examples/now_playing.py [-v]

Pass -v to enable DEBUG logging from the library.
"""
import logging
import signal
import sys
import threading

from prodj.core.prodj import ProDj

logging.basicConfig(
    level=logging.DEBUG if "-v" in sys.argv else logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
)


def on_change(player_number: int) -> None:
    c = prodj.cl.getClient(player_number)
    if c is None or c.metadata is None:
        return
    if c.play_state not in ("playing", "looping"):
        return
    bpm = f"{c.bpm:.1f}" if isinstance(c.bpm, float) else (str(c.bpm) if c.bpm else "?")
    print(
        f"[CDJ {player_number}] "
        f"{c.metadata.get('artist', '?')} — {c.metadata.get('title', '?')}  "
        f"({c.metadata.get('album', '?')})  {bpm} BPM"
    )


stop_event = threading.Event()
signal.signal(signal.SIGINT, lambda *_: stop_event.set())

prodj = ProDj()
prodj.set_client_change_callback(on_change)
prodj.start()
prodj.vcdj_enable()
print("Waiting for now-playing metadata — Ctrl+C to quit\n")
stop_event.wait()
print("\nStopping...")
prodj.stop()
