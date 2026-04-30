import time
import unittest
from unittest.mock import patch

from prodj.data.datastore import DataStore


class DataStoreTestCase(unittest.TestCase):
    def setUp(self):
        # Prevent GC thread (pyproject) or asyncio task (asyncio branch) from starting.
        self.patcher = patch.object(DataStore, 'start')
        self.patcher.start()
        self.store = DataStore(size_limit=3, gc_interval=30)

    def tearDown(self):
        self.patcher.stop()

    def test_set_and_get(self):
        self.store[(1, 'usb', 100)] = 'track_a'
        self.assertEqual(self.store[(1, 'usb', 100)], 'track_a')

    def test_overwrite(self):
        self.store[(1, 'usb', 100)] = 'track_a'
        self.store[(1, 'usb', 100)] = 'track_b'
        self.assertEqual(self.store[(1, 'usb', 100)], 'track_b')

    def test_contains(self):
        self.assertNotIn((1, 'usb', 100), self.store)
        self.store[(1, 'usb', 100)] = 'data'
        self.assertIn((1, 'usb', 100), self.store)

    def test_lru_eviction_removes_oldest(self):
        self.store[(1, 'usb', 1)] = 'a'
        time.sleep(0.01)
        self.store[(1, 'usb', 2)] = 'b'
        time.sleep(0.01)
        self.store[(1, 'usb', 3)] = 'c'
        time.sleep(0.01)
        # Re-access item 1 to make it the most recently used.
        _ = self.store[(1, 'usb', 1)]
        time.sleep(0.01)
        # Add a 4th item — over size_limit=3.
        self.store[(1, 'usb', 4)] = 'd'
        self.store.gc()
        # Item 2 is the oldest unaccessed entry and should be evicted.
        self.assertNotIn((1, 'usb', 2), self.store)
        self.assertIn((1, 'usb', 1), self.store)
        self.assertIn((1, 'usb', 3), self.store)
        self.assertIn((1, 'usb', 4), self.store)

    def test_no_eviction_under_limit(self):
        self.store[(1, 'usb', 1)] = 'a'
        self.store[(1, 'usb', 2)] = 'b'
        self.store.gc()
        self.assertIn((1, 'usb', 1), self.store)
        self.assertIn((1, 'usb', 2), self.store)

    def test_remove_by_player_slot_removes_matching(self):
        self.store[(1, 'usb', 100)] = 'a'
        self.store[(1, 'usb', 200)] = 'b'
        self.store.removeByPlayerSlot(1, 'usb')
        self.assertNotIn((1, 'usb', 100), self.store)
        self.assertNotIn((1, 'usb', 200), self.store)

    def test_remove_by_player_slot_leaves_others(self):
        self.store[(1, 'usb', 100)] = 'a'
        self.store[(2, 'usb', 100)] = 'b'
        self.store[(1, 'sd', 100)] = 'c'
        self.store.removeByPlayerSlot(1, 'usb')
        self.assertIn((2, 'usb', 100), self.store)
        self.assertIn((1, 'sd', 100), self.store)
