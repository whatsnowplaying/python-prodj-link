import asyncio
import logging
from enum import Enum

from .clientlist import ClientList
from .vcdj import Vcdj
from ..data.dataprovider import DataProvider
from ..network.nfsclient import NfsClient
from ..network.ip import guess_own_iface
from ..network import packets
from ..network import packets_dump


class OwnIpStatus(Enum):
    notNeeded = 1
    waiting = 2
    acquired = 3


class _UdpProtocol(asyncio.DatagramProtocol):
    """Thin asyncio DatagramProtocol that dispatches datagrams to a handler."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        self._handler(data, addr)

    def error_received(self, exc: Exception) -> None:
        logging.warning("UDP error: %s", exc)


class ProDj:
    def __init__(self) -> None:
        self.cl = ClientList(self)
        self.data = DataProvider(self)
        self.vcdj = Vcdj(self)
        self.nfs = NfsClient(self)

        self.keepalive_ip = "0.0.0.0"
        self.keepalive_port = 50000
        self.beat_ip = "0.0.0.0"
        self.beat_port = 50001
        self.status_ip = "0.0.0.0"
        self.status_port = 50002

        self.need_own_ip = OwnIpStatus.notNeeded
        self.own_ip = None

        self.keepalive_transport: asyncio.DatagramTransport | None = None
        self.beat_transport: asyncio.DatagramTransport | None = None
        self.status_transport: asyncio.DatagramTransport | None = None
        self._gc_task: asyncio.Task | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()

        keepalive_transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(self.handle_keepalive_packet),
            local_addr=(self.keepalive_ip, self.keepalive_port),
            allow_broadcast=True,
        )
        self.keepalive_transport = keepalive_transport
        logging.info("Listening on %s:%d for keepalive packets", self.keepalive_ip, self.keepalive_port)

        beat_transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(self.handle_beat_packet),
            local_addr=(self.beat_ip, self.beat_port),
            allow_broadcast=True,
        )
        self.beat_transport = beat_transport
        logging.info("Listening on %s:%d for beat packets", self.beat_ip, self.beat_port)

        status_transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(self.handle_status_packet),
            local_addr=(self.status_ip, self.status_port),
        )
        self.status_transport = status_transport
        logging.info("Listening on %s:%d for status packets", self.status_ip, self.status_port)

        self.data.start()
        self.nfs.start()
        self._gc_task = loop.create_task(self._gc_loop())

    async def stop(self) -> None:
        self.vcdj_disable()
        self.nfs.stop()
        self.data.stop()
        if self._gc_task:
            self._gc_task.cancel()
            self._gc_task = None
        for transport in (self.keepalive_transport, self.beat_transport, self.status_transport):
            if transport:
                transport.close()
        self.keepalive_transport = None
        self.beat_transport = None
        self.status_transport = None

    async def _gc_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(1)
                self.cl.gc()
        except asyncio.CancelledError:
            pass

    def vcdj_set_player_number(self, vcdj_player_number: int = 5) -> None:
        logging.info("Player number set to %d", vcdj_player_number)
        self.vcdj.player_number = vcdj_player_number

    def vcdj_enable(self) -> None:
        self.vcdj_set_iface()
        self.vcdj.start()

    def vcdj_disable(self) -> None:
        self.vcdj.stop()

    def vcdj_set_iface(self) -> None:
        if self.own_ip is not None:
            self.vcdj.set_interface_data(*self.own_ip[1:4])

    def handle_keepalive_packet(self, data: bytes, addr) -> None:
        try:
            packet = packets.KeepAlivePacket.parse(data)
        except Exception as e:
            logging.warning("Failed to parse keepalive packet from %s, %d bytes: %s", addr, len(data), e)
            packets_dump.dump_packet_raw(data)
            return
        if packet["type"] in ["type_ip", "type_status", "type_change"]:
            self.cl.eatKeepalive(packet)
        if self.own_ip is None and len(self.cl.getClientIps()) > 0:
            self.own_ip = guess_own_iface(self.cl.getClientIps())
            if self.own_ip is not None:
                logging.info("Guessed own interface %s ip %s mask %s mac %s", *self.own_ip)
                self.vcdj_set_iface()
        packets_dump.dump_keepalive_packet(packet)

    def handle_beat_packet(self, data: bytes, addr) -> None:
        try:
            packet = packets.BeatPacket.parse(data)
        except Exception as e:
            logging.warning("Failed to parse beat packet from %s, %d bytes: %s", addr, len(data), e)
            packets_dump.dump_packet_raw(data)
            return
        if packet["type"] in ["type_beat", "type_absolute_position", "type_mixer"]:
            self.cl.eatBeat(packet)
        packets_dump.dump_beat_packet(packet)

    def handle_status_packet(self, data: bytes, addr) -> None:
        try:
            packet = packets.StatusPacket.parse(data)
        except Exception as e:
            logging.warning("Failed to parse status packet from %s, %d bytes: %s", addr, len(data), e)
            packets_dump.dump_packet_raw(data)
            return
        self.cl.eatStatus(packet)
        packets_dump.dump_status_packet(packet)

    def set_client_keepalive_callback(self, cb=None) -> None:
        self.cl.client_keepalive_callback = cb

    def set_client_change_callback(self, cb=None) -> None:
        self.cl.client_change_callback = cb

    def set_media_change_callback(self, cb=None) -> None:
        self.cl.media_change_callback = cb
