import time
import unittest
from unittest.mock import MagicMock

from prodj.core.clientlist import Client, ClientList


class _NS(dict):
    """Dict subclass with attribute access — mimics construct.Container."""
    def __getattr__(self, key: str):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key)

    def __setattr__(self, key: str, val) -> None:
        self[key] = val


def _flags(is_nxs_gw: bool = False) -> _NS:
    return _NS(is_nxs_gw=is_nxs_gw)


def _keepalive(
    pkt_type: str = "type_ip",
    ip: str = "1.2.3.4",
    mac: str = "aa:bb:cc:dd:ee:ff",
    player_number: int = 1,
    model: str = "CDJ-2000NXS2",
    is_nxs_gw: bool = False,
) -> _NS:
    return _NS(
        type=pkt_type,
        model=model,
        content=_NS(
            ip_addr=ip,
            mac_addr=mac,
            player_number=player_number,
            flags=_flags(is_nxs_gw=is_nxs_gw),
        ),
    )


def _status_cdj(
    player_number: int = 1,
    bpm: float = 128.0,
    physical_pitch: float = 1.0,
    beat: int = 1,
    beat_count: int = 1,
    play_state: str = "playing",
    actual_pitch: float = 1.0,
    cue_distance: int = 0,
    usb_state: str = "not_loaded",
    sd_state: str = "not_loaded",
    track_id: int = 0,
    loaded_player_number: int = 0,
    loaded_slot: str = "empty",
    track_analyze_type: str = "unknown",
    track_number: int = 0,
    firmware: str = "1.00",
) -> _NS:
    return _NS(
        type="cdj",
        player_number=player_number,
        content=_NS(
            bpm=bpm,
            physical_pitch=physical_pitch,
            beat=beat,
            beat_count=beat_count,
            play_state=play_state,
            actual_pitch=actual_pitch,
            cue_distance=cue_distance,
            usb_state=usb_state,
            sd_state=sd_state,
            track_id=track_id,
            loaded_player_number=loaded_player_number,
            loaded_slot=loaded_slot,
            track_analyze_type=track_analyze_type,
            track_number=track_number,
            firmware=firmware,
            state={"on_air": False, "sync": False, "master": False, "play": True},
        ),
    )


def _beat_mixer(ch_on_air: list[int] | None = None) -> _NS:
    if ch_on_air is None:
        ch_on_air = [0, 0, 0, 0]
    return _NS(
        type="type_mixer",
        player_number=33,
        content=_NS(ch_on_air=ch_on_air),
    )


def _beat_packet(
    player_number: int = 1,
    pitch: float = 1.0,
    bpm: float = 128.0,
    beat: int = 4,
) -> _NS:
    return _NS(
        type="type_beat",
        player_number=player_number,
        content=_NS(pitch=pitch, bpm=bpm, beat=beat),
    )


def _make_prodj() -> MagicMock:
    prodj = MagicMock()
    prodj.data.beatgrid_store = {}
    return prodj


class ClientListKeepaliveTestCase(unittest.TestCase):
    def setUp(self):
        self.prodj = _make_prodj()
        self.cl = ClientList(self.prodj)
        self.cl.client_keepalive_callback = MagicMock()
        self.cl.client_change_callback = MagicMock()

    def test_new_client_added(self):
        self.cl.eatKeepalive(_keepalive(player_number=1, ip="1.2.3.4"))
        self.assertEqual(len(self.cl), 1)
        c = self.cl.getClient(1)
        self.assertIsNotNone(c)
        self.assertEqual(c.ip_addr, "1.2.3.4")
        self.cl.client_keepalive_callback.assert_called_once_with(1)

    def test_nxs_gw_type_ip_filtered(self):
        self.cl.eatKeepalive(_keepalive(pkt_type="type_ip", is_nxs_gw=True))
        self.assertEqual(len(self.cl), 0)
        self.cl.client_keepalive_callback.assert_not_called()

    def test_nxs_gw_type_status_filtered(self):
        self.cl.eatKeepalive(_keepalive(pkt_type="type_status", is_nxs_gw=True))
        self.assertEqual(len(self.cl), 0)

    def test_conflicting_player_number_ignored(self):
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=1))
        self.cl.eatKeepalive(_keepalive(ip="5.6.7.8", player_number=1))
        self.assertEqual(len(self.cl), 1)
        self.assertIsNone(self.cl.getClient(1).ip_addr == "5.6.7.8" or None)
        self.assertEqual(self.cl.getClient(1).ip_addr, "1.2.3.4")

    def test_existing_client_ttl_refreshed(self):
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=1))
        c = self.cl.getClient(1)
        old_ttl = c.ttl
        time.sleep(0.01)
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=1))
        self.assertEqual(len(self.cl), 1)
        self.assertGreater(c.ttl, old_ttl)

    def test_player_number_change_fires_callbacks(self):
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=1))
        self.cl.client_keepalive_callback.reset_mock()
        self.cl.client_change_callback.reset_mock()
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=2))
        self.assertEqual(self.cl.getClient(2).player_number, 2)
        self.cl.client_keepalive_callback.assert_called()
        self.cl.client_change_callback.assert_called()


