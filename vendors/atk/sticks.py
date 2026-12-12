"""ATK Axe Pro - KeyLinker stick ("rocker") and trigger settings.

Read from KeyLinkerlib.dll (atk-il.txt) and the ATK HUB renderer. Plaintext
only: callers encrypt()/wrap() and check the reply crc themselves, as
keylinker.query_battery does.

Requests (readRockerData @113c, readTriggerData @11f4):
    [0xB1, 6, seq, rnd, 0x00, crc8]      sticks
    [0xB2, 6, seq, rnd, 0x00, crc8]      triggers
seq comes from sequenceNumber() (keylinker.Sequence.next()).

Reply (receiveRockerData @12ac; receiveTriggerData is the same body, same
offsets): exactly 20 plaintext bytes, otherwise the DLL does not decode it.
    0..3   opcode, length, seq, random (not checked by the DLL)
    4      data length (UNVERIFIED: the DLL ignores it; the write sends 14)
    5..11  left side  (stick: left stick, trigger: UNVERIFIED LT)
    12..18 right side (stick: right stick, trigger: UNVERIFIED RT)
    19     crc8
Each side, in struct order (names from key-linker-lib.node,
RockerTriggerDataStructNapi; offset in the side's 7 bytes):
    +0 midpointDeadZone  centre dead zone. The HUB slider is 0..40 and writes
                         the value unscaled (percent of travel).
    +1 edgeDeadZone      outer dead zone. The HUB never shows or changes it,
                         it only writes back what it read. UNVERIFIED: unit
                         and direction.
    +2 x1  +3 y1         first sensitivity-curve point, 0..255 (HUB: percent
    +4 x2  +5 y2         second point                    * 2.55). The curve
                         runs (0,0) -> (x1,y1) -> (x2,y2) -> (255,255).
    +6 flags  bit0 xreverse (invert X), bit1 yreverse (invert Y),
              bit2 exchange (the HUB's "Controller Function Switch": it sets
              left and right together; swaps the two sticks).
The DLL splits the flag byte with ch_binary(b, 8) (MSB-first string) and
takes characters 7, 6, 5, i.e. bits 0, 1, 2.

The curve preset name (default / immediate / delay / custom) is not on the
pad: the HUB keeps it in localStorage and only writes the points.

Write (writeRockerData @1474, writeTriggerData @15e4): one 20-byte packet.
    [op, (seq7_5 << 5) | 20, seq, rnd, 14, left 7 bytes, right 7 bytes, crc8]
op is 0x31 for sticks and 0x32 for triggers. writeBasicData(op, 0, 20) puts
the 3-bit down counter sequenceBit7_5 in the top bits of the length byte and
the usual sequence byte (bit7 | 0 << 3 | bit0_3) at byte 2. The trigger write
keeps only bit2 (exchange) of the flag byte (flags = exchange * 4); xreverse
and yreverse are not sent for triggers. After the packet the DLL toggles bit7,
counts bit0_3 0..7 and steps sequenceBit7_5 0 -> 7 -> 6 ... -> 1 -> 0 (the
same counter every other write* method uses).

The HUB reads sticks (0xB1) on connect and writes the whole struct back after
each change (read-modify-write). It never calls readTriggerData or
writeTriggerData: UNVERIFIED that the Axe Pro answers 0xB2 at all.
"""
import random

from .keylinker import crc8

OP_READ_ROCKER = 0xB1
OP_READ_TRIGGER = 0xB2
OP_WRITE_ROCKER = 0x31
OP_WRITE_TRIGGER = 0x32

REPLY_LEN = 20
DATA_LEN = 14                  # byte 4 of the write: 2 sides * 7 bytes

SIDES = ('left', 'right')
BYTE_FIELDS = ('midpoint_dead_zone', 'edge_dead_zone', 'x1', 'y1', 'x2', 'y2')
FLAG_FIELDS = ('x_reverse', 'y_reverse', 'exchange')     # bits 0, 1, 2


def _read_packet(op, seq, rnd):
    rnd = random.randrange(256) if rnd is None else rnd
    body = [op, 6, seq & 0xFF, rnd & 0xFF, 0]
    return bytes(body + [crc8(body)])


def read_rocker_packet(seq, rnd=None):
    """Plaintext readRockerData request."""
    return _read_packet(OP_READ_ROCKER, seq, rnd)


def read_trigger_packet(seq, rnd=None):
    """Plaintext readTriggerData request. UNVERIFIED: the HUB never sends it."""
    return _read_packet(OP_READ_TRIGGER, seq, rnd)


def _parse(plain):
    if len(plain) != REPLY_LEN:
        return None
    out = {}
    for side, base in zip(SIDES, (5, 12)):
        d = {name: plain[base + i] for i, name in enumerate(BYTE_FIELDS)}
        flags = plain[base + 6]
        for bit, name in enumerate(FLAG_FIELDS):
            d[name] = (flags >> bit) & 1
        out[side] = d
    return out


def parse_rocker(plain):
    """receiveRockerData: {'left': {...}, 'right': {...}}, or None when the
    reply is not 20 bytes."""
    return _parse(plain)


def parse_trigger(plain):
    """receiveTriggerData (same decoder as the sticks). left/right are
    UNVERIFIED as LT/RT, and only 'exchange' is ever written back."""
    return _parse(plain)


def _write_header(op, seq_source, rnd):
    """writeBasicData(op, 0, 20) plus the sequence step that follows it.

    keylinker.Sequence has no sequenceBit7_5, so it is kept on the same
    object (attribute bit7_5, starts at 0 like the DLL's static) so that every
    writer sharing one Sequence steps one counter, as in the DLL."""
    rnd = random.randrange(256) if rnd is None else rnd
    b75 = getattr(seq_source, 'bit7_5', 0)
    seq = seq_source.next()            # bit7 | 0 << 3 | bit0_3, then steps both
    seq_source.bit7_5 = (b75 or 8) - 1
    return [op, ((b75 & 7) << 5) | REPLY_LEN, seq & 0xFF, rnd & 0xFF, DATA_LEN]


def _byte(v, name):
    v = int(v)
    if not 0 <= v <= 255:
        raise ValueError(f'{name}={v} outside 0..255')
    return v


def _bit(v, name):
    v = int(v)
    if v not in (0, 1):
        raise ValueError(f'{name}={v} must be 0 or 1')
    return v


def _write(op, settings, seq_source, rnd, flag_mask):
    body = _write_header(op, seq_source, rnd)
    for side in SIDES:
        d = settings[side]
        body += [_byte(d[name], f'{side}.{name}') for name in BYTE_FIELDS]
        flags = 0
        for bit, name in enumerate(FLAG_FIELDS):
            flags |= _bit(d.get(name, 0), f'{side}.{name}') << bit
        body.append(flags & flag_mask)
    return [bytes(body + [crc8(body)])]


def write_rocker_packets(settings, seq_source, rnd=None):
    """writeRockerData: [one plaintext packet]. settings has the shape
    parse_rocker returns; send the full struct (read, change, write)."""
    return _write(OP_WRITE_ROCKER, settings, seq_source, rnd, 0x07)


def write_trigger_packets(settings, seq_source, rnd=None):
    """writeTriggerData: [one plaintext packet]; x_reverse / y_reverse are
    dropped (the DLL sends exchange * 4 only). UNVERIFIED on the Axe Pro."""
    return _write(OP_WRITE_TRIGGER, settings, seq_source, rnd, 0x04)
