import asyncio
import inspect
import unittest
from unittest.mock import MagicMock, patch

from prodj.data.datastore import DataStore
from prodj.data.exceptions import FatalQueryError, TemporaryQueryError


def _make_provider():
    """Return a DataProvider with thread, pdb, and dbc fully mocked."""
    with patch.object(DataStore, 'start'), \
         patch('prodj.data.dataprovider.PDBProvider') as MockPDB, \
         patch('prodj.data.dataprovider.DBClient') as MockDBC:
        MockPDB.return_value = MagicMock()
        MockDBC.return_value = MagicMock()
        from prodj.data.dataprovider import DataProvider
        prodj = MagicMock()
        dp = DataProvider(prodj)
    return dp


class DataProviderEnqueueTestCase(unittest.TestCase):
    def setUp(self):
        self.dp = _make_provider()

    def test_player_zero_ignored(self):
        self.dp._enqueue_request("metadata", None, (0, "usb", 1), None)
        self.assertTrue(self.dp.queue.empty())

    def test_player_above_four_ignored(self):
        self.dp._enqueue_request("metadata", None, (5, "usb", 1), None)
        self.assertTrue(self.dp.queue.empty())

    def test_valid_request_enqueued(self):
        self.dp._enqueue_request("metadata", None, (1, "usb", 42), None)
        self.assertFalse(self.dp.queue.empty())
        item = self.dp.queue.get_nowait()
        self.assertEqual(item[0], "metadata")
        self.assertEqual(item[2], (1, "usb", 42))
        self.assertEqual(item[-1], self.dp.request_retry_count)


class DataProviderHandleRequestTestCase(unittest.TestCase):
    def setUp(self):
        self.dp = _make_provider()
        self.dp.pdb.handle_request = MagicMock(return_value=None)
        self.dp.dbc.handle_request = MagicMock(return_value=None)

    def test_cache_hit_skips_pdb_and_dbc(self):
        store = MagicMock(spec=DataStore)
        store.__contains__ = MagicMock(return_value=True)
        store.__getitem__ = MagicMock(return_value="cached")
        self.dp._handle_request("metadata", store, (1, "usb", 1), None)
        self.dp.pdb.handle_request.assert_not_called()
        self.dp.dbc.handle_request.assert_not_called()

    def test_store_miss_uses_pdb(self):
        self.dp.pdb.handle_request.return_value = {"title": "Track A"}
        store = MagicMock(spec=DataStore)
        store.__contains__ = MagicMock(return_value=False)
        store.__getitem__ = MagicMock(return_value=None)
        cb = MagicMock()
        self.dp._handle_request("metadata", store, (1, "usb", 1), cb)
        self.dp.pdb.handle_request.assert_called_once()
        self.dp.dbc.handle_request.assert_not_called()
        cb.assert_called_once()

    def test_pdb_fatal_falls_through_to_dbc(self):
        self.dp.pdb.handle_request.side_effect = FatalQueryError("pdb broken")
        self.dp.dbc.handle_request.return_value = {"title": "From DBC"}
        cb = MagicMock()
        self.dp._handle_request("metadata", None, (1, "usb", 1), cb)
        self.dp.dbc.handle_request.assert_called_once()
        cb.assert_called_once()

    def test_pdb_fatal_dbc_disabled_reraises(self):
        self.dp.pdb.handle_request.side_effect = FatalQueryError("pdb broken")
        self.dp.dbc_enabled = False
        with self.assertRaises(FatalQueryError):
            self.dp._handle_request("metadata", None, (1, "usb", 1), None)

    def test_all_none_raises_fatal(self):
        self.dp.pdb.handle_request.return_value = None
        self.dp.dbc.handle_request.return_value = None
        with self.assertRaises(FatalQueryError):
            self.dp._handle_request("metadata", None, (1, "usb", 1), None)

    def test_metadata_stored_in_client(self):
        meta = {"title": "My Track", "artist": "DJ X"}
        self.dp.pdb.handle_request.return_value = meta
        self.dp._handle_request("metadata", None, (1, "usb", 42), None)
        self.dp.prodj.cl.storeMetadataByLoadedTrack.assert_called_once_with(
            1, "usb", 42, meta
        )

    def test_non_metadata_does_not_store_in_client(self):
        self.dp.pdb.handle_request.return_value = b"\x00\x01"
        self.dp._handle_request("waveform", None, (1, "usb", 42), None)
        self.dp.prodj.cl.storeMetadataByLoadedTrack.assert_not_called()

    def test_reply_saved_to_store(self):
        reply = {"title": "Track"}
        self.dp.pdb.handle_request.return_value = reply
        store = MagicMock(spec=DataStore)
        store.__contains__ = MagicMock(return_value=False)
        store.__getitem__ = MagicMock(return_value=None)
        self.dp._handle_request("metadata", store, (1, "usb", 1), None)
        store.__setitem__.assert_called_once_with((1, "usb", 1), reply)

    def test_callback_receives_reply(self):
        reply = {"title": "Track"}
        self.dp.pdb.handle_request.return_value = reply
        cb = MagicMock()
        self.dp._handle_request("metadata", None, (1, "usb", 99), cb)
        cb.assert_called_once_with("metadata", 1, "usb", 99, reply)

    def test_pdb_disabled_goes_straight_to_dbc(self):
        self.dp.pdb_enabled = False
        self.dp.dbc.handle_request.return_value = {"title": "DBC Only"}
        self.dp._handle_request("metadata", None, (1, "usb", 1), None)
        self.dp.pdb.handle_request.assert_not_called()
        self.dp.dbc.handle_request.assert_called_once()


