"""
AtkBridge - exposes the ATK Axe / Axe Pro pad to the QML UI.
============================================================
The pad talks JinTuoDa's KeyLinker protocol on the 2.4 GHz receiver's vendor
interface (vendors/atk/keylinker.py). For now this bridge only READS: it finds
the receiver, and every few seconds sends one heartbeat, whose reply carries
the battery (four steps: 0/33/67/100 %) and the charging flag.

In the charging dock the receiver re-enumerates as 1a34:f517 "Receiver Update"
(its update mode). That id is never opened, so a docked pad reads as absent.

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

from PySide6.QtCore import QObject, Property, QTimer, Signal

from vendors.atk import keylinker as kl


class AtkBridge(QObject):
    presenceChanged = Signal()      # present / permission / battery / charging changed
    inputChanged = Signal()         # live buttons / sticks / triggers changed
    _probeDone = Signal(bool, str, int, bool)

    POLL_MS = 3000

    def __init__(self, parent=None, start=True):
        super().__init__(parent)
        self._present = False
        self._permission = 'absent'     # ok | no-access | absent
        self._battery = -1              # %, -1 = unknown
        self._charging = False
        self._seq = kl.Sequence()
        self._running = False
        self._probeDone.connect(self._on_probe)
        self._input = kl.new_input_state()       # written by the reader thread
        self._input_lock = threading.Lock()
        self._shown = kl.new_input_state()       # what QML sees (GUI thread)
        self._reader_alive = False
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
    def _probe(seq):
        """(present, permission, battery, charging) from one look at the receiver."""
        node, ok = kl.find_receiver()
        if node is None:
            return False, 'absent', -1, False
        if not ok:
            return True, 'no-access', -1, False
        try:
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
                self._probeDone.emit(*self._probe(self._seq))
            finally:
                self._running = False
        threading.Thread(target=work, daemon=True).start()

    # --------------------------------------------------------------- GUI side
    def _on_probe(self, present, permission, battery, charging):
        new = (present, permission, battery, charging)
        changed = new != (self._present, self._permission, self._battery, self._charging)
        self._present, self._permission, self._battery, self._charging = new
        if changed:
            self.presenceChanged.emit()
        # every probe, not only on a change: the evdev node can appear a moment
        # after the receiver, and the reader stops itself on unplug
        if present and not self._reader_alive:
            self._start_reader()
        if present and not self._input_timer.isActive():
            self._input_timer.start()
        elif not present:
            self._input_timer.stop()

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
