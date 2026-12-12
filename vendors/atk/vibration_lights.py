"""ATK Axe Pro (KeyLinker) - vibration ("motor") and lights ("lamplight").

Read from KeyLinkerlib.dll IL (atk-analiz/atk-il.txt) and the ATK HUB
renderer (atk-web-keylinker-sinifi.js, atk-web-useDevice.js). Everything here
is plaintext; callers encrypt()/wrap() and decode()/check crc8 themselves.
Field names are the renderer's (device_motor, device_lamplight.lampLightArray).

Write header (writeBasicData, IL 10a8..112f), shared by every write packet:
    [opcode, (bit7_5 << 5) | length, (bit7 << 7) | (index << 3) | low, random]
bit7/low are the same counters as keylinker.Sequence (sequenceNumber); index
is the packet number inside one multi-packet write (4 bits). bit7_5 is a third
DLL counter (sequenceBit7_5, starts 0) that only writes advance: after every
write packet it becomes (bit7_5 or 8) - 1, i.e. 0, 7, 6, ... 1, 0, 7 ... It is
kept as the attribute `bit7_5` on the Sequence object passed in.
UNVERIFIED: whether the pad checks bit7_5 at all.

Vibration
---------
read (readDeviceMotorData, IL 1734..17df): [0xB3, 6, seq, rnd, 0, crc]
reply (receiveDeviceMotorData, IL 17ec..1887; the DLL only accepts 14 bytes):
    [op, 14, seq, rnd, 8, motor1, motor2, motor3, motor4, t0, t1, t2, t3, crc]
    byte 5..8  -> motor1..motor4 (struct +0/+4/+8/+12), strength 0..255. The UI
                  writes motor1 = percent * 2.55 and shows the average of all
                  four as a percentage.
    byte 9..12 -> autoShutdownTime (struct +16) = little-endian u32 // 12000,
                  in minutes; the UI offers 1, 3, 5, 10, 15.
    UNVERIFIED: which physical motor each of motor1..4 is (the UI sets only
    motor1; the name -> offset order is assumed from the names). UNVERIFIED:
    the reply's byte 0 and byte 4 (the DLL does not look at them; 8 is what
    the write sends there).
write (writeDeviceMotorData, IL 1894..1a1e): one 14-byte packet, opcode 0x33,
    index 0, byte 4 = 8, then motor1..4 and minutes * 12000 as LE u32.

Lights
------
read page p (readDeviceLamplightData, IL 2abc..2b6f): [0xB7, 6, seq, rnd, p, crc]
The light data is one byte stream [D, light0(6), light1(6), ...] where D is
the number of light bytes (lights * 6). It travels in pages of up to 15
stream bytes: every page is [op, len, seq, rnd, stream bytes..., crc] (20
bytes when full). Page 0's byte 4 is therefore D; the renderer
(readPaginatedData) reads page 0 and asks for more pages while
page * 20 < total, where total comes from receiveDataLength (IL 2750..2803,
cType 0). receiveDeviceList (IL 0d58..0feb) drops 5 header bytes of page 0,
4 of each later page, and every crc.
Per light (receiveDeviceLamplightData, IL 2b7c..2d38; LampLightStruct 24 bytes,
at most 4 lights in DeviceLampLightStruct, count at +96):
    +0 r, +1 g, +2 b               0..255
    +3 low byte, +4 high byte of a 16-bit word:
        bit 15     breathSwitch    0 steady, 1 breathing (UI "normal"/"breath")
        bits 0..11 breathSpeed     read side keeps 12 bits; the write side
                                   (writeDeviceLamplightData) packs 15 bits.
    +5 brightness                  0..255; the UI uses 4 steps (level*25*2.55)
    The data must be a multiple of 6 bytes, otherwise the DLL returns no lights.
    UNVERIFIED: breathSpeed unit/range (the UI never sets it) and how many
    lights the Axe Pro reports (the UI only edits lampLightArray[0]).
write (writeDeviceLamplightData, IL 2d48..2fcf): the stream above split into
    15-byte chunks, packet k = header(0x37, index k, len chunk+5) + chunk + crc.
The UI's "colorful" light mode is not a protocol field: it factory-resets the
pad and rewrites everything except the lights.
"""
import random

from vendors.atk.keylinker import crc8

OP_READ_MOTOR = 0xB3
OP_WRITE_MOTOR = 0x33
OP_READ_LAMPLIGHT = 0xB7
OP_WRITE_LAMPLIGHT = 0x37

