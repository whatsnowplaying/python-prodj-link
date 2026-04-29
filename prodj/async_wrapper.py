import asyncio

from .core.prodj import ProDj


class ProDjAsync:
    """
    Asyncio entry point for the ProDJ Link library.

    All threading has been eliminated from the core — this class is now a
    thin convenience wrapper that wires the client-change callback to an
    asyncio.Queue so callers can simply await get_next_track().
    """

    def __init__(self) -> None:
        self._prodj: ProDj | None = None
        self._metadata_queue: asyncio.Queue = asyncio.Queue()

    async def start(self) -> None:
        """Start the ProDJ Link stack."""
        self._prodj = ProDj()
        self._prodj.cl.client_change_callback = self._on_client_change
        await self._prodj.start()
        self._prodj.vcdj_enable()

    async def stop(self) -> None:
        """Stop the ProDJ Link stack cleanly."""
        if self._prodj:
            await self._prodj.stop()
            self._prodj = None

    def _on_client_change(self, player_number: int) -> None:
        """
        Called from the event loop whenever a player's state changes.
        Pushes metadata to the queue when a track is actively playing.
        """
        if self._prodj is None:
            return
        client = self._prodj.cl.getClient(player_number)
        if client is None or client.metadata is None:
            return
        if client.play_state not in ("playing", "looping"):
            return
        meta = {
            "artist": client.metadata.get("artist"),
            "title": client.metadata.get("title"),
            "album": client.metadata.get("album"),
            "bpm": client.bpm,
            "player_number": player_number,
        }
        self._metadata_queue.put_nowait(meta)

    async def get_next_track(self) -> dict:
        """
        Await the next now-playing metadata dict.
        Returns: {"artist", "title", "album", "bpm", "player_number"}
        """
        return await self._metadata_queue.get()
