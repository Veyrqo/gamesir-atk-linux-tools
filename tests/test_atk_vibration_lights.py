"""ATK Axe Pro vibration and light packets (vendors/atk/vibration_lights.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import keylinker as kl
from vendors.atk import vibration_lights as vl


def _reply(body):
    """Hand-built decoded reply: body + crc8."""
    return bytes(list(body) + [kl.crc8(body)])


class ReadRequestTest(unittest.TestCase):
    def test_motor_request(self):
        p = vl.read_motor_packet(seq=0x83, rnd=0x42)
        self.assertEqual(list(p[:5]), [0xB3, 6, 0x83, 0x42, 0])
        self.assertEqual(len(p), 6)
        self.assertEqual(p[5], kl.crc8(p[:5]))

    def test_lamplight_request_carries_page(self):
        p = vl.read_lamplight_packet(page=1, seq=0x04, rnd=0x10)
        self.assertEqual(list(p[:5]), [0xB7, 6, 0x04, 0x10, 1])
        self.assertEqual(p[5], kl.crc8(p[:5]))

    def test_requests_survive_scrambling(self):
        p = vl.read_lamplight_packet(0, 0x81, 7)
        self.assertEqual(kl.decode(kl.encrypt(p)), p)


class MotorTest(unittest.TestCase):
    def test_parse_hand_built_reply(self):
        ticks = (5 * 12000).to_bytes(4, 'little')
        plain = _reply([0xB3, 14, 0x01, 0x99, 8, 255, 128, 0, 10] + list(ticks))
        self.assertEqual(vl.parse_motor(plain), {'motor1': 255, 'motor2': 128, 'motor3': 0,
                                                 'motor4': 10, 'autoShutdownTime': 5})

    def test_parse_rejects_other_lengths(self):
        self.assertIsNone(vl.parse_motor(bytes(13)))
        self.assertIsNone(vl.parse_motor(bytes(15)))

    def test_write_layout(self):
        seq = kl.Sequence()
        s = {'motor1': 200, 'motor2': 100, 'motor3': 50, 'motor4': 25, 'autoShutdownTime': 10}
        packets = vl.write_motor_packets(s, seq, rnd=0x55)
        self.assertEqual(len(packets), 1)
        p = packets[0]
        self.assertEqual(len(p), 14)
        # bit7_5 starts at 0, first seq byte is 0x00
        self.assertEqual(list(p[:9]), [0x33, 14, 0x00, 0x55, 8, 200, 100, 50, 25])
        self.assertEqual(int.from_bytes(p[9:13], 'little'), 120000)
        self.assertEqual(p[13], kl.crc8(p[:13]))

    def test_write_parse_round_trip(self):
        s = {'motor1': 1, 'motor2': 2, 'motor3': 3, 'motor4': 4, 'autoShutdownTime': 15}
        p = vl.write_motor_packets(s, kl.Sequence(), rnd=1)[0]
        self.assertEqual(vl.parse_motor(p), s)

    def test_write_counters_follow_dll(self):
        seq = kl.Sequence()
        s = {'motor1': 0, 'motor2': 0, 'motor3': 0, 'motor4': 0, 'autoShutdownTime': 1}
        heads = [tuple(vl.write_motor_packets(s, seq, rnd=0)[0][1:3]) for _ in range(3)]
        # byte1: bit7_5 0, 7, 6 over length 14; byte2: bit7 toggles, low counts up
        self.assertEqual(heads, [(14, 0x00), ((7 << 5) | 14, 0x81), ((6 << 5) | 14, 0x02)])


class LamplightTest(unittest.TestCase):
    LIGHTS = [
        {'r': 255, 'g': 0, 'b': 128, 'breathSpeed': 300, 'breathSwitch': 1, 'brightness': 191},
        {'r': 1, 'g': 2, 'b': 3, 'breathSpeed': 0, 'breathSwitch': 0, 'brightness': 255},
        {'r': 9, 'g': 8, 'b': 7, 'breathSpeed': 4095, 'breathSwitch': 0, 'brightness': 0},
        {'r': 10, 'g': 20, 'b': 30, 'breathSpeed': 5, 'breathSwitch': 1, 'brightness': 64},
    ]

    def test_parse_one_page(self):
        # one light: breathSwitch=1, breathSpeed=0x123 -> lo 0x23, hi 0x81
        page = _reply([0xB7, 12, 0, 0, 6, 10, 20, 30, 0x23, 0x81, 200])
        self.assertEqual(vl.lamplight_page_count(page), 1)
        data = vl.join_lamplight_pages([page])
        self.assertEqual(vl.parse_lamplight(data), [
            {'r': 10, 'g': 20, 'b': 30, 'breathSpeed': 0x123, 'breathSwitch': 1,
             'brightness': 200}])

    def test_parse_two_pages(self):
        stream = [24] + list(range(1, 25))
        p0 = _reply([0xB7, 20, 0, 0] + stream[:15])
        p1 = _reply([0xB7, 15, 0, 0] + stream[15:])
        self.assertEqual(len(p0), 20)
        self.assertEqual(vl.lamplight_page_count(p0), 2)
        data = vl.join_lamplight_pages([p0, p1])
        self.assertEqual(list(data), list(range(1, 25)))
        lights = vl.parse_lamplight(data)
        self.assertEqual(len(lights), 4)
        self.assertEqual(lights[3]['r'], 19)
        self.assertEqual(lights[3]['brightness'], 24)

    def test_page_count_follows_receive_data_length(self):
        def page0(d):
            return bytes([0xB7, 6, 0, 0, d, 0])
        self.assertEqual([vl.lamplight_page_count(page0(d)) for d in (0, 6, 12, 14, 18, 24)],
                         [1, 1, 1, 1, 2, 2])

    def test_parse_rejects_partial_light(self):
        self.assertIsNone(vl.parse_lamplight(bytes(7)))
        self.assertEqual(vl.parse_lamplight(b''), [])

    def test_write_one_light(self):
        packets = vl.write_lamplight_packets(self.LIGHTS[:1], kl.Sequence(), rnd=0x33)
        self.assertEqual(len(packets), 1)
        p = packets[0]
        # breathSwitch 1, breathSpeed 300 = 0x012C -> lo 0x2C, hi 0x81
        self.assertEqual(list(p[:-1]), [0x37, 12, 0x00, 0x33, 6, 255, 0, 128, 0x2C, 0x81, 191])
        self.assertEqual(p[-1], kl.crc8(p[:-1]))

    def test_write_four_lights_split(self):
        seq = kl.Sequence()
        packets = vl.write_lamplight_packets(self.LIGHTS, seq, rnd=0)
        self.assertEqual([len(p) for p in packets], [20, 15])
        # packet 0: bit7_5 0, index 0; packet 1: bit7_5 7, bit7 1, index 1, low 1
        self.assertEqual(list(packets[0][:5]), [0x37, 20, 0x00, 0, 24])
        self.assertEqual(list(packets[1][:3]), [0x37, (7 << 5) | 15, 0x80 | (1 << 3) | 1])
        for p in packets:
            self.assertEqual(p[-1], kl.crc8(p[:-1]))
            self.assertEqual(kl.decode(kl.encrypt(p)), p)

    def test_write_parse_round_trip(self):
        # write packets use the same stream layout as the read pages
        for n in range(1, 5):
            packets = vl.write_lamplight_packets(self.LIGHTS[:n], kl.Sequence(), rnd=0)
            self.assertEqual(vl.lamplight_page_count(packets[0]), len(packets))
            lights = vl.parse_lamplight(vl.join_lamplight_pages(packets))
            self.assertEqual(lights, self.LIGHTS[:n])

    def test_read_keeps_12_speed_bits(self):
        light = dict(self.LIGHTS[0], breathSpeed=0x7123)
        p = vl.write_lamplight_packets([light], kl.Sequence(), rnd=0)[0]
        self.assertEqual(p[9], 0x80 | 0x71)
        got = vl.parse_lamplight(vl.join_lamplight_pages([p]))[0]
        self.assertEqual(got['breathSpeed'], 0x123)

    def test_too_many_lights(self):
        with self.assertRaises(ValueError):
            vl.write_lamplight_packets(self.LIGHTS + self.LIGHTS[:1], kl.Sequence())


if __name__ == '__main__':
    unittest.main()
