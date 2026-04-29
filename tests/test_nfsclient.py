import unittest
from unittest.mock import AsyncMock, patch

from prodj.network.nfsclient import NfsClient

class NfsClientTestCase(unittest.TestCase):
    def setUp(self):
        self.nc = NfsClient(None)

    def tearDown(self):
        if self.nc.loop.is_running():
            self.nc.stop()

    @patch('socket.socket')
    def test_buffer_download_enqueues(self, mock_socket):
        mock_socket.return_value.bind.return_value = None
        self.nc.handle_download = AsyncMock(return_value=b"data")
        self.nc.start()
        result = self.nc.enqueue_buffer_download("1.1.1.1", "usb", "/folder/file")
        self.nc.stop()
        self.assertEqual(result, b"data")
        self.nc.handle_download.assert_awaited_once()
