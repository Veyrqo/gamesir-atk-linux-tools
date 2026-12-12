"""ATK Axe Pro stick / trigger settings packets (vendors/atk/sticks.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import keylinker as kl
from vendors.atk import sticks as st

T = kl._CRC_TABLE

LEFT = {'midpoint_dead_zone': 12, 'edge_dead_zone': 3, 'x1': 85, 'y1': 60,
        'x2': 170, 'y2': 200, 'x_reverse': 1, 'y_reverse': 0, 'exchange': 1}
RIGHT = {'midpoint_dead_zone': 40, 'edge_dead_zone': 0, 'x1': 10, 'y1': 20,
         'x2': 30, 'y2': 40, 'x_reverse': 0, 'y_reverse': 1, 'exchange': 1}


class ReadPacketTest(unittest.TestCase):
    def test_rocker_request_layout(self):
        p = st.read_rocker_packet(seq=0x83, rnd=0x5A)
        self.assertEqual(list(p[:5]), [0xB1, 6, 0x83, 0x5A, 0])
        self.assertEqual(len(p), 6)
        # the inlined crc in readRockerData: table chained over 177, 6, seq, rnd, 0
        want = T[T[T[T[T[177] ^ 6] ^ 0x83] ^ 0x5A]]
        self.assertEqual(p[5], want)
        self.assertEqual(p[5], kl.crc8(p[:5]))

    def test_trigger_request_layout(self):
        p = st.read_trigger_packet(seq=1, rnd=2)
        self.assertEqual(list(p[:5]), [0xB2, 6, 1, 2, 0])
        self.assertEqual(p[5], T[T[T[T[T[178] ^ 6] ^ 1] ^ 2]])

    def test_request_survives_encrypt(self):
        p = st.read_rocker_packet(seq=0x80, rnd=0xFF)
        self.assertEqual(kl.decode(kl.encrypt(p)), p)


class ParseTest(unittest.TestCase):
    def reply(self, left_bytes, right_bytes):
        body = [0xB1, 20, 0x05, 0x77, 14] + left_bytes + right_bytes
        return bytes(body + [kl.crc8(body)])

    def test_parse_hand_built_reply(self):
        r = self.reply([12, 3, 85, 60, 170, 200, 0b101], [40, 0, 10, 20, 30, 40, 0b110])
        d = st.parse_rocker(r)
        self.assertEqual(d['left'], LEFT)
        self.assertEqual(d['right'], RIGHT)

    def test_flag_bits(self):
        for flags, want in ((1, (1, 0, 0)), (2, (0, 1, 0)), (4, (0, 0, 1)), (0xF8, (0, 0, 0))):
            d = st.parse_rocker(self.reply([0] * 6 + [flags], [0] * 7))['left']
            self.assertEqual((d['x_reverse'], d['y_reverse'], d['exchange']), want)

    def test_wrong_length_is_none(self):
        self.assertIsNone(st.parse_rocker(bytes(19)))
        self.assertIsNone(st.parse_trigger(bytes(21)))

    def test_trigger_uses_same_decoder(self):
        r = self.reply([1, 2, 3, 4, 5, 6, 7], [8, 9, 10, 11, 12, 13, 0])
        self.assertEqual(st.parse_trigger(r), st.parse_rocker(r))


class WriteTest(unittest.TestCase):
    def test_rocker_write_layout(self):
        seq = kl.Sequence()
        [p] = st.write_rocker_packets({'left': LEFT, 'right': RIGHT}, seq, rnd=0x33)
        self.assertEqual(len(p), 20)
        self.assertEqual(list(p[:5]), [0x31, 20, 0x00, 0x33, 14])
        self.assertEqual(list(p[5:12]), [12, 3, 85, 60, 170, 200, 0b101])
        self.assertEqual(list(p[12:19]), [40, 0, 10, 20, 30, 40, 0b110])
        self.assertEqual(p[19], kl.crc8(p[:19]))

    def test_write_sequence_counters(self):
        # byte1 top bits: sequenceBit7_5 0, 7, 6, ... 1, 0, 7; byte2 as Sequence
        seq = kl.Sequence()
        s = {'left': LEFT, 'right': RIGHT}
        tops, seqs = [], []
        for _ in range(10):
            [p] = st.write_rocker_packets(s, seq, rnd=0)
            tops.append(p[1] >> 5)
            seqs.append(p[2])
            self.assertEqual(p[1] & 0x1F, 20)
        self.assertEqual(tops, [0, 7, 6, 5, 4, 3, 2, 1, 0, 7])
        self.assertEqual(seqs, [0x00, 0x81, 0x02, 0x83, 0x04, 0x85, 0x06, 0x87, 0x00, 0x81])

    def test_reads_step_sequence_but_not_bit7_5(self):
        seq = kl.Sequence()
        st.read_rocker_packet(seq.next())
        [p] = st.write_rocker_packets({'left': LEFT, 'right': RIGHT}, seq, rnd=0)
        self.assertEqual((p[1] >> 5, p[2]), (0, 0x81))

    def test_rocker_round_trip(self):
        s = {'left': LEFT, 'right': RIGHT}
        [p] = st.write_rocker_packets(s, kl.Sequence(), rnd=9)
        self.assertEqual(st.parse_rocker(p), s)
        self.assertEqual(kl.decode(kl.encrypt(p)), p)

    def test_trigger_write_keeps_only_exchange(self):
        [p] = st.write_trigger_packets({'left': LEFT, 'right': RIGHT}, kl.Sequence(), rnd=1)
        self.assertEqual(p[0], 0x32)
        self.assertEqual((p[11], p[18]), (4, 4))
        d = st.parse_trigger(p)
        self.assertEqual(d['left'], dict(LEFT, x_reverse=0, y_reverse=0))
        self.assertEqual(d['right'], dict(RIGHT, x_reverse=0, y_reverse=0))
        self.assertEqual(p[19], kl.crc8(p[:19]))

    def test_out_of_range_rejected(self):
        bad = dict(LEFT, x1=256)
        with self.assertRaises(ValueError):
            st.write_rocker_packets({'left': bad, 'right': RIGHT}, kl.Sequence())
        with self.assertRaises(ValueError):
            st.write_rocker_packets({'left': dict(LEFT, exchange=2), 'right': RIGHT},
                                    kl.Sequence())


if __name__ == '__main__':
    unittest.main()
