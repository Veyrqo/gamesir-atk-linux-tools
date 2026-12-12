"""ATK Axe Pro remap / turbo packets (vendors/atk/remap_turbo.py), no hardware."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import keylinker as kl
from vendors.atk import remap_turbo as rt


def reply(op, payload, seq=0x01, rnd=0x22):
    """A hand-built plaintext reply page: [op, len, seq, rnd, payload..., crc]."""
    body = [op, len(payload) + 5, seq, rnd] + list(payload)
    return bytes(body + [kl.crc8(body)])


def paged(op, stream):
    """Split a data stream [D, data...] into reply pages of 15 stream bytes."""
    return [reply(op, stream[k:k + 15]) for k in range(0, len(stream), 15)]


class RequestTest(unittest.TestCase):
    def check(self, p, head):
        self.assertEqual(list(p[:-1]), head)
        self.assertEqual(p[-1], kl.crc8(p[:-1]))

    def test_feature_requests(self):
        self.check(rt.before_keys_request(1, 0x81, 0x42), [0xB0, 7, 0x81, 0x42, 1, 3])
        self.check(rt.all_keys_request(0, 0x02, 0x10), [0xB0, 7, 0x02, 0x10, 0, 2])
        self.check(rt.support_turbo_request(0, 0x83, 0x00), [0xB0, 7, 0x83, 0x00, 0, 4])

    def test_after_and_turbo_requests(self):
        self.check(rt.after_keys_request(1, 0x05, 0x99), [0xB6, 6, 0x05, 0x99, 1])
        self.check(rt.turbo_request(0, 0x86, 0x07), [0xB4, 6, 0x86, 0x07, 0])

    def test_requests_survive_encryption(self):
        p = rt.turbo_request(0, 0x81, 0x42)
        self.assertEqual(kl.decode(kl.encrypt(p)), p)


class PagingTest(unittest.TestCase):
    def test_data_length_matches_page_sizes(self):
        # D data bytes -> 5 header bytes + D + 1 crc on page 0 when D <= 14
        self.assertEqual(rt.data_length(reply(0xB4, [13] + [0] * 13)), 19)
        self.assertEqual(rt.data_length(reply(0xB6, [16] + [0] * 14)), 27)   # 20 + 7
        self.assertEqual(rt.data_length(reply(0xB6, [29] + [0] * 14)), 40)   # 20 + 20
        self.assertEqual(rt.data_length(reply(0xB6, [30] + [0] * 14)), 41)   # DLL quirk

    def test_data_length_macro_ctype(self):
        self.assertEqual(rt.data_length(bytes([0, 0, 0, 0, 0, 0, 0]), ctype=1), 8)
        # 9-bit count: bit6 of byte 6 is bit 8 -> (256 + 1) * 5 + 2 = 1287
        d = (257 * 5) + 2
        want = (d // 15) * 5 + d + (1 if d % 15 == 0 else 6)
        self.assertEqual(rt.data_length(bytes([0, 0, 0, 0, 1, 0, 0x40]), ctype=1), want)

    def test_page_count(self):
        self.assertEqual(rt.page_count(19), 1)
        self.assertEqual(rt.page_count(20), 1)
        self.assertEqual(rt.page_count(27), 2)
        self.assertEqual(rt.page_count(41), 3)

    def test_join_pages_strips_headers(self):
        stream = [16] + list(range(100, 116))
        pages = paged(0xB6, stream)
        self.assertEqual([len(p) for p in pages], [20, 7])
        self.assertEqual(rt.page_count(rt.data_length(pages[0])), 2)
        self.assertEqual(list(rt.join_pages(pages)), list(range(100, 116)))


class ParseTest(unittest.TestCase):
    def test_key_list_with_ranges(self):
        # [count, 1, range 8 -> 2..8, 13, range 4 -> 14..16, 11, 12, 93, 94]
        data = [16, 1, 0x88, 13, 0x84, 11, 12, 93, 94]
        self.assertEqual(rt.parse_key_list(data),
                         [1, 2, 3, 4, 5, 6, 7, 8, 13, 14, 15, 16, 11, 12, 93, 94])

    def test_key_list_through_pages(self):
        stream = [10, 16, 1, 0x88, 13, 0x84, 11, 12, 93, 94]
        data = rt.join_pages(paged(0xB0, stream))
        self.assertEqual(rt.parse_key_list(data)[:4], [1, 2, 3, 4])

    def test_support_turbo_two_groups(self):
        data = [8, 1, 0x88, 4, 1, 0x82, 5, 6]
        self.assertEqual(rt.parse_support_turbo(data), ([1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 5, 6]))

    def test_support_turbo_without_split(self):
        self.assertEqual(rt.parse_support_turbo([9, 1, 2]), ([], [1, 2]))
        self.assertEqual(rt.parse_support_turbo(b''), ([], []))

    def test_after_list_and_remaps(self):
        after = [0] * 16
        after[0] = 2          # A -> B
        after[14] = 94        # Select -> Start
        after[1] = 2          # B -> B counts as unchanged
        self.assertEqual(rt.remaps(after), {'A': 'B', 'Select': 'Start'})

    def test_parse_turbo(self):
        data = [8, 0, 0, 0x05, 0x01, 0x00, 0x00, 0x80, 0x80, 88, 2, 88, 2]
        t = rt.parse_turbo(data)
        self.assertEqual(t['speed_ms'], 80)
        self.assertEqual([i for i, b in enumerate(t['turbo']) if b], [0, 2, 8])
        self.assertEqual([i for i, b in enumerate(t['auto']) if b], [15, 23])
        self.assertIsNone(rt.parse_turbo([1, 2]))

    def test_issued_key(self):
        p = reply(0x1F, [3, 7, 9])
        self.assertEqual(rt.parse_issued_key(p), bytes([7, 9]))
        self.assertIsNone(rt.parse_issued_key(reply(0x1D, [3, 7, 9])))


class WriteTest(unittest.TestCase):
    def test_key_change_split_and_headers(self):
        seq = kl.Sequence()
        after = list(range(1, 17))
        p0, p1 = rt.key_change_packets(after, seq, rnd=0x33)
        self.assertEqual(len(p0), 20)
        self.assertEqual(len(p1), 7)
        # bit7_5 = 0, len 20 | bit7 0, index 0, low 0
        self.assertEqual(list(p0[:5]), [0x36, 20, 0x00, 0x33, 16])
        self.assertEqual(list(p0[5:19]), after[:14])
        # bit7_5 = 7, len 7 | bit7 1, index 1, low 1
        self.assertEqual(list(p1[:4]), [0x36, (7 << 5) | 7, 0x80 | (1 << 3) | 1, 0x33])
        self.assertEqual(list(p1[4:6]), after[14:])
        for p in (p0, p1):
            self.assertEqual(p[-1], kl.crc8(p[:-1]))
        self.assertEqual(seq.bit7_5, 6)
        self.assertEqual(seq.next(), 0x02)

    def test_key_change_round_trip(self):
        after = [0] * 16
        after[3] = 1
        after[15] = 93
        pkts = rt.key_change_packets(after, kl.Sequence())
        self.assertEqual(rt.parse_after_keys(rt.join_pages(pkts)), after)

    def test_key_change_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            rt.key_change_packets([0] * 15, kl.Sequence())
        with self.assertRaises(ValueError):
            rt.key_change_packets([256] + [0] * 15, kl.Sequence())

    def test_turbo_packet_layout(self):
        seq = kl.Sequence()
        seq.bit7_5 = 3
        turbo = [1, 0, 1] + [0] * 5 + [1]
        auto = [0] * 15 + [1]
        p = rt.turbo_packet(200, turbo, auto, seq, rnd=0x44)
        self.assertEqual(len(p), 19)
        self.assertEqual(list(p[:-1]), [0x34, (3 << 5) | 19, 0x00, 0x44, 13, 20, 0, 0,
                                        0x05, 0x01, 0x00, 0x00, 0x80, 0x00, 88, 2, 88, 2])
        self.assertEqual(p[-1], kl.crc8(p[:-1]))
        self.assertEqual(seq.bit7_5, 2)

    def test_turbo_round_trip(self):
        turbo = [i % 3 == 0 for i in range(24)]
        auto = [i in (0, 7, 23) for i in range(24)]
        p = rt.turbo_packet(50, turbo, auto, kl.Sequence())
        self.assertEqual(rt.data_length(p), len(p))
        t = rt.parse_turbo(rt.join_pages([p]))
        self.assertEqual(t['speed_ms'], 50)
        self.assertEqual(t['turbo'], [int(b) for b in turbo])
        self.assertEqual(t['auto'], [int(b) for b in auto])

    def test_turbo_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            rt.turbo_packet(200, [0] * 25, [], kl.Sequence())
        with self.assertRaises(ValueError):
            rt.turbo_packet(5000, [], [], kl.Sequence())

    def test_bit7_5_wraps_like_dll(self):
        seq = kl.Sequence()
        got = []
        for _ in range(9):
            got.append(rt.turbo_packet(200, [], [], seq, rnd=0)[1] >> 5)
        self.assertEqual(got, [0, 7, 6, 5, 4, 3, 2, 1, 0])


if __name__ == '__main__':
    unittest.main()
