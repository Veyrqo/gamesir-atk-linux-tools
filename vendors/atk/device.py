"""ATK Axe Pro: one read-only session over the receiver's vendor hidraw.

read_settings() reads every settings group the pad supports, each request
encrypted and wrapped as keylinker does, each reply decrypted and CRC-checked.
Only READ opcodes are ever sent from here (see READ_OPS); the write builders in
the group modules are not used yet. Verified on a real Axe Pro (fw read via
the heartbeat path), 2026-12-12.
"""
import os
import select
import time

from . import keylinker as kl
from . import macro_feature as mf
from . import remap_turbo as rt
from . import sticks
from . import vibration_lights as vl

# every request this module may send: heartbeat, the 0xB0 lists/feature, and
# the 0xB1..0xB7 group reads. Writes (0x31..0x37) are refused.
READ_OPS = frozenset({kl.OP_HEARTBEAT, 0xB0, 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7})


class AtkError(OSError):
    pass


class Session:
    """An open receiver node; transact() sends one plaintext request."""

    def __init__(self, node, seq=None, timeout=1.0):
        self.fd = os.open(node, os.O_RDWR)
        self.seq = seq or kl.Sequence()
        self.timeout = timeout
        self._tag = 0

    def close(self):
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def transact(self, plain):
        if plain[0] not in READ_OPS:
            raise AtkError(f'0x{plain[0]:02x} is not a read request')
        self._tag = self._tag % 255 + 1
        tag = self._tag
        os.write(self.fd, kl.wrap(kl.encrypt(plain), tag).ljust(64, b'\0'))
        end = time.monotonic() + self.timeout
        while time.monotonic() < end:
            if not select.select([self.fd], [], [], 0.05)[0]:
                continue
            got_tag, pkt = kl.unwrap(os.read(self.fd, 64))
            if got_tag != tag:
                continue
            dec = kl.decode(pkt)
            if len(dec) < 2 or kl.crc8(dec[:-1]) != dec[-1]:
                raise AtkError(f'bad CRC in the reply to 0x{plain[0]:02x}')
            return dec
        raise AtkError(f'no reply to 0x{plain[0]:02x}')


def _paged(s, build, count):
    """Read page 0, then as many pages as count(page0) says; return the pages.

    A page shorter than a full reply is the last one: the macro reply's length
    byte says 3 pages while page 0 is a 13-byte page holding the only step, and
    asking for page 1 cost a 1 s timeout per slot (measured 2026-12-13; every
    multi-page reply seen ends on a short page). A later page the pad does not
    answer also ends the read with what arrived. The parsers read what is there."""
    first = s.transact(build(0))
    pages = [first]
    for p in range(1, count(first)):
        if len(pages[-1]) < mf.PAGE_LEN:
            break
        try:
            pages.append(s.transact(build(p)))
        except AtkError:
            break
    return pages


def read_settings(s):
    """Every settings group of the pad, decoded. `s` is a Session (or any object
    with transact(plain) -> decoded reply)."""
    nxt = s.seq.next
    out = {'feature': mf.parse_feature(s.transact(mf.feature_request(nxt())))}
    out['sticks'] = sticks.parse_rocker(s.transact(sticks.read_rocker_packet(nxt())))
    out['triggers'] = sticks.parse_trigger(s.transact(sticks.read_trigger_packet(nxt())))
    out['motor'] = vl.parse_motor(s.transact(vl.read_motor_packet(nxt())))
    lights = _paged(s, lambda p: vl.read_lamplight_packet(p, nxt()), vl.lamplight_page_count)
    out['lights'] = vl.parse_lamplight(vl.join_lamplight_pages(lights))

    def rt_pages(build):
        return rt.join_pages(_paged(s, lambda p: build(p, nxt()),
                                    lambda first: rt.page_count(rt.data_length(first))))
    out['before_keys'] = rt.parse_key_list(rt_pages(rt.before_keys_request))
    out['remap'] = rt.parse_after_keys(rt_pages(rt.after_keys_request))
    out['turbo'] = rt.parse_turbo(rt_pages(rt.turbo_request))

    macro_keys = mf.parse_key_list(mf.join_pages(_paged(
        s, lambda p: mf.support_macro_list_request(nxt(), p),
        lambda first: mf.page_count(first))))
    out['macro_keys'] = macro_keys
    slots = [i for i, on in enumerate((out['feature'] or {}).get('macro', {}).get('bits', ())) if on]
    out['macros'] = {}
    for slot in slots:
        pages = _paged(s, lambda p, slot=slot: mf.macro_request(nxt(), slot, p),
                       lambda first: mf.page_count(first, macro=True))
        out['macros'][slot] = mf.parse_macro(mf.join_pages(pages), slot, tuple(macro_keys))
    return out


# --- verified writes ---------------------------------------------------------
# Writes are allowed only through apply_group(), and only these opcodes.
WRITE_OPS = frozenset({0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37})


def _read_sticks(s):
    return sticks.parse_rocker(s.transact(sticks.read_rocker_packet(s.seq.next())))


def _read_triggers(s):
    return sticks.parse_trigger(s.transact(sticks.read_trigger_packet(s.seq.next())))


def _axis_projection(value, flags):
    """What a stick/trigger write actually carries, for the read-back compare."""
    return {side: [value[side][f] for f in sticks.BYTE_FIELDS + flags] for side in sticks.SIDES}


def _read_motor(s):
    return vl.parse_motor(s.transact(vl.read_motor_packet(s.seq.next())))


def _read_lights(s):
    pages = _paged(s, lambda p: vl.read_lamplight_packet(p, s.seq.next()), vl.lamplight_page_count)
    return vl.parse_lamplight(vl.join_lamplight_pages(pages))


