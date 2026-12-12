"""ATK Axe Pro - KeyLinker macros and the device feature block.

Read from KeyLinkerlib.dll (atk-il.txt, offsets are the IL offsets of the
method bodies), the renderer class (atk-web-keylinker-sinifi.js) and the HUB
UI (atk-web-useDevice.js, atk-web-locales.js). Struct field names come from
key-linker-lib.node (the napi wrapper around the DLL). Plaintext only:
callers encrypt()/wrap() each packet, decode() each reply and check its crc
themselves, as keylinker.query_battery does.

Bit strings: ch_binary(v, n) is v as an n-char MSB-first string, so string
index i is bit n-1-i. binaryToDecimal / ch_binTodec read MSB-first.

--- Read requests (7 bytes) ------------------------------------------------
readFeatureData(type, page) @0ff8:  [0xB0, 7, seq, rnd, page, type, crc8]
    readDeviceFeature @1a5c          type 1, page 0
    readDeviceSupportMacroList @36dc type 5, page = argument
    readDeviceSupportStepList @36fc  type 6, page = argument
    (readDeviceAllKeyList @23a0 uses type 2 - not handled here)
readDeviceMacroData(index, page) @37e4:
                                     [0xB5, 7, seq, rnd, page, index, crc8]
seq comes from sequenceNumber() (keylinker.Sequence.next()).

--- Paged replies -----------------------------------------------------------
Renderer readPaginatedData(): send page 0, ask receiveDataLength (@2750) for
the total, and while page * 20 < total send the next page. Every page is a
full 20-byte packet except the last. receiveDeviceList (@0d58) cuts the
concatenation into 20-byte chunks, drops bytes 0..4 of the first chunk and
bytes 0..3 of the others, and the crc of each. So
    stream  = byte 4 onwards of every page, crc removed (15 bytes a page)
    content = stream[1:]   (stream[0] = plaintext byte 4 of page 0)
stream[0] is a length: plain lists (cType 0) n = content bytes, total wire
bytes = n + 1 + 5 * ceil(n / 15) (the DLL writes it as q*5+n+1 when
n % 15 == 0, else q*5+n+6). For macros (cType 1) it is the step count low
byte, bit 6 of page-0 byte 6 is bit 8 of it, and x = steps * 5 + 2 replaces n;
a zero low byte means total 8 (empty macro).
UNVERIFIED: for plain lists with n % 15 == 0 the DLL formula is one page
short (n = 15 gives 21 instead of 26), so the official app would lose the
last byte. join_pages() uses the pages it is given, so fetch one more page if
a live read ever shows that case.

--- Feature block (receiveDeviceFeature @1a7c) ------------------------------
One reply, more than 15 bytes (otherwise the DLL returns nothing). Each bit
is "the pad has / supports this"; a group also gets an "any bit set" flag.
Names: printf labels in the DLL (摇杆 stick, 扳机 trigger, 马达 motor, 宏 macro,
turbo) and the napi field list (rockArray, triggerArray, motorArray,
lamplightArray, macroArray, isHasChangeKey, isHasSensor, isHasOta,
isHasTurbo), matched by struct order.
    byte 5   bits 0..1  rock       sticks (UNVERIFIED: bit0 left, bit1 right)
    byte 6   bits 0..1  trigger    triggers (UNVERIFIED: bit0 LT, bit1 RT)
    byte 7   bits 0..3  motor      vibration motors (DeviceMotorStruct has
                                   motor1..motor4)
    byte 11  bits 0..3  lamplight  light zones (UNVERIFIED which zone is which)
    byte 9   bits 0..7  macro      macro slots 0..7 (the write packet carries
                                   the slot in 3 bits)
    byte 10  bit 0      change_key key remapping
    byte 14  bit 0      sensor     motion sensor (gyro)
    byte 13  bit 7      ota        firmware update over the air
    byte 8   bit 0      turbo
    bytes 4 and 12 are not read. The HUB never calls deviceFeature(); it
    hard-codes what it shows. UNVERIFIED: every meaning past the DLL labels.
Firmware version is not in this block: getKeyLinkerDeviceVersion sends the
raw unscrambled report [0x80, 0xF9, 1, 1, 1, 0x30] and reads the reply
buffer bytes 15/16 (shown as hex digits "v1.v2") and 19/20 (hex "2025" =
the newer receiver type). That buffer has no report id, so in a hidraw read
they are bytes 16/17 and 20/21 (see version_report / parse_version_report).

--- Macro support lists -----------------------------------------------------
receiveDeviceSupportMacroList = receiveDeviceAllKeyList (@23c0): content[0]
is skipped (UNVERIFIED meaning); each later byte with bit 7 clear is a key
code (low 7 bits); bit 7 set with value v is a run: the v-1 codes after the
previous byte's code. The HUB passes this list as the key order of
writeDeviceMacroData.
receiveDeviceSupportStepList (@371c): exactly 16 content bytes = 8
little-endian 16-bit values (UNVERIFIED: likely per-slot step limits; the
HUB caps a macro at 70 steps). The DLL stores each value into one byte, so
JS only ever sees the low byte; parse_step_list returns the full values.

--- Macro data (receiveDeviceMacroData @3cc8, writeDeviceMacroData @4050) ---
content (= write payload without its leading step-count byte):
    0..1  LE16: bits 0..11 cycleTime / 5 (ms, HUB "interval", 5..20475),
          bit 14 step-count bit 8, bit 15 burstMode, bits 12..13 written 0
    then 5 bytes a step:
    0..2  LE24 key states (see below)
    3..4  LE16 stepTime / 5 (ms; HUB clamps a step to 20..60000)
burstMode (HUB "start method"): 0 hold, 1 press. UNVERIFIED what the pad does
for each beyond the labels.
Key states: one entry per key of the key list, packed from bit 0 upwards in
list order (stateArrayToTotal @39e0 puts array index i at bit i). The read
uses the fixed list MACRO_KEYS; the write uses the device's macro support
list (normally the same). Keys 18 and 19 (left / right stick direction) take
4 bits: 0 neutral -> 0b1000, direction d 1..8 -> d-1 (rockerStateConversion
@38a4); directions 1 Up, 2 UpRight, 3 Right, 4 DownRight, 5 Down, 6 DownLeft,
7 Left, 8 UpLeft. Every other key is 1 bit (1 = held). 18 keys with two
sticks fill the 24 bits exactly.
Key codes (HUB zMe): 1 A, 2 B, 3 X, 4 Y, 5 LT, 6 RT, 7 LB, 8 RB, 9 Select,
10 Start, 11 L3, 12 R3, 13 up, 14 down, 15 left, 16 right (d-pad), 17 Home,
18 left stick dir, 19 right stick dir, 93 "-", 94 "+".

--- Macro write packets (writeMacroBasicData @3f68) -------------------------
payload = [steps & 0xFF, content...]; an empty macro sends [0, 0, 0].
It is split into 15-byte chunks; chunk k (0-based) is sent as
    [0x35, (slot << 5) | (len(chunk) + 5),
     (seq bit7 << 7) | ((k & 15) << 3) | ((k >> 4) & 7), rnd, chunk..., crc8]
slot = macroIndex (3 bits). Byte 2 carries the chunk number, not the 3-bit
sequence counter; the DLL still toggles bit 7 and advances the counter once
a packet (so each packet takes one keylinker.Sequence.next()). The renderer
sends the packets in order and waits for an answer to each.
DLL limits: the write buffer is 1600 bytes (239 steps), the read buffer
2160 bytes (135 steps); with 256 steps the zero low byte makes the DLL send
an empty macro.

--- writeBasicData @10a8 (header of the other write* methods) --------------
[op, (seq7_5 << 5) | (length & 31), (seq bit7 << 7) | ((index & 15) << 3) |
 seq bit0_3, rnd]; seq7_5 is a 3-bit down counter shared by those writers.

--- receiveDeviceDataType @2504 ---------------------------------------------
1 if byte 0 is 0x1F, 2 if bytes 5/6 are 0xDF 0xAA (battery reply), else 0.
"""
import random

