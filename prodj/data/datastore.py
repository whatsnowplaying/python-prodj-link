import asyncio
import logging
import time


class DataStore(dict):
    def __init__(self, size_limit: int = 15, gc_interval: int = 30) -> None:
        super().__init__()
        self.gc_interval = gc_interval
        self.size_limit = size_limit
        self._gc_task: asyncio.Task | None = None

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return hash(id(self))

    def __getitem__(self, key):
        val = dict.__getitem__(self, key)[1]
        self.__setitem__(key, val)
        return val

    def __setitem__(self, key, val) -> None:
        dict.__setitem__(self, key, (time.time(), val))

    def start(self) -> None:
        self._gc_task = asyncio.get_running_loop().create_task(self._gc_loop())

    def stop(self) -> None:
        if self._gc_task:
            self._gc_task.cancel()
            self._gc_task = None

    async def _gc_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.gc_interval)
                self.gc()
        except asyncio.CancelledError:
            pass

    def gc(self) -> None:
        if len(self) <= self.size_limit:
            return
        logging.debug("garbage collection (max %d, cur %d)", self.size_limit, len(self))
        oldest_items = sorted(self.items(), key=lambda x: x[1][0])
        for delete_item in oldest_items[0:len(self) - self.size_limit]:
            logging.debug("delete %s due to age", str(delete_item[0]))
            del self[delete_item[0]]

    def removeByPlayerSlot(self, player_number: int, slot: str) -> None:
        for keys in list(self):
            if keys[0] == player_number and keys[1] == slot:
                logging.debug(
                    "delete %s due to media change on player %d slot %s",
                    str(keys), player_number, slot,
                )
                del self[keys]
