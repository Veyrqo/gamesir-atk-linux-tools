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
import struct

ID_VENDOR = 0x413D
RECEIVER_PID = 0x2131          # AXE Pro 2.4 GHz receiver; in the dock it re-enumerates
                               # as 1a34:f517 "Receiver Update" - never write to that
DOCK_ID = (0x1A34, 0xF517)     # the receiver while the pad sits in the dock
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
    if not 4 <= n <= len(SEND_DATA_KEY) + 5:
        # outside what the key tables cover (4..20 bytes): nothing, so the
        # caller's crc check fails instead of zeros passing it or an IndexError
        return b''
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


# --- receiver I/O (Linux hidraw) --------------------------------------------
def find_receiver():
    """(devnode, accessible) for the Axe Pro receiver's vendor interface, or
    (None, False). Only 413d:2131 with usage page 0xFF10; never the dock's
    update mode (1a34:f517)."""
    import glob
    import os
    for h in sorted(glob.glob('/sys/class/hidraw/hidraw*')):
        try:
            uevent = open(h + '/device/uevent').read()
            desc = open(h + '/device/report_descriptor', 'rb').read()
        except OSError:
            continue
        if f'HID_ID=0003:0000{ID_VENDOR:04X}:0000{RECEIVER_PID:04X}' not in uevent:
            continue
        if desc[:3] == bytes([0x06, USAGE_PAGE & 0xFF, USAGE_PAGE >> 8]):
            node = '/dev/' + os.path.basename(h)
            return node, os.access(node, os.R_OK | os.W_OK)
    return None, False


def receiver_docked(usb_root='/sys/bus/usb/devices'):
    """True when the receiver is in its dock / update mode (1a34:f517). Only
    reads the USB ids from sysfs; the device itself is never opened."""
    import glob
    for d in glob.glob(usb_root + '/*'):
        try:
            vid = int(open(d + '/idVendor').read(), 16)
            pid = int(open(d + '/idProduct').read(), 16)
        except (OSError, ValueError):
            continue
        if (vid, pid) == DOCK_ID:
            return True
    return False


def query_battery(node, seq, tag=1, timeout=1.0):
    """Send one heartbeat and return (percent, charging), or None when the pad
    does not answer (asleep / off / in the dock). Reads only."""
    import os
    import select
    import time
    fd = os.open(node, os.O_RDWR)
    try:
        os.write(fd, wrap(encrypt(heartbeat_packet(seq.next())), tag).ljust(64, b'\0'))
        end = time.time() + timeout
        while time.time() < end:
            if not select.select([fd], [], [], 0.05)[0]:
                continue
            got_tag, pkt = unwrap(os.read(fd, 64))
            if got_tag != tag:
                continue
            plain = decode(pkt)
            if len(plain) < 2 or crc8(plain[:-1]) != plain[-1]:
                return None
            return parse_battery(plain)
    finally:
        os.close(fd)
    return None


# --- live input (the pad's xpad evdev node, read-only) ----------------------
# xpad key codes -> button names (A/B/X/Y follow the Xbox layout printed on the pad)
BUTTONS = {304: 'A', 305: 'B', 307: 'X', 308: 'Y', 310: 'LB', 311: 'RB',
           314: 'View', 315: 'Menu', 316: 'Home', 317: 'LS', 318: 'RS'}
EV_KEY, EV_ABS = 0x01, 0x03
INPUT_EVENT = struct.Struct('llHHi')     # struct input_event on 64-bit Linux


def new_input_state():
    return {'buttons': {n: False for n in BUTTONS.values()},
            'lx': 0.0, 'ly': 0.0, 'rx': 0.0, 'ry': 0.0, 'lt': 0.0, 'rt': 0.0,
            'dpad': [0, 0]}


def apply_event(st, etype, code, value):
    """Fold one evdev event into the input state (xpad ranges: sticks
    -32768..32767 with up negative, triggers 0..255, d-pad hat -1..1)."""
    if etype == EV_KEY and code in BUTTONS:
        st['buttons'][BUTTONS[code]] = bool(value)
    elif etype == EV_ABS:
        stick = {0: 'lx', 1: 'ly', 3: 'rx', 4: 'ry'}.get(code)
        if stick:
            st[stick] = max(-1.0, min(1.0, value / 32767.0))
        elif code in (2, 5):
            st['lt' if code == 2 else 'rt'] = max(0.0, min(1.0, value / 255.0))
        elif code in (16, 17):
            st['dpad'][code - 16] = max(-1, min(1, value))


def find_input_node():
    """/dev/input/eventN of the pad's gamepad interface (Bus 0003, 413d:2131,
    the one with absolute axes), or None."""
    import glob
    import os
    for d in sorted(glob.glob('/sys/class/input/event*')):
        try:
            vid = open(d + '/device/id/vendor').read().strip()
            pid = open(d + '/device/id/product').read().strip()
            caps = open(d + '/device/capabilities/abs').read().strip()
        except OSError:
            continue
        if (int(vid, 16), int(pid, 16)) == (ID_VENDOR, RECEIVER_PID) and caps != '0':
            return '/dev/input/' + os.path.basename(d)
    return None
