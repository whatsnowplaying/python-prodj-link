#!/usr/bin/env python3
"""
Print a line whenever any player's state changes.

Usage:
    python examples/monitor.py [-v]

Pass -v to enable DEBUG logging from the library.
"""
import asyncio
import logging
import sys

from prodj.core.prodj import ProDj

logging.basicConfig(
    level=logging.DEBUG if "-v" in sys.argv else logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
)


async def main() -> None:
    prodj = ProDj()

    def on_change(player_number: int) -> None:
        c = prodj.cl.getClient(player_number)
        if c is None:
            print(f"[{player_number}] gone")
            return
        if c.metadata:
            track = f"{c.metadata.get('artist', '?')} — {c.metadata.get('title', '?')}"
        elif c.track_id:
            track = f"track_id={c.track_id} (metadata pending)"
        else:
            track = "(no track)"
        bpm = f"{c.bpm:.1f}" if isinstance(c.bpm, float) else (str(c.bpm) if c.bpm else "?")
        print(
            f"[{player_number}] {c.play_state:<14}"
            f" BPM={bpm:>6}"
            f" on_air={'Y' if c.on_air else 'N'}"
            f" sync={'Y' if 'sync' in c.state else 'N'}"
            f"  {track}"
        )

    prodj.set_client_change_callback(on_change)
    await prodj.start()
    prodj.vcdj_enable()
    print("Monitoring ProDJ Link — Ctrl+C to quit\n")
    try:
        await asyncio.get_running_loop().create_future()  # run forever
    except asyncio.CancelledError:
        pass
    finally:
        print("\nStopping...")
        await prodj.stop()


asyncio.run(main())