from .keylinker import crc8

OP_READ_FEATURE = 0xB0
OP_READ_MACRO = 0xB5
OP_WRITE_MACRO = 0x35

TYPE_FEATURE = 1
TYPE_SUPPORT_MACRO_LIST = 5
TYPE_SUPPORT_STEP_LIST = 6

PAGE_LEN = 20                  # one full reply / write packet
CHUNK = 15                     # payload bytes per packet

# key order of receiveDeviceMacroData as the HUB passes it (= HUB Qd)
MACRO_KEYS = (18, 19, 14, 13, 16, 15, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 93, 94)
STICK_KEYS = (18, 19)
# ATK HUB's own tables disagree on 5-8 and 13-16 (this zMe table, the macro
# editor's labels and the KeyLinker remap table each differ). We follow the
# remap table (remap_turbo.BUTTONS, named "LB", "Down_arrow_key", ...) so the
# whole app uses one map. UNVERIFIED on the pad: the d-pad directions.
KEY_NAMES = {1: 'A', 2: 'B', 3: 'X', 4: 'Y', 5: 'LB', 6: 'RB', 7: 'LT', 8: 'RT',
             9: 'Select', 10: 'Start', 11: 'L3', 12: 'R3', 13: 'Down', 14: 'Up',
             15: 'Right', 16: 'Left', 17: 'Home', 18: 'LeftStick',
             19: 'RightStick', 93: 'Minus', 94: 'Plus'}