MOTOR_TICKS_PER_MINUTE = 12000       # writeDeviceMotorData: minutes * 12000
LIGHT_BYTES = 6
MAX_LIGHTS = 4                       # DeviceLampLightStruct holds 4 LampLightStructs
PAGE_DATA = 15                       # stream bytes per packet (20-byte packets)


def _rnd(rnd):
    return random.randrange(256) if rnd is None else rnd & 0xFF


def _read_packet(opcode, arg, seq, rnd):
    body = [opcode, 6, seq & 0xFF, _rnd(rnd), arg & 0xFF]
    return bytes(body + [crc8(body)])


def _write_packet(opcode, index, payload, seq_source, rnd):
    """writeBasicData header + payload + crc, then the DLL's counter steps."""
    bit7_5 = getattr(seq_source, 'bit7_5', 0)
    length = len(payload) + 5
    seq = seq_source.next() | ((index & 0x0F) << 3)
    body = [opcode, ((bit7_5 & 7) << 5) | (length & 0x1F), seq, _rnd(rnd)] + list(payload)
    seq_source.bit7_5 = (bit7_5 or 8) - 1
    return bytes(body + [crc8(body)])


# --- vibration ----------------------------------------------------------------
def read_motor_packet(seq, rnd=None):
    """Plaintext readDeviceMotorData request."""
    return _read_packet(OP_READ_MOTOR, 0, seq, rnd)


def parse_motor(plain):
    """receiveDeviceMotorData: dict of motor1..4 and autoShutdownTime
    (minutes), or None when the packet is not 14 bytes."""
    if len(plain) != 14:
        return None
    ticks = int.from_bytes(bytes(plain[9:13]), 'little')
    return {'motor1': plain[5], 'motor2': plain[6], 'motor3': plain[7],
            'motor4': plain[8], 'autoShutdownTime': ticks // MOTOR_TICKS_PER_MINUTE}


def write_motor_packets(settings, seq_source, rnd=None):
    """writeDeviceMotorData: list with one 14-byte plaintext packet."""
    ticks = (int(settings['autoShutdownTime']) * MOTOR_TICKS_PER_MINUTE) & 0xFFFFFFFF
    payload = [8] + [int(settings[f'motor{i}']) & 0xFF for i in range(1, 5)]
    payload += list(ticks.to_bytes(4, 'little'))
    return [_write_packet(OP_WRITE_MOTOR, 0, payload, seq_source, rnd)]


# --- lights -------------------------------------------------------------------
def read_lamplight_packet(page, seq, rnd=None):
    """Plaintext readDeviceLamplightData request for one page."""
    return _read_packet(OP_READ_LAMPLIGHT, page, seq, rnd)


def lamplight_page_count(first_page):
    """How many pages the renderer reads, from the decoded page 0
    (receiveDataLength with cType 0, then readPaginatedData's loop)."""
    d = first_page[4]
    q = d // 15
    total = q * 5 + d + (1 if d % 15 == 0 else 6)
    return max(1, -(-total // 20))


def join_lamplight_pages(pages):
    """receiveDeviceList: light bytes from the decoded pages, in order."""
    data = bytes(pages[0][5:-1])
    for p in pages[1:]:
        data += bytes(p[4:-1])
    return data


def parse_lamplight(data):
    """receiveDeviceLamplightData: list of light dicts, or None when the data
    is not a whole number of lights."""
    if len(data) % LIGHT_BYTES:
        return None
    lights = []
    for i in range(0, len(data), LIGHT_BYTES):
        r, g, b, lo, hi, bright = data[i:i + LIGHT_BYTES]
        lights.append({'r': r, 'g': g, 'b': b,
                       'breathSpeed': ((hi & 0x0F) << 8) | lo,
                       'breathSwitch': hi >> 7,
                       'brightness': bright})
    return lights


def write_lamplight_packets(lights, seq_source, rnd=None):
    """writeDeviceLamplightData: plaintext packets for a list of light dicts
    (the renderer's lampLightArray)."""
    if len(lights) > MAX_LIGHTS:
        raise ValueError(f'at most {MAX_LIGHTS} lights')
    stream = [len(lights) * LIGHT_BYTES]
    for light in lights:
        word = ((int(light['breathSwitch']) & 1) << 15) | (int(light['breathSpeed']) & 0x7FFF)
        stream += [int(light['r']) & 0xFF, int(light['g']) & 0xFF, int(light['b']) & 0xFF,
                   word & 0xFF, word >> 8, int(light['brightness']) & 0xFF]
    return [_write_packet(OP_WRITE_LAMPLIGHT, k, stream[off:off + PAGE_DATA], seq_source, rnd)
            for k, off in enumerate(range(0, len(stream), PAGE_DATA))]
