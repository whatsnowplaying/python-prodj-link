# prodj-link

A stripped-down Python library for the Pioneer ProDJ Link protocol, intended
for use with [What's Now Playing](https://github.com/whatsnowplaying/whats-now-playing).

Forked from [flesniak/python-prodj-link](https://github.com/flesniak/python-prodj-link).
The GUI (PyQt5), MIDI clock (alsaseq/rtmidi), and curses monitor have been
removed. The core protocol, metadata fetching, and NFS client are preserved.

## Requirements

* Python 3.10+
* `construct >= 2.10, < 3`
* `netifaces-plus >= 0.12`

## Installation

```bash
pip install prodj-link
```

Or in editable mode from the repo:

```bash
pip install -e .
```

## Quick Start (asyncio)

```python
import asyncio
from prodj import ProDjAsync

async def main():
    prodj = ProDjAsync()
    await prodj.start()
    try:
        while True:
            track = await prodj.get_next_track()
            print(f"{track['artist']} - {track['title']} ({track['album']})")
    finally:
        await prodj.stop()

asyncio.run(main())
```

`get_next_track()` returns a dict with keys:

* `artist`, `title`, `album` — strings from the rekordbox database
* `bpm` — current BPM (float, includes pitch adjustment)
* `player_number` — CDJ player number (1–4)

The callback fires whenever a playing deck's metadata is available, i.e. after
the track loads and the play state is `"playing"` or `"looping"`.

## Low-level API

For direct access to the threaded core:

```python
from prodj import ProDj

p = ProDj()
p.set_client_change_callback(lambda player_number: ...)
p.start()
p.vcdj_enable()
```

See `prodj/core/prodj.py` for the full callback API and
`prodj/core/clientlist.py` for the `Client` object fields available from
UDP status packets (play state, BPM, pitch, beat, on-air flag, etc.).

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
pip install pytest pytest-cov
python -m pytest
```