DIRECTIONS = ('Neutral', 'Up', 'UpRight', 'Right', 'DownRight', 'Down',
              'DownLeft', 'Left', 'UpLeft')
BURST_HOLD, BURST_PRESS = 0, 1
MAX_WRITE_STEPS = 239          # 1600-byte DLL write buffer

# (name, byte, first bit, bit count) in DeviceFeatureStruct order
FEATURE_GROUPS = (('rock', 5, 0, 2), ('trigger', 6, 0, 2), ('motor', 7, 0, 4),
                  ('lamplight', 11, 0, 4), ('macro', 9, 0, 8))
FEATURE_FLAGS = (('change_key', 10, 0), ('sensor', 14, 0), ('ota', 13, 7),
                 ('turbo', 8, 0))

VERSION_QUERY = bytes([0x80, 0xF9, 1, 1, 1, 0x30])   # raw, not scrambled


def _rnd(rnd):
    return random.randrange(256) if rnd is None else rnd & 0xFF


def _read_request(op, a, page, seq, rnd):
    body = [op, 7, seq & 0xFF, _rnd(rnd), page & 0xFF, a & 0xFF]
    return bytes(body + [crc8(body)])


# --- requests ----------------------------------------------------------------
def feature_request(seq, rnd=None):
    """readDeviceFeature: readFeatureData(1, 0)."""
    return _read_request(OP_READ_FEATURE, TYPE_FEATURE, 0, seq, rnd)


def support_macro_list_request(seq, page=0, rnd=None):
    """readDeviceSupportMacroList(page): readFeatureData(5, page)."""
    return _read_request(OP_READ_FEATURE, TYPE_SUPPORT_MACRO_LIST, page, seq, rnd)


def support_step_list_request(seq, page=0, rnd=None):
    """readDeviceSupportStepList(page): readFeatureData(6, page)."""
    return _read_request(OP_READ_FEATURE, TYPE_SUPPORT_STEP_LIST, page, seq, rnd)


def macro_request(seq, macro_index, page=0, rnd=None):
    """readDeviceMacroData(macro_index, page)."""
    return _read_request(OP_READ_MACRO, macro_index, page, seq, rnd)


# --- paging ------------------------------------------------------------------
def total_length(first_page, macro=False):
    """receiveDataLength: total wire bytes of all pages, from page 0."""
    n = first_page[4]
    if macro:
        if n == 0:
            return 8
        n = (((first_page[6] >> 6) & 1) << 8 | n) * 5 + 2
    q = n // 15
    return q * 5 + n + 1 if n % 15 == 0 else q * 5 + n + 6


