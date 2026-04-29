import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from prodj.network.nfsclient import NfsClient


class NfsClientTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.nc = NfsClient(None)

    async def test_buffer_download_enqueues(self):
        with patch.object(self.nc, "openSockets"), patch.object(self.nc, "closeSockets"):
            self.nc.handle_download = AsyncMock(return_value=b"data")
            self.nc.start()
            result = await asyncio.to_thread(self.nc.enqueue_buffer_download, "1.1.1.1", "usb", "/folder/file")
            self.nc.stop()
        self.assertEqual(result, b"data")
        self.nc.handle_download.assert_awaited_once()
