"""
AtkBridge - exposes the ATK Axe / Axe Pro pad to the QML UI.
============================================================
The pad talks JinTuoDa's KeyLinker protocol on the 2.4 GHz receiver's vendor
interface (vendors/atk/keylinker.py). For now this bridge only READS: it finds
the receiver, and every few seconds sends one heartbeat, whose reply carries
the battery (four steps: 0/33/67/100 %) and the charging flag.

In the charging dock the receiver re-enumerates as 1a34:f517 "Receiver Update"
(its update mode). That id is never opened: a docked pad reads as not present,
with permission 'docked' (seen from its USB ids only).

The probe runs on a worker thread; its result is marshalled back to the GUI
thread through a private signal, as in MouseBridge.

Live input (button / stick / trigger tester) is read from the pad's ordinary
xpad evdev node, which the desktop user can already open; nothing is grabbed,
so games keep seeing the pad.
"""
import copy
import os
import select
import threading

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from vendors.atk import device
from vendors.atk import keylinker as kl
from vendors.atk import macro_feature as mf
from vendors.atk import remap_turbo as rt
from vendors.atk import rumble


# back paddles: macro slots 0, 1, 6, 7 = lower-left, lower-right, upper-left,
# upper-right (measured 2026-12-12), the drawing's L4 / R4 / L5 / R5
PADDLE_SLOTS = (('l4', '0'), ('r4', '1'), ('l5', '6'), ('r5', '7'))


def paddle_keys(settings):
    """{'l4': code, ...}: the one key each paddle sends, from the macros saved
    on the pad. A paddle with no step, several steps, several keys or a stick
    direction has no single key and is left out."""
    keys = (settings or {}).get('macro_keys') or []
    out = {}
    for name, slot in PADDLE_SLOTS:
        m = ((settings or {}).get('macros') or {}).get(slot)
        if not m or len(m.get('steps') or []) != 1:
            continue
        held = [code for code, v in zip(keys, m['steps'][0]['states']) if v]
        if len(held) == 1 and held[0] not in mf.STICK_KEYS:
            out[name] = held[0]
    return out


class AtkFeed(QObject):
    """The ATK pad's live input under the names ControllerView reads from the
    controller bridge (buttons / sticks / triggers / dpad / diagram ...), so
    the same drawing can show the ATK. Paddles take the L4 / R4 / L5 / R5 spots
    of that drawing (which paddle is which is UNVERIFIED)."""
    changed = Signal()

    # names ControllerView offers as remap sources
    SOURCES = ['A', 'B', 'X', 'Y', 'LB', 'RB', 'LT', 'RT', 'Dpad Up', 'Dpad Down',
               'Dpad Left', 'Dpad Right', 'LS', 'RS', 'View', 'Menu', 'L4', 'R4', 'L5', 'R5']
    DPAD = {(0, -1): 'up', (1, -1): 'up-right', (1, 0): 'right', (1, 1): 'down-right',
            (0, 1): 'down', (-1, 1): 'down-left', (-1, 0): 'left', (-1, -1): 'up-left'}

    def __init__(self, atk):
        super().__init__(atk)
        self._atk = atk
        atk.inputChanged.connect(self.changed)
        atk.settingsChanged.connect(self.changed)      # paddle mapping may change

    def _pressed(self, code):
        """Is the key with this ATK code held right now (live evdev input)?"""
        b, d, t = self._atk.buttons, self._atk.dpad, self._atk.triggers
        special = {7: t[0] > 0.5, 8: t[1] > 0.5, 13: d[1] > 0, 14: d[1] < 0,
                   15: d[0] > 0, 16: d[0] < 0}
        if code in special:
            return bool(special[code])
        name = {1: 'A', 2: 'B', 3: 'X', 4: 'Y', 5: 'LB', 6: 'RB', 11: 'LS', 12: 'RS',
                93: 'View', 94: 'Menu'}.get(code)
        return bool(name and b.get(name))

    @Property('QVariantMap', notify=changed)
    def buttons(self):
        b = self._atk.buttons
        out = {k.lower(): bool(b.get(k)) for k in ('A', 'B', 'X', 'Y', 'LB', 'RB', 'View', 'Menu', 'Home')}
        out['ls'], out['rs'] = bool(b.get('LS')), bool(b.get('RS'))
        # The pad never reports a paddle itself, only the key it sends, so a
        # paddle lights whenever its key (as saved on the pad) is held - also
        # when that key is pressed directly.
        for name, code in paddle_keys(self._atk.settings).items():
            out[name] = self._pressed(code)
        return out

    @Property(float, notify=changed)
    def leftStickX(self):
        return float(self._atk.sticks[0])

    @Property(float, notify=changed)
    def leftStickY(self):
        return float(self._atk.sticks[1])

    @Property(float, notify=changed)
    def rightStickX(self):
        return float(self._atk.sticks[2])

    @Property(float, notify=changed)
    def rightStickY(self):
        return float(self._atk.sticks[3])

    @Property(float, notify=changed)
    def leftTrigger(self):
        return float(self._atk.triggers[0])

    @Property(float, notify=changed)
    def rightTrigger(self):
        return float(self._atk.triggers[1])

    @Property(str, notify=changed)
    def dpad(self):
        return self.DPAD.get(tuple(self._atk.dpad), 'neutral')

    @Property('QVariantList', constant=True)
    def lightColors(self):
        return []

    @Property(str, constant=True)
    def lightingStyle(self):
        return 'none'

    @Property(str, constant=True)
    def diagram(self):
        return 'cyclone'

    @Property('QVariantList', constant=True)
    def remapSources(self):
        return list(self.SOURCES)

    @Property(str, constant=True)
    def controllerName(self):
        return 'ATK Axe Pro'


