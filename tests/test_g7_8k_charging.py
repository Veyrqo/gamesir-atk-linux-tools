"""G7 Pro 8K PC (Aimlabs, 3537:10c5/10c6): the charging flag lives in byte 30.

Measured on firmware 2.38 / dongle 1.39: byte 30 is 0x0A on battery and 0x1B
while charging on the dock or a cable; byte 35 stays 0 in every state.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import controller_profile as profiles
from vendors.gamesir.enhanced import parse_enhanced


def _pkt(b30):
    pkt = [0] * 64
    pkt[0] = 0x12
    pkt[1:5] = [128, 128, 128, 128]
    pkt[5] = 0x0f
    pkt[30] = b30
    pkt[35] = 0x00
    pkt[36] = 96
    return pkt


class G78KChargingTest(unittest.TestCase):
    def setUp(self):
        self._old = profiles.active() if profiles.is_recognized() else None
        profiles.set_active(profiles.G7_8K)

    def tearDown(self):
        profiles.set_active(self._old)

    def test_byte30_0x1b_means_charging(self):
        parsed = parse_enhanced(_pkt(0x1B))
        self.assertTrue(parsed['charging'])
        self.assertEqual(parsed['battery'], 96)

    def test_byte30_0x0a_means_on_battery(self):
        self.assertFalse(parse_enhanced(_pkt(0x0A))['charging'])

    def test_byte35_flag_still_counts(self):
        pkt = _pkt(0x0A)
        pkt[35] = 0x01
        self.assertTrue(parse_enhanced(pkt)['charging'])


if __name__ == '__main__':
    unittest.main()
