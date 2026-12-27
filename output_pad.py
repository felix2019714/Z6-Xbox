"""Independent input consumer. vgamepad is imported only for live output."""
from queue import Queue, Empty
from threading import Thread, Event
import time
from signals import StickMotion

TARGET = {
    "front_left": "DPAD_UP", "front_right": "DPAD_DOWN",
    "rear_left": "DPAD_LEFT", "rear_right": "DPAD_RIGHT",
    "shutter": "RT", "fn1": "LT", "fn2": "LT",
    "menu": "START", "ok": "GUIDE", "play": "LEFT_SHOULDER",
    "delete": "RIGHT_SHOULDER", "release": "BACK",
    "multi_up": "Y", "multi_down": "A", "multi_left": "X", "multi_right": "B",
}
OPPOSITE = {"DPAD_UP": "DPAD_DOWN", "DPAD_LEFT": "DPAD_RIGHT"}
OPPOSITE.update({v:k for k,v in OPPOSITE.items()})


class Xbox:
    def __init__(self):
        import vgamepad as vg
        self.buttons = vg.XUSB_BUTTON
        self.device = vg.VX360Gamepad()

    def send(self, active, stick=(0, 0)):
        pad = self.device
        pad.reset()
        if stick != (0, 0):
            pad.left_joystick(x_value=stick[0], y_value=stick[1])
        for key in active:
            if key == "LT":
                pad.left_trigger(value=255)
            elif key == "RT":
                pad.right_trigger(value=255)
            else:
                pad.press_button(button=getattr(self.buttons, "XUSB_GAMEPAD_" + key))
        pad.update()


class Pulses:
    """All bus writes occur on one thread, even if a camera read blocks."""
    def __init__(self, config, factory=Xbox):
        self.duration = config["pulse_ms"] / 1000
        self.debounce = config["debounce_ms"] / 1000
        self.hold = config.get("stick_hold_ms", 180) / 1000
        if not .05 <= self.hold <= .5:
            raise ValueError("stick_hold_ms 需为 50 到 500")
        if not 0.080 <= self.duration <= 0.150 or not 0 <= self.debounce < self.duration:
            raise ValueError("pulse_ms 需为 80 到 150，debounce_ms 需非负且短于脉冲")
        self.factory = factory
        self.queue = Queue()
        self.ready = Event()
        self.stop = Event()
        self.error = None
        self.thread = Thread(target=self._worker, daemon=True)

    def __enter__(self):
        self.thread.start()
        self.ready.wait()
        self.check()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.queue.put(None)
        self.thread.join()
        self.check()

    def check(self):
        if self.error:
            raise RuntimeError(f"手柄输出失败 | {self.error}") from self.error

    def push(self, item):
        self.check()
        if isinstance(item, StickMotion) or item.name in TARGET:
            self.queue.put((time.perf_counter(), item))

    def center_on_connect(self):
        self.check()
        self.queue.put((time.perf_counter(), None))

    def _worker(self):
        try:
            pad = self.factory()
            try:
                pad.send(set())
                self.ready.set()
                self._process(pad)
            finally:
                pad.send(set())
        except Exception as exc:
            self.error = exc
        finally:
            self.ready.set()

    def _process(self, pad):
        active, last = {}, {}
        stick, expires = (0, 0), 0
        while not self.stop.is_set():
            deadlines = list(active.values())
            if expires:
                deadlines.append(expires)
            timeout = max(0, min(deadlines) - time.perf_counter()) if deadlines else None
            try:
                event = self.queue.get(timeout=timeout)
            except Empty:
                event = None
            now = time.perf_counter()
            before = (set(active), stick)
            active = {key:end for key,end in active.items() if end > now}
            if now >= expires:
                stick, expires = (0, 0), 0
            if event:
                stamp, item = event
                if item is None:
                    # The bus can ignore initial zero reports before enumeration.
                    # Change one integer unit and center, only during startup.
                    pad.send(set(), (1, 0))
                    pad.send(set())
                    continue
                if isinstance(item, StickMotion):
                    if stamp + self.hold > now:
                        stick, expires = (item.x, item.y), stamp + self.hold
                elif stamp - last.get(item.name, float("-inf")) >= self.debounce:
                    key = TARGET[item.name]
                    last[item.name] = stamp
                    active.pop(OPPOSITE.get(key), None)
                    active[key] = now + self.duration
            if (set(active), stick) != before:
                if stick == (0, 0):
                    pad.send(set(active))
                else:
                    pad.send(set(active), stick)
