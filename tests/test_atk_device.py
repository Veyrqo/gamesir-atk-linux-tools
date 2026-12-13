"""read_settings() against replies captured from a real Axe Pro (2026-12-12).
No hardware: a fake session answers each request with the recorded reply."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vendors.atk import device
from vendors.atk import keylinker as kl

H = bytes.fromhex
# (opcode, page, selector) -> decoded reply, as read from the pad
REPLIES = {
    (0xB0, 0, 1): H('19 10 00 a2 0a 03 03 03 01 c3 03 01 02 c0 00 27'),            # feature
    (0xB1, 0, 0): H('19 14 00 75 0e 05 0f 54 54 a8 a8 00 05 0f 55 55 aa aa 00 d4'),
    (0xB2, 0, 0): H('19 14 00 8c 0e 14 14 55 55 aa aa 00 14 14 55 55 aa aa 00 de'),
    (0xB3, 0, 0): H('19 0e 00 d2 08 00 00 00 00 60 ea 00 00 ed'),
    (0xB7, 0, 0): H('19 14 00 db 18 ff 00 00 00 00 00 00 ff 00 10 80 40 00 00 7a'),
    (0xB7, 1, 0): H('19 0f 81 25 ff 40 80 80 80 80 80 a0 80 ff 28'),
    (0xB0, 0, 3): H('19 0f 00 a9 09 10 01 88 0d 84 0b 82 5d 82 0a'),            # before keys
    (0xB6, 0, 0): H('19 14 00 14 10' + ' 00' * 14 + ' 51'),
    (0xB6, 1, 0): H('19 07 81 65 00 00 cd'),
    (0xB4, 0, 0): H('19 13 00 7e 0d 05 00 00 00 00 00 00 00 00 58 02 58 02 ad'),
    (0xB0, 0, 5): H('19 11 00 b5 0b 12 12 13 0d 84 01 88 0b 82 5d 82 2f'),      # macro keys
    (0xB5, 0, 0): H('19 0d 00 11 01 28 00 88 00 10 28 00 7e'),
    (0xB5, 0, 1): H('19 0d 00 69 01 28 00 88 00 20 28 00 43'),
    (0xB5, 0, 6): H('19 0d 00 4c 01 28 00 88 02 00 28 00 85'),
    (0xB5, 0, 7): H('19 0d 00 a4 01 28 00 88 01 00 28 00 6c'),
}


class FakeSession:
    def __init__(self):
        self.seq = kl.Sequence()
        self.sent = []

    def transact(self, plain):
        self.sent.append(plain)
        op, page = plain[0], plain[4]
        sel = plain[5] if op in (0xB0, 0xB5) else 0
        if op not in device.READ_OPS:
            raise AssertionError('a write was sent')
        return REPLIES[(op, page, sel)]


class ReadSettingsTest(unittest.TestCase):
    def test_reads_every_group_from_recorded_replies(self):
        s = FakeSession()
        cfg = device.read_settings(s)
        self.assertEqual(cfg['sticks']['left']['midpoint_dead_zone'], 5)
        self.assertEqual(cfg['triggers']['right']['midpoint_dead_zone'], 20)
        self.assertEqual(cfg['motor']['motor1'], 0)
        self.assertEqual(len(cfg['lights']), 4)
        self.assertEqual(cfg['remap'], [0] * 16)
        self.assertEqual(cfg['turbo']['speed_ms'], 50)
        self.assertEqual(sorted(cfg['macros']), [0, 1, 6, 7])
        self.assertEqual(cfg['macro_keys'][:6], [18, 19, 13, 14, 15, 16])
        # macro 0 holds the 15th key of the pad's list (L3, code 11) for 200 ms
        step = cfg['macros'][0]['steps'][0]
        self.assertEqual((step['time'], step['states'][14]), (200, 1))
        self.assertTrue(all(p[0] in device.READ_OPS for p in s.sent))

    def test_a_write_opcode_is_refused(self):
        s = device.Session.__new__(device.Session)
        s._tag = 0
        with self.assertRaises(device.AtkError):
            s.transact(bytes([0x31, 6, 0, 0, 0, 0]))

    def test_a_page_the_pad_never_answers_ends_the_read(self):
        # seen on the pad: the macro reply's length byte sometimes says 7 steps
        # while page 0 holds the only step and pages 1-2 get no answer
        class Pad(FakeSession):
            def transact(self, plain):
                if plain[0] == 0xB5 and plain[4] > 0:
                    raise device.AtkError('no reply to 0xb5')
                if plain[0] == 0xB5 and plain[5] == 7:
                    return H('19 0d 00 a4 07 28 00 88 01 00 28 00 6c')
                return super().transact(plain)
        m = device._read_macro(Pad(), 7)
        self.assertEqual(len(m['steps']), 1)
        self.assertEqual(m['steps'][0]['time'], 200)

    def test_a_short_page_is_the_last_one(self):
        # measured 2026-12-13: each paddle macro answers one 13-byte page whose
        # length byte says 3 pages; asking for page 1 cost a 1 s timeout per slot
        # (4 s of every settings read). A page shorter than a full one ends it.
        asked = []

        class Pad(FakeSession):
            def transact(self, plain):
                if plain[0] == 0xB5:
                    asked.append(plain[4])
                    if plain[4] > 0:
                        raise device.AtkError('no reply to 0xb5')
                    return H('19 0d 00 a4 07 28 00 88 01 00 28 00 6c')
                return super().transact(plain)
        device._read_macro(Pad(), 7)
        self.assertEqual(asked, [0])


class FakeStickPad:
    """Holds the 14 stick bytes; answers 0xB1 reads, applies 0x31 writes
    (unless told to drop them)."""

    def __init__(self, data):
        self.seq = kl.Sequence()
        self.data = list(data)
        self.drop = 0                       # how many next writes to lose
        self.writes = 0

    def transact(self, plain):
        assert plain[0] == 0xB1
        body = [0x19, 20, 0, 0, 14] + self.data
        return bytes(body + [kl.crc8(body)])

    def write(self, plain):
        assert plain[0] == 0x31 and kl.crc8(plain[:-1]) == plain[-1]
        self.writes += 1
        if self.drop:
            self.drop -= 1
            return
        self.data = list(plain[5:19])


class ApplyGroupTest(unittest.TestCase):
    START = [5, 15, 84, 84, 168, 168, 0, 5, 15, 85, 85, 170, 170, 0]

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_apply(self, pad, change):
        cur = device._read_sticks(pad)
        new = {k: dict(v) for k, v in cur.items()}
        change(new)
        return device.apply_group(pad, 'sticks', new, self.tmp.name, write_packet=pad.write)

    def test_write_is_read_back(self):
        pad = FakeStickPad(self.START)
        ok, msg = self.run_apply(pad, lambda n: n['left'].update(midpoint_dead_zone=6))
        self.assertTrue(ok, msg)
        self.assertEqual(pad.data[0], 6)
        self.assertEqual(pad.writes, 1)
        self.assertEqual(len(os.listdir(self.tmp.name)), 1)     # recovery file kept

    def test_a_dropped_write_is_sent_again(self):
        pad = FakeStickPad(self.START)
        pad.drop = 1
        ok, _msg = self.run_apply(pad, lambda n: n['right'].update(x_reverse=1))
        self.assertTrue(ok)
        self.assertEqual((pad.data[13], pad.writes), (1, 2))

    def test_a_pad_that_never_keeps_it_reports_failure(self):
        pad = FakeStickPad(self.START)
        pad.drop = 2
        ok, msg = self.run_apply(pad, lambda n: n['left'].update(edge_dead_zone=20))
        self.assertFalse(ok)
        self.assertIn('original settings restored', msg)
        self.assertEqual(pad.data, self.START)

    def test_a_read_back_without_reply_restores_the_old_values(self):
        # the write lands, then the pad misses one read: the snapshot goes back
        pad = FakeStickPad(self.START)
        answer = pad.transact
        fail = {'next': False}

        def transact(plain):
            if fail['next']:
                fail['next'] = False
                raise device.AtkError('no reply to 0xb1')
            return answer(plain)

        def write(plain):
            FakeStickPad.write(pad, plain)
            fail['next'] = pad.data != self.START      # the new values just landed
        pad.transact, pad.write = transact, write
        cur = device._read_sticks(pad)
        new = {k: dict(v) for k, v in cur.items()}
        new['left']['midpoint_dead_zone'] = 6
        ok, msg = device.apply_group(pad, 'sticks', new, self.tmp.name, write_packet=pad.write)
        self.assertFalse(ok)
        self.assertIn('original settings restored', msg)
        self.assertEqual(pad.data, self.START)

    def test_a_pad_gone_mid_write_reports_the_recovery_file(self):
        # the pad vanishes after the first write: no exception, the file is named
        pad = FakeStickPad(self.START)
        answer = pad.transact
        gone = {'yes': False}

        def transact(plain):
            if gone['yes']:
                raise device.AtkError('no reply to 0xb1')
            return answer(plain)

        def write(plain):
            if gone['yes']:
                raise OSError(19, 'No such device')
            FakeStickPad.write(pad, plain)
            gone['yes'] = True
        pad.transact, pad.write = transact, write
        cur = device._read_sticks(pad)
        new = {k: dict(v) for k, v in cur.items()}
        new['left']['midpoint_dead_zone'] = 6
        ok, msg = device.apply_group(pad, 'sticks', new, self.tmp.name, write_packet=pad.write)
        self.assertFalse(ok)
        self.assertIn('recovery NOT confirmed', msg)
        self.assertIn(os.listdir(self.tmp.name)[0], msg)

    def test_a_garbled_read_back_restores_the_old_values(self):
        # a reply with a good CRC but the wrong length parses to None
        pad = FakeStickPad(self.START)
        answer = pad.transact
        fail = {'next': False}

        def transact(plain):
            if fail['next']:
                fail['next'] = False
                body = [0x19, 10, 0, 0, 4, 1, 2, 3, 4]
                return bytes(body + [kl.crc8(body)])
            return answer(plain)

        def write(plain):
            FakeStickPad.write(pad, plain)
            fail['next'] = pad.data != self.START
        pad.transact, pad.write = transact, write
        cur = device._read_sticks(pad)
        new = {k: dict(v) for k, v in cur.items()}
        new['left']['midpoint_dead_zone'] = 6
        ok, msg = device.apply_group(pad, 'sticks', new, self.tmp.name, write_packet=pad.write)
        self.assertFalse(ok)
        self.assertIn('original settings restored', msg)
        self.assertEqual(pad.data, self.START)

    def test_two_snapshots_in_one_second_both_stay(self):
        a = device._save_recovery(self.tmp.name, 'motor', {'motor1': 1})
        b = device._save_recovery(self.tmp.name, 'motor', {'motor1': 2})
        self.assertNotEqual(a, b)
        self.assertEqual(len(os.listdir(self.tmp.name)), 2)

    def test_only_write_opcodes_go_through_send_write(self):
        s = device.Session.__new__(device.Session)
        s._tag = 0
        with self.assertRaises(device.AtkError):
            device._send_write(s, bytes([0xB1, 6, 0, 0, 0, 0]))

    def test_every_group_reads_and_builds_valid_write_packets(self):
        for name in ('sticks', 'triggers', 'motor', 'lights', 'remap', 'turbo',
                     'macro:0', 'macro:6'):
            read, packets, project = device.group_ops(name)
            value = read(FakeSession())
            self.assertIsNotNone(value, name)
            project(value)                          # must accept what read returns
            pkts = packets(value, kl.Sequence())
            self.assertTrue(pkts, name)
            for plain in pkts:
                self.assertIn(plain[0], device.WRITE_OPS, name)
                self.assertEqual(kl.crc8(plain[:-1]), plain[-1], name)

    def test_an_emptied_macro_verifies_against_what_the_pad_keeps(self):
        # the DLL writes an empty macro as three zero bytes: cycle and burst go
        # too, so the pad reads back cycle 0 / burst 0 whatever the page showed
        from vendors.atk import macro_feature as mf
        new = {'macro_index': 0, 'cycle_time': 200, 'burst_mode': 1, 'steps': []}
        kept = mf.parse_macro(mf.macro_payload(new)[1:], 0)
        self.assertEqual(device._macro_projection(new), device._macro_projection(kept))


if __name__ == '__main__':
    unittest.main()