def _call_retry(dp, req) -> None:
    """Call _retry_request whether it is sync (pyproject) or async (asyncio branch)."""
    result = dp._retry_request(req)
    if inspect.iscoroutine(result):
        asyncio.run(result)


def _requeue_args(queue) -> tuple:
    """Return the tuple re-enqueued via put() or put_nowait()."""
    if queue.put.called:
        return queue.put.call_args[0][0]
    return queue.put_nowait.call_args[0][0]


def _was_requeued(queue) -> bool:
    return queue.put.called or queue.put_nowait.called


class DataProviderRetryTestCase(unittest.TestCase):
    def setUp(self):
        self.dp = _make_provider()
        self.dp.queue = MagicMock()

    def _request(self, req_type: str = "metadata", retries: int = 2) -> tuple:
        return (req_type, None, (1, "usb", 1), None, retries)

    def test_retry_decrements_count_and_requeues(self):
        _call_retry(self.dp, self._request(retries=2))
        self.assertTrue(_was_requeued(self.dp.queue))
        self.assertEqual(_requeue_args(self.dp.queue)[-1], 1)

    def test_retry_at_zero_does_not_requeue(self):
        _call_retry(self.dp, self._request(retries=0))
        self.assertFalse(_was_requeued(self.dp.queue))

    def test_color_waveform_retries_as_waveform(self):
        _call_retry(self.dp, self._request(req_type="color_waveform", retries=1))
        self.assertEqual(_requeue_args(self.dp.queue)[0], "waveform")

    def test_color_preview_waveform_retries_as_preview_waveform(self):
        _call_retry(self.dp, self._request(req_type="color_preview_waveform", retries=1))
        self.assertEqual(_requeue_args(self.dp.queue)[0], "preview_waveform")


class DataProviderCleanupTestCase(unittest.TestCase):
    def setUp(self):
        self.dp = _make_provider()

    def test_cleanup_calls_all_stores(self):
        stores = [
            self.dp.metadata_store,
            self.dp.artwork_store,
            self.dp.waveform_store,
            self.dp.preview_waveform_store,
            self.dp.color_waveform_store,
            self.dp.color_preview_waveform_store,
            self.dp.beatgrid_store,
        ]
        for s in stores:
            s.removeByPlayerSlot = MagicMock()
        self.dp.pdb.cleanup_stores_from_changed_media = MagicMock()
        self.dp.cleanup_stores_from_changed_media(2, "usb")
        for s in stores:
            s.removeByPlayerSlot.assert_called_once_with(2, "usb")
        self.dp.pdb.cleanup_stores_from_changed_media.assert_called_once_with(2, "usb")
