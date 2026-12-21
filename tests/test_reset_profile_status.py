"""Reset profile says how it went. It used to report nothing, so a reset that a
refused write stopped partway looked like a button that does nothing."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QGuiApplication
from bridge import GamesirBridge
import bridge as bridge_mod
import controller_profile as profiles
from gs_state import state
from vendors.gamesir import control
from vendors.gamesir.models.cyclone2 import factory


class Now:
    """threading.Thread stand-in that runs the target at start()."""
    def __init__(self, target, daemon=None):
        self.target = target

    def start(self):
        self.target()


class FakePad:
    """Registers as a dict; reads answer with what was written."""
    def __init__(self, drop_after=None, corrupt=None):
        self.mem, self.writes, self.drop_after, self.corrupt = {}, 0, drop_after, corrupt

    def write_reg(self, bank, addr, data, **_k):
        if self.drop_after is not None and self.writes >= self.drop_after:
            return False
        self.writes += 1
        for i, v in enumerate(data):
            self.mem[(bank, addr + i)] = v
        return True

    def reg_result(self, bank, addr):
        if (bank, addr) == self.corrupt:
            return [0xEE]
        return [self.mem.get((bank, addr + i), 0) for i in range(56)]


class ResetProfileStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        # Bu dosya aktif modeli ve state'i değiştiriyor; sonraki testlere sızmasın
        old = profiles.active()
        self.addCleanup(profiles.set_active, old)
        keep = patch.dict(state)
        keep.start()
        self.addCleanup(keep.stop)

    def bridge(self):
        b = GamesirBridge()
        def close():
            for t in (b._input_timer, b._sensor_timer, b._status_timer, b._light_timer):
                t.stop()
            b.deleteLater()
            self.app.processEvents()
        self.addCleanup(close)
        return b

    def run_reset(self, pad):
        profiles.set_active(profiles.CYCLONE)
        state['profile'] = state['edit_profile'] = 2
        b = self.bridge()
        b._prof = profiles.CYCLONE
        with patch.object(profiles, 'is_recognized', lambda: True), \
                patch.object(factory, 'write_reg', lambda *a, **k: pad.write_reg(*a, **k)), \
                patch.object(control, 'write_reg', lambda *a, **k: pad.write_reg(*a, **k)), \
                patch.object(control, 'request_regs', lambda reqs: None), \
                patch.object(control, 'reg_result', pad.reg_result), \
                patch.object(bridge_mod.threading, 'Thread', Now):
            b.resetProfileToDefault()
        return b.applyStatus

    def test_a_finished_reset_says_so_and_mentions_the_lighting(self):
        status = self.run_reset(FakePad())
        self.assertTrue(status.startswith('✓ Profile 2 reset to factory defaults'), status)
        self.assertIn('lighting', status)

    def test_a_reset_stopped_by_a_refused_write_says_so(self):
        status = self.run_reset(FakePad(drop_after=3))
        self.assertTrue(status.startswith('⚠ Profile 2 was only partly reset'), status)

    def test_a_piece_that_did_not_land_is_sent_again(self):
        pad = FakePad()
        real = pad.write_reg
        dropped = []

        def drop_one(bank, addr, data, **k):
            if bank == 0x20 and addr == 0x0001 and not dropped:   # first try only
                dropped.append(addr)
                return True                                       # "sent", never stored
            return real(bank, addr, data, **k)
        pad.write_reg = drop_one
        status = self.run_reset(pad)
        self.assertTrue(status.startswith('✓ Profile 2 reset'), status)

    def test_a_reset_that_reads_back_differently_says_so(self):
        first_bank, first_addr = 2, factory.DEFAULT_PROFILE[0][0]
        status = self.run_reset(FakePad(corrupt=(first_bank, first_addr)))
        self.assertIn('read back differently', status)

    def test_the_tooltip_mentions_lighting_only_where_reset_touches_it(self):
        b = self.bridge()
        with patch.object(profiles, 'is_recognized', lambda: True):
            b._prof = profiles.CYCLONE
            self.assertTrue(b.profileResetIncludesLighting)
            b._prof = profiles.G7_8K
            self.assertFalse(b.profileResetIncludesLighting)


if __name__ == '__main__':
    unittest.main()
