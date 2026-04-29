import asyncio
import logging
import os
import socket
from construct import Aligned, GreedyBytes

from .packets_nfs import (
    getNfsCallStruct, getNfsResStruct,
    MountMntArgs, MountMntRes, MountVersion,
    NfsVersion, PortmapArgs, PortmapPort, PortmapVersion, PortmapRes,
    RpcMsg,
)
from .rpcreceiver import RpcReceiver
from .nfsdownload import NfsDownload, generic_file_download_done_callback


class NfsClient:
    def __init__(self, prodj) -> None:
        self.prodj = prodj
        self.loop: asyncio.AbstractEventLoop | None = None
        self.receiver = RpcReceiver()

        self.rpc_auth_stamp = 0xdeadbeef
        self.rpc_sock: socket.socket | None = None
        self.xid = 1
        self.default_download_directory = "./downloads/"
        self.export_by_slot = {
            "sd": "/B/",
            "usb": "/C/",
        }

        self.setDownloadChunkSize(1280)

    def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.openSockets()
        self.receiver.start()

    def stop(self) -> None:
        self.receiver.stop()
        self.closeSockets()

    def openSockets(self) -> None:
        self.rpc_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rpc_sock.bind(("0.0.0.0", 0))
        self.loop.add_reader(self.rpc_sock, self.receiver.socketRead, self.rpc_sock)

    def closeSockets(self) -> None:
        if self.rpc_sock is not None:
            self.loop.remove_reader(self.rpc_sock)
            self.rpc_sock.close()
            self.rpc_sock = None

    def setDownloadChunkSize(self, chunk_size: int) -> None:
        self.download_chunk_size = chunk_size
        self.receiver.recv_size = chunk_size + 160

    def getXid(self) -> int:
        self.xid += 1
        return self.xid

    async def RpcCall(self, host, prog, vers, proc, data):
        rpccall = {
            "xid": self.getXid(),
            "type": "call",
            "content": {
                "prog": prog,
                "proc": proc,
                "vers": vers,
                "cred": {
                    "flavor": "unix",
                    "content": {"stamp": self.rpc_auth_stamp},
                },
                "verf": {"flavor": "null", "content": None},
            },
        }
        rpcdata = RpcMsg.build(rpccall)
        payload = Aligned(4, GreedyBytes).build(data)
        future_reply = asyncio.wrap_future(self.receiver.addCall(rpccall["xid"]))
        self.rpc_sock.sendto(rpcdata + payload, host)
        return await future_reply

    async def PortmapCall(self, ip, proc, data):
        return await self.RpcCall((ip, PortmapPort), "portmap", PortmapVersion, proc, data)

    async def PortmapGetPort(self, ip, prog, vers, prot):
        call = {"prog": prog, "vers": vers, "prot": prot}
        reply = await self.PortmapCall(ip, "getport", PortmapArgs.build(call))
        port = PortmapRes.parse(reply)
        if port == 0:
            raise RuntimeError("PortmapGetPort failed: Program not available")
        return port

    async def MountMnt(self, host, path):
        reply = await self.RpcCall(host, "mount", MountVersion, "mnt", MountMntArgs.build(path))
        result = MountMntRes.parse(reply)
        if result.status != 0:
            raise RuntimeError("MountMnt failed with error {}".format(result.status))
        return result.fhandle

    async def NfsCall(self, host, proc, data):
        nfsdata = getNfsCallStruct(proc).build(data)
        reply = await self.RpcCall(host, "nfs", NfsVersion, proc, nfsdata)
        nfsreply = getNfsResStruct(proc).parse(reply)
        if nfsreply.status != "ok":
            raise RuntimeError("NFS call failed: " + nfsreply.status)
        return nfsreply.content

    async def NfsLookup(self, host, name, fhandle):
        return await self.NfsCall(host, "lookup", {"fhandle": fhandle, "name": name})

    async def NfsLookupPath(self, ip, mount_handle, path):
        tree = filter(None, path.split("/"))
        for item in tree:
            logging.debug("looking up \"%s\"", item)
            nfsreply = await self.NfsLookup(ip, item, mount_handle)
            mount_handle = nfsreply["fhandle"]
        return nfsreply

    async def NfsReadData(self, host, fhandle, offset, size):
        return await self.NfsCall(host, "read", {
            "fhandle": fhandle,
            "offset": offset,
            "count": size,
            "totalcount": 0,
        })

    def enqueue_download(self, ip, slot, src_path, dst_path=None, sync=False):
        """Submit a download. Safe to call from any thread."""
        logging.debug("enqueueing download of %s from %s", src_path, ip)
        future = asyncio.run_coroutine_threadsafe(
            self.handle_download(ip, slot, src_path, dst_path), self.loop)
        if sync:
            return future.result(timeout=30)
        return future

    def enqueue_buffer_download(self, ip, slot, src_path):
        """Download and return file contents as bytes. Blocks the calling thread."""
        future = self.enqueue_download(ip, slot, src_path)
        try:
            return future.result(timeout=30)
        except RuntimeError as e:
            logging.warning("returning empty buffer because: %s", e)
            return None

    def enqueue_download_from_mount_info(self, request, player_number, slot, id_list, mount_info):
        if request != "mount_info" or "mount_path" not in mount_info:
            logging.error("not enqueueing non-mount_info request")
            return
        c = self.prodj.cl.getClient(player_number)
        if c is None:
            logging.error("player %d unknown", player_number)
            return
        src_path = mount_info["mount_path"]
        dst_path = self.default_download_directory + os.path.split(src_path)[1]
        future = self.enqueue_download(c.ip_addr, slot, src_path, dst_path)
        future.add_done_callback(generic_file_download_done_callback)
        return future

    async def handle_download(self, ip, slot, src_path, dst_path):
        logging.info("handling download of %s@%s:%s to %s", ip, slot, src_path, dst_path)
        if slot not in self.export_by_slot:
            raise RuntimeError("Unable to download from slot %s", slot)
        export = self.export_by_slot[slot]

        mount_port = await self.PortmapGetPort(ip, "mount", MountVersion, "udp")
        logging.debug("mount port of player %s: %d", ip, mount_port)

        nfs_port = await self.PortmapGetPort(ip, "nfs", NfsVersion, "udp")
        logging.debug("nfs port of player %s: %d", ip, nfs_port)

        mount_handle = await self.MountMnt((ip, mount_port), export)
        download = NfsDownload(self, (ip, nfs_port), mount_handle, src_path)
        if dst_path is not None:
            download.setFilename(dst_path)

        return await download.start()
