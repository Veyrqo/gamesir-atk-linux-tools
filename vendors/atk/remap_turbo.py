"""ATK Axe Pro (KeyLinker) - button remaps ("key change") and turbo.

Read from KeyLinkerlib.dll IL (atk-analiz/atk-il.txt, offsets are the IL
instruction offsets in hex) and the ATK HUB renderer
(atk-web-keylinker-sinifi.js, atk-web-useDevice.js). Everything here is
plaintext; callers encrypt()/wrap() and decode()/check crc8 themselves.

Button codes (renderer table v2 / Is in atk-web-useDevice.js): see BUTTONS.
FRONT_KEYS is the renderer's front-button order (m0t / Is): position i of the
remap ("after") list and bit i of the turbo lists belong to FRONT_KEYS[i].

Read requests
-------------
readFeatureData(ctype, page) (IL 0ff8..1099): [0xB0, 7, seq, rnd, page, ctype, crc]
    ctype 2 = readDeviceAllKeyList (IL 23a0), 3 = readDeviceBeforeKeyChangeList
    (IL 2810), 4 = readDeviceSupportTurboList (IL 2fdc).
readDeviceAfterKeyChangeList(page) (IL 2844..28f7): [0xB6, 6, seq, rnd, page, crc]
readDeviceTurboData(page) (IL 31d0..3283):          [0xB4, 6, seq, rnd, page, crc]

Paging (renderer readPaginatedData + receiveDataLength IL 2750..2803,
receiveDeviceList IL 0d58..0feb)
    Each reply is [op, len, seq, rnd, data..., crc], at most 20 bytes. Page 0
    carries a length byte D at [4] and data from [5]; later pages carry data
    from [4]. The data stream is the same one the write sends (see below).
    receiveDataLength(ctype 0) turns D into a byte total
        total = (D // 15) * 5 + D + (1 if D % 15 == 0 else 6)
    and the renderer asks pages 1, 2 ... while page * 20 < total
    (page_count). ctype 1 (macros only) uses a 9-bit D = bit6 of [6] : [4],
    then D * 5 + 2 (and total 8 when [4] == 0).
    UNVERIFIED: for D a multiple of 15 the formula is one page short (the DLL
    then drops the last data byte); remap (D=16) and turbo (D=13) never hit it.
    join_pages() strips headers/crc like receiveDeviceList: page 0 -> [5:-1],
    others -> [4:-1].

Replies (offsets into the joined data, i.e. data[0] = page 0 byte 5)
    All keys / before list (receiveDeviceAllKeyList IL 23c0..24f6, the before
    list calls the same function): data[0] skipped (UNVERIFIED: probably the
    entry count), then one byte per entry: bit7 = 0 -> key code (low 7 bits);
    bit7 = 1 -> range: n = low 7 bits, append previous byte's code + 1 ..
    + (n - 1). "Before" = the source buttons in remap order (the UI pairs
    device_before[i] with device_after[i]). UNVERIFIED: real contents.
    Support turbo list (receiveDeviceSupportTurboList IL 2ffc..31c0):
    [n1, entries..., n2, entries...] with the same range coding; the first
    group ends when n1 codes are collected, the n2 byte is skipped, the rest
    is group 2. UNVERIFIED: group 1 = buttons that may turbo, group 2 = buttons
    that may auto-turbo (DeviceSupportTurboStruct field names are stripped).
    After list (receiveDeviceAfterKeyChangeList -> receiveDeviceList,
    IL 2904): data[i] = button code that front key i sends; 0 = unchanged
    (the UI shows the default for 0 and writes 0 when a key is set back to
    itself). 16 entries.
    Turbo (receiveDeviceTurboData IL 3290..341d, DeviceTurboDataStruct):
        data[0]      turboSpeed / 10 (struct +28 = data[0] * 10, in ms; the UI
                     offers 200 slow, 80 medium, 50 fast; default 200)
        data[1..2]   not read (written as 0)
        data[3..5]   24-bit little-endian bit list, struct +0 (bit i -> front
                     key i)
        data[6..8]   24-bit little-endian bit list, struct +16
        data[9..12]  not read (written as 88, 2, 88, 2)
    The UI's per-key "continuous hit" switch writes autoStateList[index]; the
    renderer object has turboStateList and autoStateList. UNVERIFIED which
    struct list is which: assumed +0 = turboStateList ('turbo'), +16 =
    autoStateList ('auto'), following the declaration-style order the UI
    uses ([...turboStateList, ...autoStateList]). A live read after toggling
    one key in the HUB settles it.

Write header (writeBasicData IL 10a8..112f), as in sticks.py:
    [op, (bit7_5 << 5) | len, (bit7 << 7) | (index << 3) | low, rnd]
    After every packet bit7 toggles, low counts 0..7 and bit7_5 steps
    0 -> 7 -> 6 ... (kept as attribute `bit7_5` on the shared Sequence).

Remap write (writeDeviceKeyChangeData IL 2918..2aac, opcode 0x36): stream
    [16, after[0..15]] split into chunks of 15; packet k =
    header(0x36, index k, len chunk+5) + chunk + crc8. 16 entries -> packet 0
    is 20 bytes (count + after[0..13]), packet 1 is 7 bytes (after[14..15]).
Turbo write (writeDeviceTurboData IL 342c..36cc, opcode 0x34): one 19-byte
    packet: header(0x34, 0, 19), 13, speed_ms // 10, 0, 0, turbo bits (3 LE
    bytes), auto bits (3 LE bytes), 88, 2, 88, 2, crc8. UNVERIFIED: what
    88, 2, 88, 2 (LE 600, 600?) means; the DLL always sends it.

Issued key (receiveDeviceIssuedKey IL 20dc..2390): a packet with opcode 0x1F
    returns its bytes [5:-1]; anything else returns nothing. UNVERIFIED: what
    the pad reports there (looks like a key notification; unused by the UI).
"""
import random

