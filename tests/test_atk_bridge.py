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
        with patch.object(atk_bridge.kl, 'find_input_node', return_value=None), \
             patch.object(AtkBridge, 'reloadSettings'):
            b._on_probe(True, 'ok', 33, False)
            b._on_probe(True, 'ok', 33, False)    # unchanged: no second signal
        self.assertEqual((b.present, b.permission, b.battery, b.charging), (True, 'ok', 33, False))
        self.assertEqual(len(seen), 1)

    def test_settings_load_once_and_clear_on_unplug(self):
        b = AtkBridge(start=False)
        with patch.object(atk_bridge.kl, 'find_input_node', return_value=None), \
             patch.object(AtkBridge, 'reloadSettings') as reload:
            b._on_probe(True, 'ok', -1, False)    # pad silent: nothing to read yet
            reload.assert_not_called()
            b._on_probe(True, 'ok', 100, False)
            reload.assert_called_once()
            b._on_settings({'motor': {'motor1': 0}}, '')
            b._on_probe(True, 'ok', 67, False)     # already loaded: no second read
            reload.assert_called_once()
            self.assertEqual(b.settings['motor']['motor1'], 0)
            b._on_probe(False, 'absent', -1, False)
            self.assertEqual(b.settings, {})

    def test_qml_copy_makes_keys_strings_and_tuples_lists(self):
        self.assertEqual(AtkBridge._qml({0: (1, 2), 'a': {6: [True]}}),
                         {'0': [1, 2], 'a': {'6': [True]}})

    def test_axis_edits_stage_cancel_and_discard(self):
        b = AtkBridge(start=False)
        side = {'midpoint_dead_zone': 5, 'edge_dead_zone': 15, 'x1': 84, 'y1': 84,
                'x2': 168, 'y2': 168, 'x_reverse': 0, 'y_reverse': 0, 'exchange': 0}
        b._settings = {'sticks': {'left': dict(side), 'right': dict(side)}}
        b.setAxis('sticks', 'left', 'midpoint_dead_zone', 6)
        b.setAxis('sticks', 'right', 'x_reverse', 1)
        self.assertEqual(b.pendingCount, 2)
        self.assertEqual(b.effective['sticks']['left']['midpoint_dead_zone'], 6)
        self.assertEqual(b.settings['sticks']['left']['midpoint_dead_zone'], 5)  # pad unchanged
        b.setAxis('sticks', 'left', 'midpoint_dead_zone', 5)     # back to the pad's value
        self.assertEqual(b.pendingCount, 1)
        b.setAxis('motor', 'left', 'x', 1)                       # not editable: ignored
        b.setAxis('sticks', 'left', 'nope', 1)
        self.assertEqual(b.pendingCount, 1)
        b.discardConfig()
        self.assertEqual(b.pendingCount, 0)


if __name__ == '__main__':
    unittest.main()
