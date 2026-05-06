#!/usr/bin/env python3
"""
Print a line whenever a playing deck's track metadata becomes available.

Uses ProDjAsync — the high-level asyncio wrapper with a metadata queue.

Usage:
    python examples/now_playing.py [-v]

Pass -v to enable DEBUG logging from the library.
"""
import asyncio
import logging
import sys

from prodj import ProDjAsync

logging.basicConfig(
    level=logging.DEBUG if "-v" in sys.argv else logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
)


async def main() -> None:
    prodj = ProDjAsync()
    await prodj.start()
    print("Waiting for now-playing metadata — Ctrl+C to quit\n")
    try:
        while True:
            track = await prodj.get_next_track()
            bpm = f"{track['bpm']:.1f}" if isinstance(track.get("bpm"), float) else str(track.get("bpm") or "?")
            print(
                f"[CDJ {track['player_number']}] "
                f"{track.get('artist', '?')} — {track.get('title', '?')}  "
                f"({track.get('album', '?')})  {bpm} BPM"
            )
    except asyncio.CancelledError:
        pass
    finally:
        print("\nStopping...")
        await prodj.stop()


asyncio.run(main())
