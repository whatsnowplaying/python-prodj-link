import asyncio
import logging

from .datastore import DataStore
from .dbclient import DBClient
from .pdbprovider import PDBProvider
from .exceptions import TemporaryQueryError, FatalQueryError


class DataProvider:
    def __init__(self, prodj) -> None:
        self.prodj = prodj
        self.queue: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self._gc_task: asyncio.Task | None = None

        self.pdb_enabled = True
        self.pdb = PDBProvider(prodj)

        self.dbc_enabled = True
        self.dbc = DBClient(prodj)

        self.own_player_number = 0
        self.request_retry_count = 3

        self.metadata_store = DataStore()
        self.artwork_store = DataStore()
        self.waveform_store = DataStore()
        self.preview_waveform_store = DataStore()
        self.color_waveform_store = DataStore()
        self.color_preview_waveform_store = DataStore()
        self.beatgrid_store = DataStore()

    def _stores(self) -> list[DataStore]:
        return [
            self.metadata_store,
            self.artwork_store,
            self.waveform_store,
            self.preview_waveform_store,
            self.color_waveform_store,
            self.color_preview_waveform_store,
            self.beatgrid_store,
        ]

    def start(self) -> None:
        self.pdb.start()
        for store in self._stores():
            store.start()
        self._task = asyncio.get_running_loop().create_task(self._run())
        self._gc_task = asyncio.get_running_loop().create_task(self._gc_loop())

    def stop(self) -> None:
        for task in (self._task, self._gc_task):
            if task:
                task.cancel()
        self._task = None
        self._gc_task = None
        for store in self._stores():
            store.stop()
        self.pdb.stop()

    def cleanup_stores_from_changed_media(self, player_number: int, slot: str) -> None:
        self.metadata_store.removeByPlayerSlot(player_number, slot)
        self.artwork_store.removeByPlayerSlot(player_number, slot)
        self.waveform_store.removeByPlayerSlot(player_number, slot)
        self.preview_waveform_store.removeByPlayerSlot(player_number, slot)
        self.color_waveform_store.removeByPlayerSlot(player_number, slot)
        self.color_preview_waveform_store.removeByPlayerSlot(player_number, slot)
        self.beatgrid_store.removeByPlayerSlot(player_number, slot)
        self.pdb.cleanup_stores_from_changed_media(player_number, slot)

    def get_metadata(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("metadata", self.metadata_store, (player_number, slot, track_id), callback)

    def get_root_menu(self, player_number, slot, callback=None):
        self._enqueue_request("root_menu", None, (player_number, slot), callback)

    def get_titles(self, player_number, slot, sort_mode="default", callback=None):
        self._enqueue_request("title", None, (player_number, slot, sort_mode), callback)

    def get_titles_by_album(self, player_number, slot, album_id, sort_mode="default", callback=None):
        self._enqueue_request("title_by_album", None, (player_number, slot, sort_mode, [album_id]), callback)

    def get_titles_by_artist_album(self, player_number, slot, artist_id, album_id, sort_mode="default", callback=None):
        self._enqueue_request("title_by_artist_album", None, (player_number, slot, sort_mode, [artist_id, album_id]), callback)

    def get_titles_by_genre_artist_album(self, player_number, slot, genre_id, artist_id, album_id, sort_mode="default", callback=None):
        self._enqueue_request("title_by_genre_artist_album", None, (player_number, slot, sort_mode, [genre_id, artist_id, album_id]), callback)

    def get_artists(self, player_number, slot, callback=None):
        self._enqueue_request("artist", None, (player_number, slot), callback)

    def get_artists_by_genre(self, player_number, slot, genre_id, callback=None):
        self._enqueue_request("artist_by_genre", None, (player_number, slot, [genre_id]), callback)

    def get_albums(self, player_number, slot, callback=None):
        self._enqueue_request("album", None, (player_number, slot), callback)

    def get_albums_by_artist(self, player_number, slot, artist_id, callback=None):
        self._enqueue_request("album_by_artist", None, (player_number, slot, [artist_id]), callback)

    def get_albums_by_genre_artist(self, player_number, slot, genre_id, artist_id, callback=None):
        self._enqueue_request("album_by_genre_artist", None, (player_number, slot, [genre_id, artist_id]), callback)

    def get_genres(self, player_number, slot, callback=None):
        self._enqueue_request("genre", None, (player_number, slot), callback)

    def get_playlist_folder(self, player_number, slot, folder_id=0, callback=None):
        self._enqueue_request("playlist_folder", None, (player_number, slot, folder_id), callback)

    def get_playlist(self, player_number, slot, playlist_id, sort_mode="default", callback=None):
        self._enqueue_request("playlist", None, (player_number, slot, sort_mode, playlist_id), callback)

    def get_artwork(self, player_number, slot, artwork_id, callback=None):
        self._enqueue_request("artwork", self.artwork_store, (player_number, slot, artwork_id), callback)

    def get_waveform(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("waveform", self.waveform_store, (player_number, slot, track_id), callback)

    def get_preview_waveform(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("preview_waveform", self.preview_waveform_store, (player_number, slot, track_id), callback)

    def get_color_waveform(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("color_waveform", self.color_waveform_store, (player_number, slot, track_id), callback)

    def get_color_preview_waveform(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("color_preview_waveform", self.color_preview_waveform_store, (player_number, slot, track_id), callback)

    def get_beatgrid(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("beatgrid", self.beatgrid_store, (player_number, slot, track_id), callback)

    def get_mount_info(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("mount_info", None, (player_number, slot, track_id), callback)

    def get_track_info(self, player_number, slot, track_id, callback=None):
        self._enqueue_request("track_info", None, (player_number, slot, track_id), callback)

    def _enqueue_request(self, request, store, params, callback) -> None:
        player_number = params[0]
        if player_number == 0 or player_number > 4:
            logging.warning("invalid %s request parameters", request)
            return
        logging.debug("enqueueing %s request with params %s", request, str(params))
        self.queue.put_nowait((request, store, params, callback, self.request_retry_count))

    def _handle_request_from_store(self, store, params):
        if len(params) != 3:
            logging.error("unable to handle request from store with != 3 arguments")
            return None
        if params in store:
            return store[params]
        return None

    def _handle_request_from_pdb(self, request, params):
        return self.pdb.handle_request(request, params)

    def _handle_request_from_dbclient(self, request, params):
        return self.dbc.handle_request(request, params)

    def _handle_request(self, request, store, params, callback) -> None:
        reply = None
        answered_by_store = False
        if store is not None:
            logging.debug("trying request %s %s from store", request, str(params))
            reply = self._handle_request_from_store(store, params)
            if reply is not None:
                answered_by_store = True
        if self.pdb_enabled and reply is None:
            try:
                logging.debug("trying request %s %s from pdb", request, str(params))
                reply = self._handle_request_from_pdb(request, params)
            except FatalQueryError as e:
                logging.warning("pdb failed [%s]", str(e))
                if not self.dbc_enabled:
                    raise
        if self.dbc_enabled and reply is None:
            logging.debug("trying request %s %s from dbc", request, str(params))
            reply = self._handle_request_from_dbclient(request, params)

        if reply is None:
            raise FatalQueryError("DataStore: request returned none, see log for details")

        if request == "metadata":
            self.prodj.cl.storeMetadataByLoadedTrack(*params, reply)

        if store is not None and not answered_by_store:
            store[params] = reply

        if callback is not None:
            callback(request, *params, reply)

    async def _retry_request(self, request) -> None:
        if request[-1] > 0:
            if request[0] == "color_waveform":
                logging.info("Color waveform request failed, trying normal waveform instead")
                request = ("waveform", *request[1:])
            elif request[0] == "color_preview_waveform":
                logging.info("Color preview waveform request failed, trying normal waveform instead")
                request = ("preview_waveform", *request[1:])
            else:
                logging.info("retrying %s request", request[0])
            self.queue.put_nowait((*request[:-1], request[-1] - 1))
            await asyncio.sleep(1)
        else:
            logging.info("%s request failed %d times, giving up", request[0], self.request_retry_count)

    async def _gc_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(1)
                self.dbc.gc()
        except asyncio.CancelledError:
            pass

    async def _run(self) -> None:
        logging.debug("DataProvider starting")
        try:
            while True:
                request = await self.queue.get()
                try:
                    await asyncio.to_thread(self._handle_request, *request[:-1])
                except TemporaryQueryError as e:
                    logging.warning("%s request failed: %s", request[0], e)
                    await self._retry_request(request)
                except FatalQueryError as e:
                    logging.error("%s request failed: %s", request[0], e)
        except asyncio.CancelledError:
            pass
        logging.debug("DataProvider shutting down")
