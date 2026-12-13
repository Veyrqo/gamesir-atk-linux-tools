"""A pad that can't be reached (out of range, off, docked, not answering)
takes its unsaved edits with it: they are dropped, and the pages lock until it
is back and read again (Mehmet, 2026-12-13). A running Save keeps them."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QGuiApplication
from atk_bridge import AtkBridge
from bridge import GamesirBridge
from gs_state import state


class AtkUnreachableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def bridge(self):
        b = AtkBridge(start=False)
        b.reloadSettings = lambda: None     # an answering pad would be read: no device here
        b._start_reader = lambda: None      # nor its evdev node opened
        b._on_probe(True, 'ok', 100, False)
        b._settings = {'motor': {'motor1': 0, 'motor2': 0, 'motor3': 0, 'motor4': 0,
                                 'autoShutdownTime': 5}}
        b.stageGroup('motor', dict(b._settings['motor'], motor1=26))
        self.assertEqual(b.pendingCount, 1)
        return b

    def test_docked_or_unplugged_drops_the_edits_at_once(self):
        for present, permission in ((False, 'docked'), (False, 'absent'), (True, 'no-access')):
            b = self.bridge()
            b._on_probe(present, permission, -1, False)
            self.assertEqual((b._staged, b.pendingCount, b._settings), ({}, 0, {}), permission)
            self.assertFalse(b.reachable)

    def test_a_pad_that_stops_answering_drops_them_on_the_second_miss(self):
        b = self.bridge()
        b._on_probe(True, 'ok', -1, False)          # one missed heartbeat: a radio blip
        self.assertEqual(b.pendingCount, 1)
        self.assertTrue(b.reachable)
        b._on_probe(True, 'ok', -1, False)          # still nothing: gone
        self.assertEqual((b._staged, b._settings), ({}, {}))
        self.assertFalse(b.reachable)

    def test_an_answer_in_between_keeps_them(self):
        b = self.bridge()
        b._on_probe(True, 'ok', -1, False)
        b._on_probe(True, 'ok', 90, False)
        b._on_probe(True, 'ok', -1, False)
        self.assertEqual(b.pendingCount, 1)

    def test_a_running_save_keeps_them(self):
        b = self.bridge()
        b._applying = True
        b._on_probe(False, 'docked', -1, False)
        self.assertEqual(list(b._staged), ['motor'])


class GamesirUnreachableTest(unittest.TestCase):
    KEYS = ('connected', 'controllers', 'selected', 'driving')

    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.saved = {k: state.get(k) for k in self.KEYS}
        state['connected'] = True
        state['controllers'] = [{'id': 'p', 'name': 'G7 Pro 8K', 'port': '1-1',
                                 'live': True, 'docked': False}]
        state['selected'] = 'p'
        self.b = GamesirBridge()
        self.b._poll_status()
        self.b._pending = {('x', 1): {'addr': 1, 'bank': 0, 'data': [1],
                                      'label': 'x', 'display': '1'}}

    def tearDown(self):
        state.update(self.saved)

    def test_docking_drops_the_edits(self):
        self.b._m_dirty = True                      # a gyro edit too
        self.b._m = {'gyro': {'a': 9}}
        self.b._m_loaded = {'gyro': {'a': 1}}
        loaded = []
        self.b.configLoaded.connect(lambda: loaded.append(1))
        state['controllers'][0]['docked'] = True
        self.b._poll_status()
        self.assertEqual(self.b._pending, {})
        self.assertFalse(self.b.reachable)
        # as Discard: the pages snap back and the motion edit is undone
        self.assertEqual(loaded, [1])
        self.assertEqual((self.b._m, self.b._m_dirty), ({'gyro': {'a': 1}}, False))

    def test_disconnecting_drops_the_edits(self):
        state['connected'] = False
        self.b._poll_status()
        self.assertEqual(self.b._pending, {})

    def test_a_connected_pad_keeps_them(self):
        self.b._poll_status()
        self.assertEqual(len(self.b._pending), 1)
        self.assertTrue(self.b.reachable)

    def test_a_running_save_keeps_them(self):
        self.b._backup_busy = True
        state['controllers'][0]['docked'] = True
        self.b._poll_status()
        self.assertEqual(len(self.b._pending), 1)


if __name__ == '__main__':
    unittest.main()
