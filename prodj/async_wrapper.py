import asyncio

from .core.prodj import ProDj


class ProDjAsync:
    """
    Thin asyncio wrapper around the threaded ProDj core.

    Runs ProDj in a background thread and bridges callbacks to
    asyncio via asyncio.Queue so callers never need to touch threads.
    """

    def __init__(self) -> None:
        self._prodj: ProDj | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._metadata_queue: asyncio.Queue = asyncio.Queue()

    async def start(self) -> None:
        """Start ProDj in a background thread."""
        self._loop = asyncio.get_running_loop()
        self._prodj = ProDj()
        self._prodj.cl.client_change_callback = self._on_client_change
        await asyncio.to_thread(self._prodj.start)
        self._prodj.vcdj_enable()

    async def stop(self) -> None:
        """Stop ProDj cleanly."""
        if self._prodj:
            await asyncio.to_thread(self._prodj.stop)
            self._prodj = None

    def _on_client_change(self, player_number: int) -> None:
        """
        Called from the ProDj thread when a player's state changes.
        Bridges the callback to the asyncio queue.
        """
        if self._prodj is None or self._loop is None:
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
        asyncio.run_coroutine_threadsafe(
            self._metadata_queue.put(meta),
            self._loop,
        )

    async def get_next_track(self) -> dict:
        """
        Await the next now-playing metadata dict.
        Returns: {"artist", "title", "album", "bpm", "player_number"}
        """
        return await self._metadata_queue.get()
