import asyncio
import logging
import time
from concurrent.futures import Future

from .packets_nfs import RpcMsg


class ReceiveTimeout(Exception):
    pass


class RpcReceiver:
    def __init__(self) -> None:
        self.requests: dict = {}
        self.request_timeout = 10
        self.recv_size = 4096
        self._timeout_task: asyncio.Task | None = None

    def addCall(self, xid: int) -> Future:
        if xid in self.requests:
            raise RuntimeError(f"Download xid {xid} already taken")
        future: Future = Future()
        self.requests[xid] = (future, time.time())
        return future

    def start(self) -> None:
        self._timeout_task = asyncio.get_running_loop().create_task(self._check_timeouts_loop())

    def stop(self) -> None:
        if self._timeout_task:
            self._timeout_task.cancel()
            self._timeout_task = None
        if self.requests:
            logging.warning("stopped but still %d requests in queue", len(self.requests))

    async def _check_timeouts_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(1)
                self._check_timeouts()
        except asyncio.CancelledError:
            pass

    def socketRead(self, sock) -> None:
        self._handle_received_data(sock.recv(self.recv_size))

    def _handle_received_data(self, data: bytes) -> None:
        if len(data) == 0:
            logging.error("BUG: no data received!")
            return

        try:
            rpcreply = RpcMsg.parse(data)
        except Exception as e:
            logging.warning("Failed to parse RPC reply: %s", e)
            return

        if rpcreply.xid not in self.requests:
            logging.warning("Ignoring unknown RPC XID %d", rpcreply.xid)
            return
        result_future, _ = self.requests.pop(rpcreply.xid)

        if rpcreply.content.reply_stat != "accepted":
            result_future.set_exception(RuntimeError("RPC call denied: " + rpcreply.content.reject_stat))
            return
        if rpcreply.content.content.accept_stat != "success":
            result_future.set_exception(RuntimeError("RPC call unsuccessful: " + rpcreply.content.content.accept_stat))
            return

        result_future.set_result(rpcreply.content.content.content)

    def _check_timeouts(self) -> None:
        deadline = time.time() - self.request_timeout
        for xid, (future, started_at) in list(self.requests.items()):
            if started_at < deadline:
                logging.warning("Removing XID %d which has timed out", xid)
                future.set_exception(ReceiveTimeout(f"Request timed out after {self.request_timeout} seconds"))
                del self.requests[xid]