class AtkBridge(QObject):
    presenceChanged = Signal()      # present / permission / battery / charging changed
    inputChanged = Signal()         # live buttons / sticks / triggers changed
    settingsChanged = Signal()      # the pad's settings were (re)read, or failed
    pendingChanged = Signal()       # staged (unsaved) edits changed
    applyStatusChanged = Signal()   # Save result text / busy flag changed
    _applyDone = Signal(str, list)   # message, groups written and confirmed
    _probeDone = Signal(bool, str, int, bool)
    _settingsDone = Signal('QVariantMap', str)

    POLL_MS = 3000

    def __init__(self, parent=None, start=True):
        super().__init__(parent)
        self._present = False
        self._permission = 'absent'     # ok | no-access | docked | absent
        self._misses = 0                # heartbeats in a row the pad didn't answer
        self._battery = -1              # %, -1 = unknown
        self._charging = False
        self._seq = kl.Sequence()
        self._running = False
        self._io = threading.Lock()     # one receiver transaction at a time
        self._settings = {}             # last read of every settings group (QML-ready)
        self._settings_status = ''
        self._loading = False
        self._staged = {}               # group -> full new value (sticks / triggers)
        self._apply_status = ''
        self._applying = False
        self._apply_snapshot = {}       # what the running Save writes
        self._applyDone.connect(self._on_apply)
        # `effective` / `pendingCount` depend on the settings too: refresh them
        # whenever the settings change (read, re-read, unplug)
        self.settingsChanged.connect(self.pendingChanged)
        self._probeDone.connect(self._on_probe)
        self._settingsDone.connect(self._on_settings)
        self._input = kl.new_input_state()       # written by the reader thread
        self._input_lock = threading.Lock()
        self._shown = kl.new_input_state()       # what QML sees (GUI thread)
        self._reader_alive = False
        self._feed = AtkFeed(self)
        self._input_timer = QTimer(self)
        self._input_timer.setInterval(33)
        self._input_timer.timeout.connect(self._publish_input)
        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self._poll)
        if start:
            self._timer.start()
            self._poll()

    # ------------------------------------------------------------ worker side
    @staticmethod
    def _probe(seq, io=None):
        """(present, permission, battery, charging) from one look at the receiver."""
        node, ok = kl.find_receiver()
        if node is None:
            return False, 'docked' if kl.receiver_docked() else 'absent', -1, False
        if not ok:
            return True, 'no-access', -1, False
        try:
            if io is None:
                reply = kl.query_battery(node, seq)
            else:
                with io:
                    reply = kl.query_battery(node, seq)
        except OSError:
            reply = None
        if reply is None:
            return True, 'ok', -1, False
        return True, 'ok', int(reply[0]), bool(reply[1])

    def _poll(self):
        if self._running:
            return
        self._running = True

        def work():
            try:
                self._probeDone.emit(*self._probe(self._seq, self._io))
            finally:
                self._running = False
        threading.Thread(target=work, daemon=True).start()

    # --------------------------------------------------------------- GUI side
    def _on_probe(self, present, permission, battery, charging):
        new = (present, permission, battery, charging)
        changed = new != (self._present, self._permission, self._battery, self._charging)
        was = self.reachable
        self._present, self._permission, self._battery, self._charging = new
        self._misses = self._misses + 1 if present and permission == 'ok' and battery < 0 else 0
        if changed or was != self.reachable:
            self.presenceChanged.emit()
        # read the settings once the pad answers. When it can't be reached its
        # settings and unsaved edits go (Mehmet, 2026-12-13: no editing without
        # the pad); a running Save keeps them, it reports its own result.
        if self.reachable and battery >= 0 and not self._settings:
            self.reloadSettings()
        elif not self.reachable and not self._applying:
            if self._staged:
                self._staged = {}
                self.pendingChanged.emit()
            if self._settings:
                self._settings = {}
                self._settings_status = ''
                self.settingsChanged.emit()
        # every probe, not only on a change: the evdev node can appear a moment
        # after the receiver, and the reader stops itself on unplug
        if present and not self._reader_alive:
            self._start_reader()
        if present and not self._input_timer.isActive():
            self._input_timer.start()
        elif not present:
            self._input_timer.stop()

    @Property(bool, notify=presenceChanged)
    def reachable(self):
        """The pad can be read and written: the receiver is usable and the pad
        answered one of the last two heartbeats (one miss is a radio blip)."""
        return self._present and self._permission == 'ok' and self._misses < 2

    # --------------------------------------------------------------- settings
    @staticmethod
    def _qml(v):
        """Plain QML-friendly copy: tuples -> lists, int dict keys -> str."""
        if isinstance(v, dict):
            return {str(k): AtkBridge._qml(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [AtkBridge._qml(x) for x in v]
        return v

    @staticmethod
    def _view(cfg):
        """Ready-to-show rows for the pages, next to the raw groups."""
        name = lambda c: rt.BUTTONS.get(c) or mf.KEY_NAMES.get(c) or f'code {c}'  # noqa: E731
        view = {'remapRows': [], 'turboRows': [], 'macros': []}
        after = cfg.get('remap') or [0] * len(rt.FRONT_KEYS)
        for src, dst in zip(rt.FRONT_KEYS, after):
            view['remapRows'].append({'key': name(src),
                                      'to': name(dst) if dst and dst != src else ''})
        turbo = cfg.get('turbo') or {}
        for i, key in enumerate(rt.FRONT_KEYS):
            view['turboRows'].append({'key': name(key),
                                      'turbo': bool((turbo.get('turbo') or [0] * 24)[i]),
                                      'auto': bool((turbo.get('auto') or [0] * 24)[i])})
        view['turboSpeed'] = turbo.get('speed_ms', 0)
        keys = cfg.get('macro_keys') or list(mf.MACRO_KEYS)
        for slot, m in sorted((cfg.get('macros') or {}).items()):
            steps = []
            for st in m.get('steps', []):
                held = []
                for k, v in zip(keys, st['states']):
                    if k in mf.STICK_KEYS and v:
                        held.append(f'{name(k)} {mf.DIRECTIONS[v]}')
                    elif k not in mf.STICK_KEYS and v:
                        held.append(name(k))
                steps.append({'keys': ' + '.join(held) or '—', 'time': st['time']})
            view['macros'].append({'slot': slot, 'cycle': m.get('cycle_time', 0),
                                   'press': m.get('burst_mode', 0) == mf.BURST_PRESS,
                                   'steps': steps})
        return view

    @Slot()
    def reloadSettings(self):
        if self._loading:
            return
        self._loading = True
        self._settings_status = 'Reading the pad…'
        self.settingsChanged.emit()

        def work():
            try:
                node, ok = kl.find_receiver()
                if node is None or not ok:
                    raise OSError('receiver not available')
                with self._io, device.Session(node, self._seq) as s:
                    cfg = device.read_settings(s)
                cfg['view'] = self._view(cfg)
                self._settingsDone.emit(self._qml(cfg), '')
            except Exception as e:      # noqa: BLE001 - shown to the user
                self._settingsDone.emit({}, f'Could not read the pad: {e}')
        threading.Thread(target=work, daemon=True).start()

    def _on_settings(self, cfg, error):
        self._loading = False
        if cfg:
            self._settings = dict(cfg)
            if not self._applying:
                # an edit kept through a Save (_in_running_save) that now equals
                # the pad is no change any more: drop it rather than rewrite it
                for group in [g for g, v in self._staged.items()
                              if self._base(g) is not None and self._diff(v, self._base(g)) == 0]:
                    del self._staged[group]
        self._settings_status = error
        self.settingsChanged.emit()

    @Property('QVariantMap', notify=settingsChanged)
    def settings(self):
        return self._settings

    # ------------------------------------------------------ staged edits / Save
    EDITABLE = ('sticks', 'triggers', 'motor', 'lights', 'remap', 'turbo')

    def _base(self, group):
        """The pad's value of a group ('macro:N' is macro slot N), or None."""
        if group.startswith('macro:'):
            return (self._settings.get('macros') or {}).get(group.split(':', 1)[1])
        return self._settings.get(group) if group in self.EDITABLE else None

    @staticmethod
    def _norm(v):
        """QML numbers arrive as floats: whole ones back to int, recursively."""
        if isinstance(v, dict):
            return {k: AtkBridge._norm(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [AtkBridge._norm(x) for x in v]
        if isinstance(v, float) and v.is_integer():
            return int(v)
        return v

    @staticmethod
    def _diff(a, b):
        """How many leaf values differ between two nested values."""
        if isinstance(a, dict) and isinstance(b, dict):
            return sum(AtkBridge._diff(a.get(k), b.get(k)) for k in set(a) | set(b))
        if isinstance(a, list) and isinstance(b, list):
            n = sum(AtkBridge._diff(x, y) for x, y in zip(a, b))
            return n + abs(len(a) - len(b))
        return 0 if a == b else 1

    def _in_running_save(self, group):
        """True while a Save is writing `group`: going back to the pad's old value
        then is a real edit (the Save is about to change the pad), so it stays
        staged instead of cancelling."""
        return self._applying and group in self._apply_snapshot

    @Slot(str, 'QVariant')
    def stageGroup(self, group, value):
        """Stage a whole edited group (vibration, lights, remap, turbo, macro:N).
        A value equal to the pad's cancels the staged edit."""
        if hasattr(value, 'toVariant'):     # a JS array/object from QML arrives as QJSValue
            value = value.toVariant()
        base = self._base(group)
        if base is None or value is None:
            return
        new = self._norm(value)
        if self._diff(new, base) == 0 and not self._in_running_save(group):
            self._staged.pop(group, None)
        else:
            self._staged[group] = new
        self.pendingChanged.emit()

    @Property('QVariantMap', constant=True)
    def keyNames(self):
        """str(button code) -> name, one table for every ATK page."""
        names = {str(c): n for c, n in mf.KEY_NAMES.items()}
        names.update({str(c): n for c, n in rt.BUTTONS.items()})
        return names

    @Property('QVariantList', constant=True)
    def frontKeys(self):
        """Button codes in remap / turbo order (index i = remap slot / turbo bit i)."""
        return list(rt.FRONT_KEYS)

    @Slot(str, str, str, int)
    def setAxis(self, group, side, field, value):
        """Stage one stick/trigger field; a value equal to the pad's cancels it."""
        base = self._settings.get(group)
        if group not in ('sticks', 'triggers') or not base or side not in base or field not in base[side]:
            return
        new = self._staged.get(group) or {k: dict(v) for k, v in base.items()}
        new[side][field] = max(0, min(255, int(value)))
        if new == base and not self._in_running_save(group):
            self._staged.pop(group, None)
        else:
            self._staged[group] = new
        self.pendingChanged.emit()

    @Property('QVariantMap', notify=pendingChanged)
    def effective(self):
        """The settings as they will be after Save (staged edits overlaid)."""
        out = dict(self._settings)
        macros = dict(out.get('macros') or {})
        for group, value in self._staged.items():
            if group.startswith('macro:'):
                macros[group.split(':', 1)[1]] = value
            else:
                out[group] = value
        out['macros'] = macros
        return out

    @Property(int, notify=pendingChanged)
    def pendingCount(self):
        return sum(self._diff(new, self._base(group)) for group, new in self._staged.items())

    @Slot()
    def discardConfig(self):
        if self._staged:
            self._staged = {}
            self.pendingChanged.emit()

    @Slot()
    def applyConfig(self):
        """Write every staged group, each verified (device.apply_group)."""
        if self._applying or not self._staged:
            return
        # a deep copy: an edit made while Save runs must not change what is written
        staged = copy.deepcopy(self._staged)
        self._apply_snapshot = staged
        self._applying = True
        self._apply_status = 'Saving…'
        self.applyStatusChanged.emit()

        def work():
            msgs, done = [], []
            try:
                node, ok = kl.find_receiver()
                if node is None or not ok:
                    raise OSError('receiver not available')
                base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
                rdir = os.path.join(base, 'deadband', 'controller-backups')
                with self._io, device.Session(node, self._seq) as sess:
                    for group, new in staged.items():
                        ok, msg = device.apply_group(sess, group, new, rdir)
                        msgs.append(msg)
                        if not ok:
                            break
                        done.append(group)
            except Exception as e:      # noqa: BLE001 - shown to the user
                msgs.append(f'Save refused: {e}')
            self._applyDone.emit(' · '.join(msgs), done)
        threading.Thread(target=work, daemon=True).start()

    def _on_apply(self, message, done):
        self._applying = False
        self._apply_status = message
        # drop only what reached the pad and was not edited again during Save;
        # a failed or skipped group stays staged for the next Save
        for group in done:
            if self._staged.get(group) == self._apply_snapshot.get(group):
                self._staged.pop(group, None)
        self.applyStatusChanged.emit()
        self.pendingChanged.emit()
        self._settings = {}             # re-read: the page shows what the pad holds now
        self.reloadSettings()

    @Property(str, notify=applyStatusChanged)
    def applyStatus(self):
        return self._apply_status

    @Property(bool, notify=applyStatusChanged)
    def applying(self):
        return self._applying

    @Property(str, notify=settingsChanged)
    def settingsStatus(self):
        return self._settings_status

    # ------------------------------------------------------------- live input
    def _start_reader(self):
        node = kl.find_input_node()
        if node is None:
            return
        self._reader_alive = True

        def read_loop():
            try:
                fd = os.open(node, os.O_RDONLY)
            except OSError:
                self._reader_alive = False
                return
            size = kl.INPUT_EVENT.size
            try:
                while self._present:
                    if not select.select([fd], [], [], 0.25)[0]:
                        continue
                    data = os.read(fd, size * 64)
                    with self._input_lock:
                        for off in range(0, len(data) - size + 1, size):
                            _s, _us, etype, code, value = kl.INPUT_EVENT.unpack_from(data, off)
                            kl.apply_event(self._input, etype, code, value)
            except OSError:
                pass                                    # unplugged
            finally:
                os.close(fd)
                with self._input_lock:
                    self._input = kl.new_input_state()
                self._reader_alive = False
        threading.Thread(target=read_loop, daemon=True).start()

    def _publish_input(self):
        with self._input_lock:
            snap = copy.deepcopy(self._input)
        if snap != self._shown:
            self._shown = snap
            self.inputChanged.emit()

    @Slot(int, int)
    def rumbleTest(self, strong_pct, weak_pct):
        """Rumble the pad once through the kernel (nothing is written to it).
        It only rumbles if the pad's own motor strength is above 0."""
        node = kl.find_input_node()
        if node is None:
            return

        def work():
            try:
                rumble.rumble(node, max(0, min(100, strong_pct)) * 655,
                              max(0, min(100, weak_pct)) * 655, 600)
            except OSError:
                pass
        threading.Thread(target=work, daemon=True).start()

    @Property(QObject, constant=True)
    def feed(self):
        """Live input for ControllerView (see AtkFeed)."""
        return self._feed

    @Property('QVariantMap', notify=inputChanged)
    def buttons(self):
        return self._shown['buttons']

    @Property('QVariantList', notify=inputChanged)
    def sticks(self):
        """[lx, ly, rx, ry], -1..1 (up is negative)."""
        s = self._shown
        return [s['lx'], s['ly'], s['rx'], s['ry']]

    @Property('QVariantList', notify=inputChanged)
    def triggers(self):
        """[lt, rt], 0..1."""
        return [self._shown['lt'], self._shown['rt']]

    @Property('QVariantList', notify=inputChanged)
    def dpad(self):
        """[x, y], each -1/0/1 (up is -1)."""
        return list(self._shown['dpad'])

    @Property(bool, notify=presenceChanged)
    def present(self):
        return self._present

    @Property(str, notify=presenceChanged)
    def permission(self):
        return self._permission

    @Property(int, notify=presenceChanged)
    def battery(self):
        return self._battery

    @Property(bool, notify=presenceChanged)
    def charging(self):
        return self._charging
