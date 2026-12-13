"""AtkBridge: presence, permission and battery of the ATK Axe Pro receiver.
No hardware: find_receiver / query_battery are patched."""
import copy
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

    def probe(self, node, ok, reply, docked=False):
        with patch.object(atk_bridge.kl, 'find_receiver', return_value=(node, ok)), \
             patch.object(atk_bridge.kl, 'query_battery', return_value=reply), \
             patch.object(atk_bridge.kl, 'receiver_docked', return_value=docked):
            return AtkBridge._probe(atk_bridge.kl.Sequence())

    def test_absent(self):
        self.assertEqual(self.probe(None, False, None), (False, 'absent', -1, False))

    def test_docked_receiver_is_listed_but_not_present(self):
        self.assertEqual(self.probe(None, False, None, docked=True),
                         (False, 'docked', -1, False))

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

    def save(self, b, results, edit_during=None):
        """Run applyConfig in this thread; apply_group answers from `results`
        (group -> ok) and records what it was asked to write."""
        written = {}

        class Now:
            def __init__(self, target, daemon=None):
                self.target = target

            def start(self):
                self.target()

        class Sess:
            def __init__(self, *_a):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        def apply_group(_s, group, new, _rdir):
            if edit_during:
                edit_during()
            written[group] = copy.deepcopy(new)
            ok = results[group]
            return ok, 'Applied ✓' if ok else 'Apply failed'
        with patch.object(atk_bridge.threading, 'Thread', Now), \
             patch.object(atk_bridge.kl, 'find_receiver', return_value=('/dev/x', True)), \
             patch.object(atk_bridge.device, 'Session', Sess), \
             patch.object(atk_bridge.device, 'apply_group', apply_group), \
             patch.object(b, 'reloadSettings'):
            b.applyConfig()
        return written

    def staged_bridge(self):
        b = AtkBridge(start=False)
        side = {'midpoint_dead_zone': 5, 'edge_dead_zone': 15, 'x1': 84, 'y1': 84,
                'x2': 168, 'y2': 168, 'x_reverse': 0, 'y_reverse': 0, 'exchange': 0}
        b._settings = {'sticks': {'left': dict(side), 'right': dict(side)},
                       'motor': {'motor1': 0, 'motor2': 0, 'motor3': 0, 'motor4': 0,
                                 'autoShutdownTime': 5}}
        b.setAxis('sticks', 'left', 'midpoint_dead_zone', 6)
        b.stageGroup('motor', dict(b._settings['motor'], motor1=26))
        return b

    def test_a_failed_save_keeps_the_edits_it_did_not_write(self):
        b = self.staged_bridge()
        order = list(b._staged)
        self.save(b, {order[0]: False, order[1]: True})
        self.assertEqual(sorted(b._staged), sorted(order))   # nothing was lost
        self.assertIn('Apply failed', b.applyStatus)

    def test_a_save_without_receiver_keeps_every_edit(self):
        b = self.staged_bridge()
        with patch.object(atk_bridge.kl, 'find_receiver', return_value=(None, False)):
            class Now:
                def __init__(self, target, daemon=None):
                    self.target = target

                def start(self):
                    self.target()
            with patch.object(atk_bridge.threading, 'Thread', Now), \
                 patch.object(b, 'reloadSettings'):
                b.applyConfig()
        self.assertEqual(len(b._staged), 2)
        self.assertIn('receiver not available', b.applyStatus)

    def test_a_good_save_clears_only_what_it_wrote(self):
        b = self.staged_bridge()
        written = self.save(b, {'sticks': True, 'motor': True},
                            edit_during=lambda: b.setAxis('sticks', 'left', 'midpoint_dead_zone', 20))
        # the pad got the value staged when Save was pressed, not the later drag
        self.assertEqual(written['sticks']['left']['midpoint_dead_zone'], 6)
        # the later edit is still staged; motor went through and is cleared
        self.assertEqual(list(b._staged), ['sticks'])
        self.assertEqual(b._staged['sticks']['left']['midpoint_dead_zone'], 20)

    def test_moving_back_to_the_pads_value_during_save_is_kept(self):
        # Save writes 6; meanwhile the slider goes back to the pad's 5. That is a
        # real edit once 6 lands, so it must stay staged for the next Save.
        b = self.staged_bridge()
        self.save(b, {'sticks': True, 'motor': True},
                  edit_during=lambda: b.setAxis('sticks', 'left', 'midpoint_dead_zone', 5))
        self.assertEqual(list(b._staged), ['sticks'])
        self.assertEqual(b._staged['sticks']['left']['midpoint_dead_zone'], 5)

    def test_a_staged_value_equal_to_a_fresh_read_is_dropped(self):
        # kept staged during a Save that then didn't write it, it equals the pad:
        # the next read drops it instead of leaving an invisible entry
        b = self.staged_bridge()
        same = {k: dict(v) for k, v in b._settings['sticks'].items()}
        b._staged = {'sticks': same, 'motor': b._staged['motor']}
        b._on_settings(dict(b._settings), '')
        self.assertEqual(list(b._staged), ['motor'])

    def test_stage_group_counts_cancels_and_overlays_macros(self):
        b = AtkBridge(start=False)
        motor = {'motor1': 0, 'motor2': 0, 'motor3': 0, 'motor4': 0, 'autoShutdownTime': 5}
        macro = {'macro_index': 6, 'cycle_time': 200, 'burst_mode': 0,
                 'steps': [{'states': [0, 1], 'time': 200}]}
        b._settings = {'motor': dict(motor), 'macros': {'6': macro}}
        b.stageGroup('motor', dict(motor, motor1=153.0, autoShutdownTime=10.0))  # QML floats
        self.assertEqual(b.pendingCount, 2)
        self.assertEqual(b.effective['motor']['motor1'], 153)
        self.assertIsInstance(b._staged['motor']['motor1'], int)
        b.stageGroup('macro:6', dict(macro, burst_mode=1))
        self.assertEqual(b.pendingCount, 3)
        self.assertEqual(b.effective['macros']['6']['burst_mode'], 1)
        b.stageGroup('motor', dict(motor))                      # back to the pad's value
        self.assertEqual(b.pendingCount, 1)
        b.stageGroup('macro:3', macro)                          # no such slot: ignored
        b.stageGroup('feature', {})                             # not editable: ignored
        self.assertEqual(b.pendingCount, 1)
        self.assertEqual(b.keyNames['5'], 'LB')
        self.assertEqual(b.frontKeys[:4], [1, 2, 3, 4])

    def test_stage_group_accepts_a_js_value_from_qml(self):
        # QML hands a JS array/object to a 'QVariant' slot as a QJSValue
        from PySide6.QtQml import QJSEngine
        eng = QJSEngine()
        b = AtkBridge(start=False)
        motor = {'motor1': 0, 'motor2': 0, 'motor3': 0, 'motor4': 0, 'autoShutdownTime': 5}
        b._settings = {'motor': dict(motor)}
        js = eng.evaluate('({motor1: 153, motor2: 0, motor3: 0, motor4: 0, autoShutdownTime: 10})')
        b.stageGroup('motor', js)
        self.assertEqual(b.pendingCount, 2)
        self.assertEqual(b._staged['motor']['motor1'], 153)
        self.assertIsInstance(b._staged['motor'], dict)

    def test_effective_is_renotified_when_settings_arrive(self):
        # pages bind atk.effective (notify: pendingChanged); a fresh read must
        # refresh it, or a page created before the read keeps showing nothing
        b = AtkBridge(start=False)
        seen = []
        b.pendingChanged.connect(lambda: seen.append(1))
        b._on_settings({'motor': {'motor1': 0}}, '')
        self.assertTrue(seen)
        self.assertEqual(b.effective['motor']['motor1'], 0)

    def test_paddle_keys_follow_the_saved_macros(self):
        keys = [18, 19, 13, 14, 15, 16, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 93, 94]
        def one(code):
            st = [0] * len(keys)
            st[keys.index(code)] = 1
            return {'cycle_time': 200, 'burst_mode': 0, 'steps': [{'states': st, 'time': 200}]}
        two = {'steps': [one(1)['steps'][0], one(2)['steps'][0]]}
        stick = {'steps': [{'states': [3] + [0] * 17, 'time': 200}]}
        cfg = {'macro_keys': keys,
               'macros': {'0': one(11), '1': one(1), '6': two, '7': stick}}
        self.assertEqual(atk_bridge.paddle_keys(cfg), {'l4': 11, 'r4': 1})
        self.assertEqual(atk_bridge.paddle_keys({}), {})

    def test_feed_lights_a_paddle_with_its_key(self):
        b = AtkBridge(start=False)
        keys = [18, 19, 13, 14, 15, 16, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 93, 94]
        st = [0] * len(keys)
        st[keys.index(14)] = 1                           # L5 sends d-pad Up
        b._settings = {'macro_keys': keys,
                       'macros': {'6': {'steps': [{'states': st, 'time': 200}]}}}
        self.assertFalse(b.feed.buttons['l5'])
        b._shown = dict(b._shown, dpad=[0, -1])          # Up held
        self.assertTrue(b.feed.buttons['l5'])
        self.assertNotIn('l4', b.feed.buttons)           # no single key: never lit


if __name__ == '__main__':
    unittest.main()