def _rt_read(s, build):
    return rt.join_pages(_paged(s, lambda p: build(p, s.seq.next()),
                                lambda first: rt.page_count(rt.data_length(first))))


def _read_remap(s):
    return rt.parse_after_keys(_rt_read(s, rt.after_keys_request))


def _read_turbo(s):
    return rt.parse_turbo(_rt_read(s, rt.turbo_request))


def _read_macro_keys(s):
    return mf.parse_key_list(mf.join_pages(_paged(
        s, lambda p: mf.support_macro_list_request(s.seq.next(), p),
        lambda first: mf.page_count(first))))


def _read_macro(s, slot, keys=None):
    keys = tuple(keys or _read_macro_keys(s))
    pages = _paged(s, lambda p: mf.macro_request(s.seq.next(), slot, p),
                   lambda first: mf.page_count(first, macro=True))
    return mf.parse_macro(mf.join_pages(pages), slot, keys)


def _motor_projection(v):
    return [v[f'motor{i}'] for i in range(1, 5)] + [v['autoShutdownTime']]


def _light_projection(v):
    # the read keeps 12 bits of breathSpeed; compare what survives a read
    return [[d['r'], d['g'], d['b'], d['breathSwitch'], d['breathSpeed'] & 0x0FFF, d['brightness']]
            for d in v]


def _turbo_projection(v):
    return [v['speed_ms'] // 10, list(v['turbo'])[:24], list(v['auto'])[:24]]


def _macro_projection(v):
    if not v['steps']:
        return [0, 0, []]       # an empty macro is written as zeros: cycle and burst go too
    return [v['cycle_time'] // 5, v['burst_mode'],
            [[list(st['states']), st['time'] // 5] for st in v['steps']]]


def _macro_group(slot):
    keys_cache = {}

    def read(s):
        if 'keys' not in keys_cache:
            keys_cache['keys'] = tuple(_read_macro_keys(s))
        return _read_macro(s, slot, keys_cache['keys'])

    def packets(value, seq):
        return mf.macro_write_packets(dict(value, macro_index=slot), seq, keys_cache['keys'])
    return read, packets, _macro_projection


# group -> (read(session), write packets(value, seq), projection(value))
GROUPS = {
    'sticks': (_read_sticks, sticks.write_rocker_packets,
               lambda v: _axis_projection(v, sticks.FLAG_FIELDS)),
    'triggers': (_read_triggers, sticks.write_trigger_packets,
                 lambda v: _axis_projection(v, ('exchange',))),
    'motor': (_read_motor, vl.write_motor_packets, _motor_projection),
    'lights': (_read_lights, vl.write_lamplight_packets, _light_projection),
    'remap': (_read_remap, rt.key_change_packets, list),
    'turbo': (_read_turbo,
              lambda v, seq: [rt.turbo_packet(v['speed_ms'], v['turbo'], v['auto'], seq)],
              _turbo_projection),
}


def group_ops(name):
    """(read, packets, projection) for a group name; 'macro:N' is slot N."""
    if name.startswith('macro:'):
        return _macro_group(int(name.split(':', 1)[1]))
    return GROUPS[name]


def _send_write(s, plain):
    """One write packet. The pad's reply (if any) is not trusted: the read-back
    after the whole write is what decides."""
    if plain[0] not in WRITE_OPS:
        raise AtkError(f'0x{plain[0]:02x} is not a write')
    s._tag = s._tag % 255 + 1
    tag = s._tag
    os.write(s.fd, kl.wrap(kl.encrypt(plain), tag).ljust(64, b'\0'))
    end = time.monotonic() + s.timeout
    while time.monotonic() < end:
        if select.select([s.fd], [], [], 0.05)[0] and kl.unwrap(os.read(s.fd, 64))[0] == tag:
            return
    # no reply is tolerated; the read-back is the check


def _save_recovery(directory, group, old):
    import json
    os.makedirs(directory, exist_ok=True)
    stem = os.path.join(directory, time.strftime(f'atk_{group}_before_apply_%Y%m%d-%H%M%S'))
    path, n = stem + '.json', 1
    while os.path.exists(path):         # a second Save in the same second keeps both
        n += 1
        path = f'{stem}-{n}.json'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'device': 'ATK Axe Pro', 'group': group, 'settings': old}, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    return path


def apply_group(s, group, new, recovery_dir, write_packet=None):
    """Write one settings group, verified: snapshot to a recovery file, write,
    read back (retry once), and on failure write the snapshot back.
    Returns (ok, message). `write_packet` is injectable for tests."""
    read, packets, project = group_ops(group)
    send = write_packet or (lambda plain: _send_write(s, plain))

    def checked():
        # a reply of the wrong length parses to None: treat it as no reply
        value = read(s)
        if value is None:
            raise AtkError(f'unreadable reply for {group}')
        return value
    old = checked()
    path = _save_recovery(recovery_dir, group, old)
    want = project(new)
    why = 'the pad did not keep the new values'
    try:
        for _attempt in range(2):
            for plain in packets(new, s.seq):
                send(plain)
            if project(checked()) == want:
                return True, 'Applied ✓  read back and confirmed'
    except (AtkError, OSError) as e:
        # packets may already have landed: never leave without trying the snapshot
        why = f'the write was cut off ({e})'
    try:
        for plain in packets(old, s.seq):
            send(plain)
        restored = project(checked()) == project(old)
    except (AtkError, OSError):
        restored = False
    return False, (f'Apply failed: {why}; '
                   + ('original settings restored' if restored else 'recovery NOT confirmed')
                   + f'; recovery file: {path}')
