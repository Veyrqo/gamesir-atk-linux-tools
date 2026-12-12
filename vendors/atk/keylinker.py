"""ATK Axe / Axe Pro - KeyLinker protocol over the 2.4 GHz receiver.

Read from ATK HUB 3.2.36: the renderer (key-linker controller) wraps every
packet, and KeyLinkerlib.dll (C++/CLI) builds and scrambles it.

HID (vendor interface, usage page 0xFF10, output report 0x80):
    out: [0x80, 0xF9, tag, 0x00, len, packet...]
    in:  [report id, ?, tag, ?, len, packet...]   (reply matched by tag)

Packet (plaintext): [opcode, length, seq, random, payload..., crc8]
where length = len(payload) + 5 and crc8 covers every byte before it. On the
wire the packet is scrambled with encrypt()/decode() below. The scheme matches
the KeyLinker BLE protocol other projects decoded, but ATK uses its own keys
and two different constants (+110 / -87).
"""
import random

ID_VENDOR = 0x413D
RECEIVER_PID = 0x2131          # AXE Pro 2.4 GHz receiver; in the dock it re-enumerates
                               # as 1a34:f517 "Receiver Update" - never write to that
USAGE_PAGE = 0xFF10
REPORT_ID = 0x80
WRAP = 0xF9

OP_HEARTBEAT = 0x1D            # also carries the battery reply

# CRC-8 lookup table, copied as-is from KeyLinkerlib (CRCD7_Table), init 0
_CRC_TABLE = (
    0, 121, 242, 139, 51, 74, 193, 184, 102, 31, 148, 237, 85, 44, 167, 222, 204, 181,
    62, 71, 255, 134, 13, 116, 170, 211, 88, 33, 153, 224, 107, 18, 79, 54, 189, 196,
    124, 5, 142, 247, 41, 80, 219, 162, 26, 99, 232, 145, 131, 250, 113, 8, 176, 201,
    66, 59, 229, 156, 23, 110, 214, 175, 36, 93, 158, 231, 108, 21, 173, 212, 95, 38,
    248, 129, 10, 115, 203, 178, 57, 64, 82, 43, 160, 217, 97, 24, 147, 234, 52, 77,
    198, 191, 7, 126, 245, 140, 209, 168, 35, 90, 226, 155, 16, 105, 183, 206, 69, 60,
    132, 253, 118, 15, 29, 100, 239, 150, 46, 87, 220, 165, 123, 2, 137, 240, 72, 49,
    186, 195, 235, 146, 25, 96, 216, 161, 42, 83, 141, 244, 127, 6, 190, 199, 76, 53,
    39, 94, 213, 172, 20, 109, 230, 159, 65, 56, 179, 202, 114, 11, 128, 249, 164, 221,
    86, 47, 151, 238, 101, 28, 194, 187, 48, 73, 241, 136, 3, 122, 104, 17, 154, 227,
    91, 34, 169, 208, 14, 119, 252, 133, 61, 68, 207, 182, 117, 12, 135, 254, 70, 63,
    180, 205, 19, 106, 225, 152, 32, 89, 210, 171, 185, 192, 75, 50, 138, 243, 120, 1,
    223, 166, 45, 84, 236, 149, 30, 103, 58, 67, 200, 177, 9, 112, 251, 130, 92, 37,
    174, 215, 111, 22, 157, 228, 246, 143, 4, 125, 197, 188, 55, 78, 144, 233, 98, 27,
    163, 218, 81, 40,
)

SEND_DATA_KEY = (82, 206, 97, 90, 183, 88, 234, 160, 105, 60, 155, 198, 191, 253, 139)
SERIAL_KEY = (107, 124, 5, 142, 247, 145, 131, 41, 80, 219, 162, 113, 59, 79, 189, 196,
              157, 99, 232, 110, 236, 103, 58, 67, 78, 177, 251, 188, 92, 9, 112, 125,
              174, 200, 233, 215, 111, 149, 157, 228)


def crc8(data):
    c = 0
    for b in data:
        c = _CRC_TABLE[c ^ (b & 0xFF)]
    return c


def encrypt(plain):
    """KeyLinkerlib encrypt(): scramble a plaintext packet for sending."""
    p = list(plain)
    n = len(p)
    o = [0] * n
    s = p[2] + p[3]
    o[0] = (p[0] ^ (s + 110)) & 0xFF
    o[1] = (p[1] ^ (s - 87)) & 0xFF
    o[2] = ((p[2] - 173) ^ p[3]) & 0xFF
    o[3] = ((p[3] + 191) ^ 219) & 0xFF
    for i in range(4, n - 1):
        o[i] = (p[i] ^ (s - SEND_DATA_KEY[i - 4])) & 0xFF
    o[n - 1] = p[n - 1]
    off = (o[3] & 2) * 10
    return bytes((o[i] ^ SERIAL_KEY[off + i]) & 0xFF for i in range(n))


def decode(wire):
    """KeyLinkerlib decode(): unscramble a received packet."""
    w = list(wire)
    n = len(w)
    if n < 4:
        return bytes(n)
    off = 20 if (w[3] ^ SERIAL_KEY[3]) & 2 else 0
    o = [(w[i] ^ SERIAL_KEY[off + i]) & 0xFF for i in range(n)]
    o[3] = ((o[3] ^ 219) - 191) & 0xFF
    o[2] = ((o[3] ^ o[2]) + 173) & 0xFF
    s = o[2] + o[3]
    o[1] = (o[1] ^ (s - 87)) & 0xFF
    o[0] = (o[0] ^ (s + 110)) & 0xFF
    for i in range(4, n - 1):
        o[i] = (o[i] ^ (s - SEND_DATA_KEY[i - 4])) & 0xFF
    return bytes(o)


class Sequence:
    """KeyLinkerlib sequenceNumber(): bit 7 toggles, bits 0-2 count 0..7."""

    def __init__(self):
        self.bit7 = 0
        self.low = 0

    def next(self):
        seq = (self.bit7 << 7) | self.low
        self.bit7 ^= 1
        self.low = (self.low + 1) % 8
        return seq


def heartbeat_packet(seq, rnd=None):
    """Plaintext heartbeat (getHeartbeat): its reply carries the battery."""
    rnd = random.randrange(256) if rnd is None else rnd
    body = [OP_HEARTBEAT, 11, seq & 0xFF, rnd & 0xFF, 5, 0xDF, 0xAB, 0, 0, 0]
    return bytes(body + [crc8(body)])


def wrap(packet, tag):
    """Renderer getCmd(): the HID output report around one scrambled packet."""
    return bytes([REPORT_ID, WRAP, tag & 0xFF, 0, len(packet)]) + packet


def unwrap(report):
    """Strip the report id and header from an input report -> (tag, packet)."""
    r = bytes(report)
    length = r[4]
    return r[2], r[5:5 + length]


def parse_battery(plain):
    """KeyLinkerlib receiveDeviceBattery() + the renderer's getBattery().

    The pad reports four steps only. Returns (percent, charging) or None when
    the packet is not a battery reply.
    """
    if len(plain) <= 9 or plain[5] != 0xDF or plain[6] != 0xAA:
        return None
    nib = plain[8] >> 4
    level = {0: 5, 1: 1, 2: 6, 3: 2, 4: 7, 5: 3, 8: 8, 9: 4}.get(nib, 1)
    if level <= 4:
        return round((level - 1) / 3 * 100), True
    return round((level - 5) / 3 * 100), False
