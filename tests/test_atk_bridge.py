"""AtkBridge: presence, permission and battery of the ATK Axe Pro receiver.
No hardware: find_receiver / query_battery are patched."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QGuiApplication

import atk_bridge
from atk_bridge import AtkBridge


class AtkBridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def probe(self, node, ok, reply):
        with patch.object(atk_bridge.kl, 'find_receiver', return_value=(node, ok)), \
             patch.object(atk_bridge.kl, 'query_battery', return_value=reply):
            return AtkBridge._probe(atk_bridge.kl.Sequence())

    def test_absent(self):
        self.assertEqual(self.probe(None, False, None), (False, 'absent', -1, False))

    def test_no_access_is_present_but_unread(self):
        self.assertEqual(self.probe('/dev/hidraw9', False, (100, False)),
                         (True, 'no-access', -1, False))

    def test_answering_pad_reports_battery(self):
        self.assertEqual(self.probe('/dev/hidraw9', True, (67, True)),
                         (True, 'ok', 67, True))

    def test_silent_pad_is_present_with_unknown_battery(self):
        self.assertEqual(self.probe('/dev/hidraw9', True, None), (True, 'ok', -1, False))

    def test_apply_updates_properties_and_signals_once(self):
        b = AtkBridge(start=False)
        seen = []
        b.presenceChanged.connect(lambda: seen.append(1))
        with patch.object(atk_bridge.kl, 'find_input_node', return_value=None):
            b._on_probe(True, 'ok', 33, False)
            b._on_probe(True, 'ok', 33, False)    # unchanged: no second signal
        self.assertEqual((b.present, b.permission, b.battery, b.charging), (True, 'ok', 33, False))
        self.assertEqual(len(seen), 1)


if __name__ == '__main__':
    unittest.main()
