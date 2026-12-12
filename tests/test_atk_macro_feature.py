"""ATK Axe Pro macros and feature block (vendors/atk/macro_feature.py). No hardware."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import keylinker as kl
from vendors.atk import macro_feature as mf


def reply(op, payload, seq=0x81, rnd=0x33):
    """Hand-built plaintext reply page: [op, len, seq, rnd, payload..., crc]."""
    body = [op, len(payload) + 5, seq, rnd] + list(payload)
    return bytes(body + [kl.crc8(body)])


def pages_from_stream(op, stream):
    """Cut a reply stream (byte 4 onwards) into 15-byte pages like the pad."""
    return [reply(op, stream[i:i + 15]) for i in range(0, len(stream), 15)]


class RequestTest(unittest.TestCase):
    def check(self, p, expect):
        self.assertEqual(list(p[:6]), expect)
        self.assertEqual(len(p), 7)
        self.assertEqual(p[6], kl.crc8(p[:6]))

    def test_feature_request(self):
        self.check(mf.feature_request(0x81, rnd=0x42), [0xB0, 7, 0x81, 0x42, 0, 1])

    def test_support_lists(self):
        self.check(mf.support_macro_list_request(2, page=1, rnd=9), [0xB0, 7, 2, 9, 1, 5])
        self.check(mf.support_step_list_request(3, page=0, rnd=9), [0xB0, 7, 3, 9, 0, 6])

    def test_macro_request(self):
        self.check(mf.macro_request(0x84, macro_index=3, page=2, rnd=0), [0xB5, 7, 0x84, 0, 2, 3])

    def test_request_survives_scrambling(self):
        p = mf.macro_request(0x05, 1, 0, rnd=200)
        self.assertEqual(kl.decode(kl.encrypt(p)), p)


class PagingTest(unittest.TestCase):
    def test_total_length_plain(self):
        self.assertEqual(mf.total_length(reply(0xB0, [14] + [0] * 14)), 20)
        self.assertEqual(mf.total_length(reply(0xB0, [16] + [0] * 14)), 27)
        self.assertEqual(mf.total_length(reply(0xB0, [29] + [0] * 14)), 40)
        # DLL quirk: n % 15 == 0
        self.assertEqual(mf.total_length(reply(0xB0, [15] + [0] * 14)), 21)

    def test_total_length_macro(self):
        self.assertEqual(mf.total_length(reply(0xB5, [0, 0, 0]), macro=True), 8)
        # 1 step: x = 7 -> 7 + 6 = 13 wire bytes
        self.assertEqual(mf.total_length(reply(0xB5, [1, 0, 0] + [0] * 5), macro=True), 13)
        # 4 steps: x = 22 -> 2 pages
        first = reply(0xB5, [4, 0, 0] + [0] * 12)
        self.assertEqual(mf.total_length(first, macro=True), 33)
        self.assertEqual(mf.page_count(first, macro=True), 2)
        # step count bit 8 lives in byte 6 bit 6: 256 + 1 steps
        first = reply(0xB5, [1, 0, 0x40] + [0] * 12)
        self.assertEqual(mf.total_length(first, macro=True), 257 * 5 + 2 + 1 + 5 * 86)

    def test_page_count(self):
        self.assertEqual(mf.page_count(reply(0xB0, [14] + [0] * 14)), 1)
        self.assertEqual(mf.page_count(reply(0xB0, [16] + [0] * 14)), 2)
        self.assertEqual(mf.page_count(reply(0xB0, [29] + [0] * 14)), 2)
        self.assertEqual(mf.page_count(reply(0xB0, [30] + [0] * 14)), 3)

    def test_join_pages_drops_headers_and_crc(self):
        content = bytes(range(1, 30))
        pages = pages_from_stream(0xB0, bytes([len(content)]) + content)
        self.assertEqual([len(p) for p in pages], [20, 20])
        self.assertEqual(mf.join_pages(pages), content)
        self.assertEqual(mf.page_count(pages[0]), 2)


class FeatureTest(unittest.TestCase):
    def test_parse_feature(self):
        payload = [0] * 11
        payload[5 - 4] = 0b11          # sticks
        payload[6 - 4] = 0b01          # triggers
        payload[7 - 4] = 0b0101        # motors
        payload[8 - 4] = 1             # turbo
        payload[9 - 4] = 0b10000001    # macro slots 0 and 7
        payload[10 - 4] = 1            # change key
        payload[11 - 4] = 0            # no lights
        payload[13 - 4] = 0x80         # ota
        payload[14 - 4] = 0            # no sensor
        f = mf.parse_feature(reply(0xB0, payload))
        self.assertEqual(f['rock'], {'any': True, 'bits': (True, True)})
        self.assertEqual(f['trigger'], {'any': True, 'bits': (True, False)})
        self.assertEqual(f['motor']['bits'], (True, False, True, False))
        self.assertEqual(f['lamplight'], {'any': False, 'bits': (False,) * 4})
        self.assertEqual(f['macro']['bits'], (True,) + (False,) * 6 + (True,))
        self.assertTrue(f['turbo'])
        self.assertTrue(f['change_key'])
        self.assertTrue(f['ota'])
        self.assertFalse(f['sensor'])

    def test_short_feature_reply_is_ignored(self):
        self.assertIsNone(mf.parse_feature(reply(0xB0, [0] * 10)))   # 15 bytes

    def test_version_report(self):
        r = bytearray(64)
        r[16], r[17], r[20], r[21] = 0x01, 0x23, 0x20, 0x25
        self.assertEqual(mf.parse_version_report(r), ('1.23', True))

    def test_reply_data_type(self):
        self.assertEqual(mf.reply_data_type(bytes([0x1F, 6, 0, 0, 0, 0])), 1)
        self.assertEqual(mf.reply_data_type(kl.heartbeat_packet(0, 0)), 0)   # DF AB
        self.assertEqual(mf.reply_data_type(bytes([0x1D, 11, 0, 0, 5, 0xDF, 0xAA, 0, 0, 0, 0])), 2)


class SupportListTest(unittest.TestCase):
    def test_key_list_plain_and_runs(self):
        # skip byte, 18, 19, 1, run of 8 after 1 -> 2..8, 11
        content = bytes([5, 18, 19, 1, 0x80 | 8, 11])
        self.assertEqual(mf.parse_key_list(content), [18, 19, 1, 2, 3, 4, 5, 6, 7, 8, 11])

    def test_key_list_through_pages(self):
        content = bytes([5] + list(mf.MACRO_KEYS))
        pages = pages_from_stream(0xB0, bytes([len(content)]) + content)
        self.assertEqual(mf.parse_key_list(mf.join_pages(pages)), list(mf.MACRO_KEYS))

    def test_step_list(self):
        content = bytes([70, 0, 0x2C, 0x01] + [0] * 12)
        self.assertEqual(mf.parse_step_list(content), [70, 300, 0, 0, 0, 0, 0, 0])
        self.assertIsNone(mf.parse_step_list(bytes(15)))


class StatesTest(unittest.TestCase):
    def test_bit_positions(self):
        keys = mf.MACRO_KEYS
        zero = [0] * 18
        # all neutral: bit 3 and bit 7 set
        self.assertEqual(mf.encode_states(zero, keys), 0x88)
        s = list(zero)
        s[0] = 1                       # left stick Up -> field 0
        s[1] = 8                       # right stick UpLeft -> field 7
        s[6] = 1                       # A -> bit 12
        s[17] = 1                      # "+" -> bit 23
        self.assertEqual(mf.encode_states(s, keys), 0x00 | 7 << 4 | 1 << 12 | 1 << 23)

    def test_round_trip_all_directions(self):
        for d in range(9):
            s = [d, 8 - d] + [i % 2 for i in range(16)]
            self.assertEqual(mf.decode_states(mf.encode_states(s)), s)

    def test_too_many_bits(self):
        with self.assertRaises(ValueError):
            mf.encode_states([0] * 7, (18, 19, 18, 19, 18, 19, 1))


class MacroWriteTest(unittest.TestCase):
    def macro(self, n, index=2, cycle=200, burst=1):
        steps = [{'states': [i % 9, 0] + [1 if j == i % 16 else 0 for j in range(16)],
                  'time': 20 + 5 * i} for i in range(n)]
        return {'macro_index': index, 'cycle_time': cycle, 'burst_mode': burst,
                'steps': steps}

    def test_empty_macro(self):
        seq = kl.Sequence()
        (p,) = mf.macro_write_packets({'macro_index': 1, 'steps': []}, seq, rnd=7)
        self.assertEqual(list(p[:7]), [0x35, 1 << 5 | 8, 0x00, 7, 0, 0, 0])
        self.assertEqual(p[7], kl.crc8(p[:7]))

    def test_header_bytes(self):
        payload = mf.macro_payload(self.macro(1, cycle=200, burst=1))
        # steps, LE16(burst<<15 | 200/5)
        self.assertEqual(list(payload[:3]), [1, 40, 0x80])
        self.assertEqual(len(payload), 8)
        # time 20 ms -> 4
        self.assertEqual(list(payload[6:8]), [4, 0])

    def test_split_layout_and_crc(self):
        seq = kl.Sequence()
        packets = mf.macro_write_packets(self.macro(6, index=5), seq, rnd=0x11)
        payload = mf.macro_payload(self.macro(6, index=5))
        self.assertEqual(len(payload), 33)
        self.assertEqual([len(p) for p in packets], [20, 20, 8])
        for k, p in enumerate(packets):
            self.assertEqual(p[0], 0x35)
            self.assertEqual(p[1] >> 5, 5)
            self.assertEqual(p[1] & 31, len(p))
            self.assertEqual((p[2] >> 3) & 15, k)
            self.assertEqual(p[2] & 0x80, 0x80 if k % 2 else 0)
            self.assertEqual(p[3], 0x11)
            self.assertEqual(p[-1], kl.crc8(p[:-1]))
            self.assertEqual(kl.decode(kl.encrypt(p)), p)
        self.assertEqual(b''.join(p[4:-1] for p in packets), payload)

    def test_chunk_index_high_bits(self):
        seq = kl.Sequence()
        packets = mf.macro_write_packets(self.macro(60), seq, rnd=0)
        self.assertEqual(len(packets), 21)        # 303 bytes
        p = packets[17]                           # k = 0b0010001
        self.assertEqual((p[2] >> 3) & 15, 1)
        self.assertEqual(p[2] & 7, 1)

    def test_write_then_read_round_trip(self):
        m = self.macro(7, index=3, cycle=1000, burst=0)
        packets = mf.macro_write_packets(m, kl.Sequence(), rnd=1)
        # the pad answers the read with the same stream (p[4:] of each page)
        pages = pages_from_stream(0xB5, b''.join(p[4:-1] for p in packets))
        self.assertEqual(mf.page_count(pages[0], macro=True), len(pages))
        self.assertEqual(mf.total_length(pages[0], macro=True), sum(len(p) for p in pages))
        got = mf.parse_macro(mf.join_pages(pages), macro_index=3)
        self.assertEqual(got, m)

    def test_bad_values(self):
        with self.assertRaises(ValueError):
            mf.macro_payload(self.macro(1, cycle=20480))
        with self.assertRaises(ValueError):
            mf.macro_write_packets(self.macro(1, index=8), kl.Sequence())

    def test_write_basic_header(self):
        h = mf.write_basic_header(0x33, 0, 14, seq=0x83, counter=7, rnd=5)
        self.assertEqual(list(h), [0x33, 7 << 5 | 14, 0x83, 5])


if __name__ == '__main__':
    unittest.main()
