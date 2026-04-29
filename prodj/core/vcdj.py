import asyncio
from ipaddress import IPv4Network
from construct import byte2int
import logging
import traceback

from ..network import packets


class Vcdj:
    def __init__(self, prodj) -> None:
        self.prodj = prodj
        self.player_number = 5
        self.model = "Virtual CDJ"
        self.packet_interval = 1.5
        self._task: asyncio.Task | None = None
        self.ip_addr = ""
        self.mac_addr = ""
        self.broadcast_addr = ""

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._run())

    def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

    def set_interface_data(self, ip: str, netmask: str, mac: str) -> None:
        self.ip_addr = ip
        self.mac_addr = mac
        n = IPv4Network(ip + "/" + netmask, strict=False)
        self.broadcast_addr = str(n.broadcast_address)

    async def _run(self) -> None:
        logging.info("Starting virtual cdj with player number %d", self.player_number)
        try:
            while True:
                self.send_keepalive_packet()
                await asyncio.sleep(self.packet_interval)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logging.critical("Exception in vcdj._run: %s\n%s", str(e), traceback.format_exc())

    def send_keepalive_packet(self) -> None:
        if not self.ip_addr or not self.mac_addr:
            return
        data = {
            "type": "type_status",
            "subtype": "stype_status",
            "model": self.model,
            "content": {
                "player_number": self.player_number,
                "ip_addr": self.ip_addr,
                "mac_addr": self.mac_addr,
            },
        }
        raw = packets.KeepAlivePacket.build(data)
        self.prodj.keepalive_transport.sendto(raw, (self.broadcast_addr, self.prodj.keepalive_port))

    def query_link_info(self, player_number: int, slot: str) -> None:
        cl = self.prodj.cl.getClient(player_number)
        if cl is None:
            logging.warning("Failed to get player %d", player_number)
            return
        slot_id = byte2int(packets.PlayerSlot.build(slot))
        cmd = {
            "type": "link_query",
            "model": self.model,
            "player_number": self.player_number,
            "extra": {"source_ip": self.ip_addr},
            "content": {
                "remote_player_number": player_number,
                "slot": slot_id,
            },
        }
        data = packets.StatusPacket.build(cmd)
        logging.debug("sending link info query to %s", cl.ip_addr)
        self.prodj.status_transport.sendto(data, (cl.ip_addr, self.prodj.status_port))

    def command_load_track(self, player_number: int, load_player_number: int, load_slot: str, load_track_id: int) -> None:
        cl = self.prodj.cl.getClient(player_number)
        if cl is None:
            logging.warning("Failed to get player %d", player_number)
            return
        load_slot_id = byte2int(packets.PlayerSlot.build(load_slot))
        cmd = {
            "type": "load_cmd",
            "model": self.model,
            "player_number": self.player_number,
            "extra": None,
            "content": {
                "load_player_number": load_player_number,
                "load_slot": load_slot_id,
                "load_track_id": load_track_id,
            },
        }
        data = packets.StatusPacket.build(cmd)
        logging.debug("send load packet to %s struct %s", cl.ip_addr, str(cmd))
        self.prodj.status_transport.sendto(data, (cl.ip_addr, self.prodj.status_port))

    def command_fader_start_single(self, player_number: int, start: bool = True) -> None:
        player_commands = ["ignore"] * 4
        player_commands[player_number - 1] = "start" if start else "stop"
        self.command_fader_start(player_commands)

    def command_fader_start(self, player_commands: list) -> None:
        cmd = {
            "type": "type_fader_start",
            "subtype": "stype_fader_start",
            "model": self.model,
            "player_number": self.player_number,
            "content": {"player": player_commands},
        }
        data = packets.BeatPacket.build(cmd)
        self.prodj.beat_transport.sendto(data, (self.broadcast_addr, self.prodj.beat_port))