from .keylinker import crc8

OP_READ_FEATURE = 0xB0
OP_READ_AFTER_KEYS = 0xB6
OP_READ_TURBO = 0xB4
OP_WRITE_KEY_CHANGE = 0x36
OP_WRITE_TURBO = 0x34
OP_ISSUED_KEY = 0x1F

FEATURE_ALL_KEYS = 2
FEATURE_BEFORE_KEYS = 3
FEATURE_SUPPORT_TURBO = 4

PAGE_SIZE = 20                  # bytes per reply packet
CHUNK = 15                      # stream bytes per write packet

BUTTONS = {1: 'A', 2: 'B', 3: 'X', 4: 'Y', 5: 'LB', 6: 'RB', 7: 'LT', 8: 'RT',
           11: 'L3', 12: 'R3', 13: 'Down', 14: 'Up', 15: 'Right', 16: 'Left',
           93: 'Select', 94: 'Start'}
# remap position / turbo bit i -> button code (renderer m0t "index")
FRONT_KEYS = (1, 2, 3, 4, 5, 6, 7, 8, 13, 14, 15, 16, 11, 12, 93, 94)
TURBO_SPEEDS = {200: 'slow', 80: 'medium', 50: 'fast'}     # ms
TURBO_TAIL = (88, 2, 88, 2)     # UNVERIFIED meaning, sent as-is by the DLL
TURBO_BITS = 24


def _rnd(rnd):
    return random.randrange(256) if rnd is None else rnd & 0xFF


def _packet(body):
    return bytes(body + [crc8(body)])


# --- read requests -----------------------------------------------------------
def feature_request(ctype, page, seq, rnd=None):
    """readFeatureData: [0xB0, 7, seq, rnd, page, ctype, crc]."""
    return _packet([OP_READ_FEATURE, 7, seq & 0xFF, _rnd(rnd), page & 0xFF, ctype & 0xFF])


def all_keys_request(page, seq, rnd=None):
    return feature_request(FEATURE_ALL_KEYS, page, seq, rnd)


def before_keys_request(page, seq, rnd=None):
    return feature_request(FEATURE_BEFORE_KEYS, page, seq, rnd)


def support_turbo_request(page, seq, rnd=None):
    return feature_request(FEATURE_SUPPORT_TURBO, page, seq, rnd)


def after_keys_request(page, seq, rnd=None):
    """readDeviceAfterKeyChangeList: [0xB6, 6, seq, rnd, page, crc]."""
    return _packet([OP_READ_AFTER_KEYS, 6, seq & 0xFF, _rnd(rnd), page & 0xFF])


def turbo_request(page, seq, rnd=None):
    """readDeviceTurboData: [0xB4, 6, seq, rnd, page, crc]."""
    return _packet([OP_READ_TURBO, 6, seq & 0xFF, _rnd(rnd), page & 0xFF])


# --- paging -------------------------------------------------------------------
def data_length(first_page, ctype=0):
    """receiveDataLength on page 0's plaintext: total reply bytes."""
    d = first_page[4]
    if ctype == 1:
        if d == 0:
            return 8
        d = ((((first_page[6] >> 6) & 1) << 8) | d) * 5 + 2
    q = d // 15
    return q * 5 + d + (1 if d % 15 == 0 else 6)


def page_count(total):
    """Pages the renderer reads: page 0, then v while v * 20 < total."""
    return max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)


