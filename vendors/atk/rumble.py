"""Rumble test for the ATK Axe Pro through the kernel's force feedback (xpad).

Nothing is written to the pad's settings: an FF_RUMBLE effect is uploaded to
the pad's evdev node (EVIOCSFF), played once and removed. The pad only rumbles
if its own vibration strength (the motor group) is above 0.
"""
import fcntl
import os
import struct
import time

EV_FF = 0x15
FF_RUMBLE = 0x50
# struct ff_effect on 64-bit Linux: type, id, direction, trigger{button, interval},
# replay{length, delay}, 2 pad bytes, then the 32-byte union (rumble: strong, weak)
_EFFECT = struct.Struct('HhHHHHH2xHH28x')
EVIOCSFF = 0x40000000 | (_EFFECT.size << 16) | (ord('E') << 8) | 0x80
EVIOCRMFF = 0x40000000 | (4 << 16) | (ord('E') << 8) | 0x81
_EVENT = struct.Struct('llHHi')


def effect(strong, weak, ms, effect_id=-1):
    """Packed ff_effect for one rumble (magnitudes 0..65535)."""
    return bytearray(_EFFECT.pack(FF_RUMBLE, effect_id, 0, 0, 0, int(ms), 0,
                                  int(strong) & 0xFFFF, int(weak) & 0xFFFF))


def rumble(node, strong, weak, ms=600):
    """Rumble the pad behind evdev `node` once; blocks for `ms`."""
    fd = os.open(node, os.O_RDWR)
    try:
        buf = effect(strong, weak, ms)
        fcntl.ioctl(fd, EVIOCSFF, buf, True)
        eid = struct.unpack_from('h', buf, 2)[0]
        os.write(fd, _EVENT.pack(0, 0, EV_FF, eid, 1))
        time.sleep(ms / 1000.0)
        os.write(fd, _EVENT.pack(0, 0, EV_FF, eid, 0))
        fcntl.ioctl(fd, EVIOCRMFF, eid)
    finally:
        os.close(fd)
