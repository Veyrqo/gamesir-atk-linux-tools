"""ATK Axe Pro KeyLinker protocol helpers (vendors/atk/keylinker.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import keylinker as kl


class KeyLinkerTest(unittest.TestCase):
    def test_crc_table_spot_values(self):
        # values from KeyLinkerlib CRCD7_Table
        self.assertEqual(kl._CRC_TABLE[:8], (0, 121, 242, 139, 51, 74, 193, 184))
        self.assertEqual(kl._CRC_TABLE[255], 40)
        self.assertEqual(len(kl._CRC_TABLE), 256)

    def test_heartbeat_layout_and_crc(self):
        p = kl.heartbeat_packet(seq=0x81, rnd=0x42)
        self.assertEqual(list(p[:10]), [0x1D, 11, 0x81, 0x42, 5, 0xDF, 0xAB, 0, 0, 0])
        self.assertEqual(len(p), 11)
        self.assertEqual(p[10], kl.crc8(p[:10]))

    def test_encrypt_decode_round_trip(self):
        for seq in range(256):
            for rnd in range(0, 256, 7):
                p = kl.heartbeat_packet(seq, rnd)
                self.assertEqual(kl.decode(kl.encrypt(p)), p)

    def test_encrypt_changes_bytes_but_keeps_length(self):
        p = kl.heartbeat_packet(1, 2)
        e = kl.encrypt(p)
        self.assertEqual(len(e), len(p))
        self.assertNotEqual(e, p)

    def test_sequence_toggles_bit7_and_counts_low_bits(self):
        s = kl.Sequence()
        self.assertEqual([s.next() for _ in range(4)], [0x00, 0x81, 0x02, 0x83])

    def test_wrap_and_unwrap(self):
        rep = kl.wrap(b'\x01\x02\x03', tag=7)
        self.assertEqual(list(rep), [0x80, 0xF9, 7, 0, 3, 1, 2, 3])
        # an input report as hidraw returns it: report id first
        tag, pkt = kl.unwrap(bytes([0x80, 0xF9, 7, 0, 3, 9, 8, 7, 0, 0]))
        self.assertEqual((tag, pkt), (7, b'\x09\x08\x07'))

    def test_battery_steps(self):
        def reply(nibble):
            return bytes([0x1D, 11, 0, 0, 5, 0xDF, 0xAA, 0, nibble << 4, 0, 0])
        self.assertEqual(kl.parse_battery(reply(0x8)), (100, False))
        self.assertEqual(kl.parse_battery(reply(0x4)), (67, False))
        self.assertEqual(kl.parse_battery(reply(0x2)), (33, False))
        self.assertEqual(kl.parse_battery(reply(0x0)), (0, False))
        self.assertEqual(kl.parse_battery(reply(0x9)), (100, True))
        self.assertEqual(kl.parse_battery(reply(0x3)), (33, True))

    def test_non_battery_reply_is_ignored(self):
        self.assertIsNone(kl.parse_battery(bytes(11)))
        self.assertIsNone(kl.parse_battery(bytes([0, 0, 0, 0, 0, 0xDF, 0xAA, 0, 0x80])))

    def test_live_input_events(self):
        st = kl.new_input_state()
        kl.apply_event(st, kl.EV_KEY, 304, 1)          # A down
        kl.apply_event(st, kl.EV_ABS, 0, -32768)       # LX full left
        kl.apply_event(st, kl.EV_ABS, 5, 255)          # RT full
        kl.apply_event(st, kl.EV_ABS, 17, -1)          # d-pad up
        kl.apply_event(st, kl.EV_KEY, 999, 1)          # unknown key: ignored
        self.assertTrue(st['buttons']['A'])
        self.assertFalse(st['buttons']['B'])
        self.assertEqual((st['lx'], st['rt'], st['dpad']), (-1.0, 1.0, [0, -1]))
        kl.apply_event(st, kl.EV_KEY, 304, 0)
        self.assertFalse(st['buttons']['A'])

    def test_receiver_docked_reads_only_usb_ids(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            def dev(name, vid, pid):
                os.mkdir(os.path.join(root, name))
                open(os.path.join(root, name, 'idVendor'), 'w').write(vid + '\n')
                open(os.path.join(root, name, 'idProduct'), 'w').write(pid + '\n')
            dev('6-1', '3537', '0575')          # GameSir dock
            os.mkdir(os.path.join(root, '6-0:1.0'))   # interface: no ids
            self.assertFalse(kl.receiver_docked(root))
            dev('6-2', '1a34', 'f517')          # ATK receiver in update mode
            self.assertTrue(kl.receiver_docked(root))



class DecodeLengthTest(unittest.TestCase):
    def test_a_packet_the_keys_cannot_cover_decodes_to_nothing(self):
        # under 4 bytes used to come back as zeros that pass the crc; over 20
        # ran off the key tables (IndexError past every except AtkError)
        for n in (0, 2, 3, 21, 59):
            self.assertEqual(kl.decode(bytes(n)), b'', n)

    def test_a_full_page_still_round_trips(self):
        body = bytes(range(19))
        plain = body + bytes([kl.crc8(body)])
        self.assertEqual(kl.decode(kl.encrypt(plain)), plain)

if __name__ == '__main__':
    unittest.main()