def page_count(first_page, macro=False):
    """How many pages readPaginatedData requests (page p while p * 20 < total)."""
    return max(1, -(-total_length(first_page, macro) // PAGE_LEN))


def join_pages(pages):
    """Plaintext pages (crc included) -> content bytes (receiveDeviceList)."""
    stream = b''.join(bytes(p[4:-1]) for p in pages)
    return stream[1:]


# --- parsers -----------------------------------------------------------------
def parse_feature(plain):
    """receiveDeviceFeature -> dict, or None for a reply of 15 bytes or less.

    A group maps to {'any': bool, 'bits': (bool, ...)}, a flag to bool.
    """
    if len(plain) <= 15:
        return None
    out = {}
    for name, byte, first, count in FEATURE_GROUPS:
        bits = tuple(bool(plain[byte] >> (first + i) & 1) for i in range(count))
        out[name] = {'any': any(bits), 'bits': bits}
    for name, byte, bit in FEATURE_FLAGS:
        out[name] = bool(plain[byte] >> bit & 1)
    return out


def parse_key_list(content):
    """receiveDeviceAllKeyList (= receiveDeviceSupportMacroList)."""
    keys = []
    for i in range(1, len(content)):
        b = content[i]
        if not b & 0x80:
            keys.append(b & 0x7F)
        else:
            prev = content[i - 1] & 0x7F
            keys.extend(prev + j for j in range(1, b & 0x7F))
    return keys


def parse_step_list(content):
    """receiveDeviceSupportStepList: 8 LE16 values, or None unless 16 bytes."""
    if len(content) != 16:
        return None
    return [content[2 * i] | content[2 * i + 1] << 8 for i in range(8)]


def _key_widths(keys):
    widths = [4 if k in STICK_KEYS else 1 for k in keys]
    if sum(widths) > 24:
        raise ValueError('key list needs more than 24 state bits')
    return widths


def decode_states(value, keys=MACRO_KEYS):
    """24-bit step state -> one state per key (stick: 0..8, button: 0/1)."""
    states = []
    pos = 0
    for w in _key_widths(keys):
        field = value >> pos & ((1 << w) - 1)
        if w == 4:
            states.append(0 if field & 8 else (field & 7) + 1)
        else:
            states.append(field)
        pos += w
    return states


def encode_states(states, keys=MACRO_KEYS):
    """One state per key -> 24-bit value (rockerStateConversion + stateArrayToTotal)."""
    if len(states) != len(keys):
        raise ValueError('need one state per key')
    value = 0
    pos = 0
    for w, s in zip(_key_widths(keys), states):
        if w == 4:
            # 0 neutral -> bit 3; 1..8 -> s-1; anything else is 0 in the DLL
            field = 8 if s == 0 else (s - 1 if 1 <= s <= 8 else 0)
        else:
            field = 1 if s else 0
        value |= field << pos
        pos += w
    return value


def parse_macro(content, macro_index=None, keys=MACRO_KEYS):
    """receiveDeviceMacroData: content from join_pages -> macro dict.

    {'macro_index', 'cycle_time' (ms), 'burst_mode', 'steps': [{'states',
    'time' (ms)}]}. The DLL keeps macro_index from the request, not the reply.
    """
    macro = {'macro_index': macro_index, 'cycle_time': 0, 'burst_mode': 0,
             'steps': []}
    if not content:
        return macro
    head = content[0] | (content[1] << 8 if len(content) > 1 else 0)
    macro['cycle_time'] = (head & 0x0FFF) * 5
    macro['burst_mode'] = head >> 15
    i = 2
    while i + 4 < len(content):
        value = content[i] | content[i + 1] << 8 | content[i + 2] << 16
        macro['steps'].append({'states': decode_states(value, keys),
                               'time': (content[i + 3] | content[i + 4] << 8) * 5})
        i += 5
    return macro


def reply_data_type(plain):
    """receiveDeviceDataType: 1 for opcode 0x1F, 2 for a battery reply, else 0."""
    if plain[0] == 0x1F:
        return 1
    if len(plain) > 6 and plain[5] == 0xDF and plain[6] == 0xAA:
        return 2
    return 0


def parse_version_report(report):
    """Reply to VERSION_QUERY as read from hidraw (report id at byte 0).

    Returns (version string, newer receiver type). UNVERIFIED: offsets are the
    renderer's 15/16 and 19/20 shifted by the report id byte.
    """
    r = bytes(report)
    version = f'{r[16]:x}.{r[17]:x}'
    return version, f'{r[20]:x}{r[21]:x}' == '2025'


# --- writes ------------------------------------------------------------------
def write_basic_header(op, index, length, seq, counter, rnd=None):
    """writeBasicData: 4-byte header of the non-macro write packets.

    seq is the keylinker.Sequence.next() value, counter the 3-bit
    sequenceBit7_5 down counter.
    """
    return bytes([op, (counter & 7) << 5 | (length & 31),
                  (seq & 0x80) | (index & 15) << 3 | (seq & 7), _rnd(rnd)])


def macro_payload(macro, keys=MACRO_KEYS):
    """writeDeviceMacroData: the byte stream before it is cut into packets."""
    steps = macro.get('steps', [])
    n = len(steps)
    if n == 0:
        return bytes(3)
    if n > MAX_WRITE_STEPS:
        raise ValueError(f'at most {MAX_WRITE_STEPS} steps')
    cycle = macro.get('cycle_time', 0) // 5
    if not 0 <= cycle <= 0x0FFF:
        raise ValueError('cycle_time must be 0..20475 ms')
    head = (1 if macro.get('burst_mode') == 1 else 0) << 15 | (n >> 8 & 1) << 14 | cycle
    out = [n & 0xFF, head & 0xFF, head >> 8]
    for step in steps:
        t = step['time'] // 5
        if not 0 <= t <= 0xFFFF:
            raise ValueError('step time must be 0..327675 ms')
        v = encode_states(step['states'], keys)
        out += [v & 0xFF, v >> 8 & 0xFF, v >> 16, t & 0xFF, t >> 8]
    return bytes(out)


def macro_write_packets(macro, seq, keys=MACRO_KEYS, rnd=None):
    """Plaintext packets of writeDeviceMacroData, in sending order.

    seq is a keylinker.Sequence (one next() a packet). macro['macro_index']
    is the slot (0..7). keys is the device's macro support list.
    """
    slot = macro['macro_index']
    if not 0 <= slot <= 7:
        raise ValueError('macro_index must be 0..7')
    payload = macro_payload(macro, keys)
    packets = []
    for k, start in enumerate(range(0, len(payload), CHUNK)):
        chunk = payload[start:start + CHUNK]
        s = seq.next()
        body = [OP_WRITE_MACRO, slot << 5 | (len(chunk) + 5),
                (s & 0x80) | (k & 15) << 3 | (k >> 4 & 7), _rnd(rnd)] + list(chunk)
        packets.append(bytes(body + [crc8(body)]))
    return packets