def join_pages(pages):
    """receiveDeviceList: plaintext pages -> data stream without headers/crc."""
    out = b''
    for i, p in enumerate(pages):
        out += bytes(p[5 if i == 0 else 4:len(p) - 1])
    return out


# --- reply parsers (input: join_pages() output) -------------------------------
def _expand(data, k, out):
    """One list entry at data[k]: a code, or a range after the previous byte."""
    b = data[k]
    n = b & 0x7F
    if not b & 0x80:
        out.append(n)
    else:
        prev = data[k - 1] & 0x7F
        out.extend(prev + j for j in range(1, n))


def parse_key_list(data):
    """receiveDeviceAllKeyList (all keys and the before list): data[0] skipped."""
    out = []
    for k in range(1, len(data)):
        _expand(data, k, out)
    return out


def parse_support_turbo(data):
    """receiveDeviceSupportTurboList -> (group 1 codes, group 2 codes)."""
    if not data:
        return [], []
    n1 = data[0]
    first, cur = None, []
    i = 0
    while i < len(data) - 1:
        _expand(data, 1 + i, cur)
        if first is None and len(cur) == n1:
            first, cur = cur, []
            i += 2                      # skip group 2's count byte
        else:
            i += 1
    if first is None:                   # the DLL leaves group 1 empty then
        return [], cur
    return first, cur


def parse_after_keys(data):
    """receiveDeviceAfterKeyChangeList: target code per front key, 0 = unchanged."""
    return list(data)


def remaps(after):
    """{source name: target name} for the keys that are remapped."""
    out = {}
    for src, dst in zip(FRONT_KEYS, after):
        if dst and dst != src:
            out[BUTTONS[src]] = BUTTONS.get(dst, f'code {dst}')
    return out


def _bits(b0, b1, b2):
    v = b0 | (b1 << 8) | (b2 << 16)
    return [(v >> i) & 1 for i in range(TURBO_BITS)]


def parse_turbo(data):
    """receiveDeviceTurboData -> {'speed_ms', 'turbo', 'auto'} (24 bits each)."""
    if len(data) < 9:
        return None
    return {'speed_ms': data[0] * 10,
            'turbo': _bits(data[3], data[4], data[5]),
            'auto': _bits(data[6], data[7], data[8])}


def parse_issued_key(plain):
    """receiveDeviceIssuedKey: bytes [5:-1] of a 0x1F packet, else None."""
    if len(plain) < 6 or plain[0] != OP_ISSUED_KEY:
        return None
    return bytes(plain[5:len(plain) - 1])


# --- writes -------------------------------------------------------------------
def _write_header(op, index, length, seq_source, rnd):
    """writeBasicData(op, index, length) plus the counter steps after the packet."""
    b75 = getattr(seq_source, 'bit7_5', 0)
    seq = seq_source.next()            # bit7 | low, then steps both
    seq_source.bit7_5 = (b75 or 8) - 1
    return [op, ((b75 & 7) << 5) | (length & 0x1F),
            (seq & 0x80) | ((index & 0xF) << 3) | (seq & 7), _rnd(rnd)]


def key_change_packets(after, seq_source, rnd=None):
    """writeDeviceKeyChangeData: list of plaintext packets for the 16 targets."""
    after = [int(v) for v in after]
    if len(after) != len(FRONT_KEYS) or not all(0 <= v <= 255 for v in after):
        raise ValueError('after must be 16 codes 0..255')
    stream = [len(after)] + after
    packets = []
    for k in range(0, len(stream), CHUNK):
        chunk = stream[k:k + CHUNK]
        body = _write_header(OP_WRITE_KEY_CHANGE, k // CHUNK, len(chunk) + 5, seq_source, rnd)
        packets.append(_packet(body + chunk))
    return packets


def _pack_bits(bits):
    bits = [1 if b else 0 for b in bits]
    if len(bits) > TURBO_BITS:
        raise ValueError(f'at most {TURBO_BITS} turbo bits')
    v = sum(b << i for i, b in enumerate(bits))
    return [v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF]


def turbo_packet(speed_ms, turbo, auto, seq_source, rnd=None):
    """writeDeviceTurboData: one 19-byte plaintext packet."""
    speed = int(speed_ms) // 10
    if not 0 <= speed <= 255:
        raise ValueError(f'speed_ms={speed_ms} outside 0..2559')
    body = _write_header(OP_WRITE_TURBO, 0, 19, seq_source, rnd)
    body += [13, speed, 0, 0] + _pack_bits(turbo) + _pack_bits(auto) + list(TURBO_TAIL)
    return _packet(body)