class ClientListBeatTestCase(unittest.TestCase):
    def setUp(self):
        self.prodj = _make_prodj()
        self.cl = ClientList(self.prodj)
        self.cl.client_change_callback = MagicMock()
        # pre-seed two CDJ clients and one mixer
        for ip, player in [("1.2.3.1", 1), ("1.2.3.2", 2), ("1.2.3.33", 33)]:
            self.cl.eatKeepalive(_keepalive(ip=ip, player_number=player))

    def test_beat_unknown_client_ignored(self):
        self.cl.client_change_callback.reset_mock()
        self.cl.eatBeat(_beat_packet(player_number=99))
        self.cl.client_change_callback.assert_not_called()

    def test_beat_mixer_updates_on_air(self):
        self.cl.client_change_callback.reset_mock()
        pkt = _beat_mixer(ch_on_air=[1, 0, 1, 0])
        self.cl.eatBeat(pkt)
        self.assertTrue(self.cl.getClient(1).on_air)
        self.assertFalse(self.cl.getClient(2).on_air)
        self.cl.client_change_callback.assert_called()

    def test_beat_mixer_no_change_no_callback(self):
        self.cl.eatBeat(_beat_mixer(ch_on_air=[0, 0, 0, 0]))
        self.cl.client_change_callback.reset_mock()
        self.cl.eatBeat(_beat_mixer(ch_on_air=[0, 0, 0, 0]))
        self.cl.client_change_callback.assert_not_called()

    def test_beat_type_beat_updates_bpm_pitch_beat(self):
        self.cl.client_change_callback.reset_mock()
        pkt = _beat_packet(player_number=1, bpm=130.0, pitch=1.05, beat=3)
        self.cl.eatBeat(pkt)
        c = self.cl.getClient(1)
        self.assertEqual(c.bpm, 130.0)
        self.assertAlmostEqual(c.actual_pitch, 1.05)
        self.assertEqual(c.beat, 3)
        self.cl.client_change_callback.assert_called_with(1)

    def test_beat_type_beat_skipped_after_status_received(self):
        c = self.cl.getClient(1)
        c.status_packet_received = True
        c.bpm = 128.0
        self.cl.client_change_callback.reset_mock()
        self.cl.eatBeat(_beat_packet(player_number=1, bpm=130.0))
        self.assertEqual(c.bpm, 128.0)
        self.cl.client_change_callback.assert_not_called()


class ClientListStatusTestCase(unittest.TestCase):
    def setUp(self):
        self.prodj = _make_prodj()
        self.cl = ClientList(self.prodj)
        self.cl.client_change_callback = MagicMock()
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.4", player_number=1))
        self.cl.client_change_callback.reset_mock()

    def test_status_unknown_type_ignored(self):
        pkt = _NS(type="unknown", player_number=1)
        self.cl.eatStatus(pkt)
        self.cl.client_change_callback.assert_not_called()

    def test_status_unknown_client_ignored(self):
        pkt = _status_cdj(player_number=99)
        self.cl.eatStatus(pkt)
        self.cl.client_change_callback.assert_not_called()

    def test_status_bpm_change_fires_callback(self):
        self.cl.eatStatus(_status_cdj(player_number=1, bpm=140.0))
        c = self.cl.getClient(1)
        self.assertEqual(c.bpm, 140.0)
        self.cl.client_change_callback.assert_called_with(1)

    def test_status_no_change_no_callback(self):
        self.cl.eatStatus(_status_cdj(player_number=1, bpm=128.0))
        self.cl.client_change_callback.reset_mock()
        self.cl.eatStatus(_status_cdj(player_number=1, bpm=128.0))
        self.cl.client_change_callback.assert_not_called()

    def test_status_track_id_change_clears_metadata_and_requests_data(self):
        c = self.cl.getClient(1)
        c.metadata = {"title": "Old Track"}
        self.cl.eatStatus(_status_cdj(
            player_number=1,
            track_id=42,
            loaded_slot="usb",
            track_analyze_type="rekordbox",
        ))
        self.assertIsNone(c.metadata)
        self.assertEqual(c.track_id, 42)
        self.prodj.data.get_metadata.assert_called_once()
        self.prodj.data.get_beatgrid.assert_called_once()

    def test_status_track_id_zero_no_data_requests(self):
        self.cl.eatStatus(_status_cdj(
            player_number=1,
            track_id=0,
            loaded_slot="usb",
            track_analyze_type="rekordbox",
        ))
        self.prodj.data.get_beatgrid.assert_not_called()

    def test_status_usb_state_change_triggers_media_changed(self):
        c = self.cl.getClient(1)
        self.cl.eatStatus(_status_cdj(player_number=1, usb_state="loaded"))
        self.prodj.data.cleanup_stores_from_changed_media.assert_called_with(1, "usb")


class ClientListGcTestCase(unittest.TestCase):
    def setUp(self):
        self.prodj = _make_prodj()
        self.cl = ClientList(self.prodj)
        self.cl.client_change_callback = MagicMock()

    def test_gc_removes_expired_client(self):
        self.cl.eatKeepalive(_keepalive(player_number=1))
        c = self.cl.getClient(1)
        c.ttl = time.time() - 10  # force expiry
        self.cl.gc()
        self.assertEqual(len(self.cl), 0)
        self.cl.client_change_callback.assert_called_with(1)

    def test_gc_keeps_active_client(self):
        self.cl.eatKeepalive(_keepalive(player_number=1))
        self.cl.gc()
        self.assertEqual(len(self.cl), 1)

    def test_gc_mixed_removes_only_expired(self):
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.1", player_number=1))
        self.cl.eatKeepalive(_keepalive(ip="1.2.3.2", player_number=2))
        self.cl.getClient(1).ttl = time.time() - 10
        self.cl.gc()
        self.assertIsNone(self.cl.getClient(1))
        self.assertIsNotNone(self.cl.getClient(2))
