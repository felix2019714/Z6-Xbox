"""PTP bytes -> observations -> explicitly calibrated physical inputs."""
from dataclasses import dataclass
from fractions import Fraction
from struct import unpack_from

GET, EX, VALUE = 0x90C7, 0x941C, 0x1015
PROP, OBJECT, COMPLETE = 0x4006, 0x4002, 0x400D
DIALS = {0x5007: "f_number", 0x500D: "exposure_time", 0xD100: "nikon_time"}
KEYS = ("fn1", "fn2", "menu", "ok", "play", "delete", "release",
        "multi_up", "multi_down", "multi_left", "multi_right")


def hx(n):
    return f"0x{n:04X}"


def unpack_events(op, data):
    # libgphoto2 ptp-pack.c: ptp_unpack_Nikon_EC and ptp_unpack_Nikon_EC_EX
    if op not in (GET, EX) or len(data) < 2:
        raise ValueError("missing Nikon event header")
    count, = unpack_from("<H", data)
    pos = 4 if op == EX and (count or len(data) >= 4) else 2
    result = []
    for _ in range(count):
        if len(data) < pos + (4 if op == EX else 2):
            raise ValueError("short event header")
        code, = unpack_from("<H", data, pos)
        pos += 2
        n = 1
        if op == EX:
            n, = unpack_from("<H", data, pos)
            pos += 2
        if n > 5 or pos + n * 4 > len(data):
            raise ValueError("invalid event parameters")
        result.append((code, unpack_from(f"<{n}I", data, pos)))
        pos += n * 4
    if pos != len(data):
        raise ValueError("unexpected trailing bytes")
    return result


def dial_value(prop, data):
    if len(data) != (2 if prop == 0x5007 else 4):
        return None
    value = int.from_bytes(data, "little")
    if value == 0 or value >= 0xfffffffd:
        return None
    if prop == 0xD100:
        a, b = divmod(value, 65536)
        return Fraction(a, b) if a and b else None
    return value


@dataclass(frozen=True)
class Input:
    name: str
    source: str


@dataclass(frozen=True)
class StickMotion:
    """Direction change from the input device; positive Y is up."""
    x: int
    y: int
    source: str


class Decoder:
    def __init__(self, settings):
        self.previous = {}
        self.bindings = {}
        self.extra = {}
        self.shutter = settings["shutter"]
        if self.shutter not in ("", hx(OBJECT), hx(COMPLETE)):
            raise ValueError("shutter must be empty or one observed capture code")
        for wheel in ("front", "rear"):
            code = settings[wheel]["property"]
            if not code:
                continue
            prop = int(code, 16)
            sense = settings[wheel]["left_when"]
            if prop not in DIALS or prop in self.bindings or sense not in ("inc", "dec"):
                raise ValueError(f"invalid or conflicting {wheel} calibration")
            self.bindings[prop] = wheel, sense
        for button, signature in settings["verified"].items():
            if not signature:
                continue
            if button not in KEYS or signature in self.extra:
                raise ValueError("unknown key or duplicated signature")
            if signature.split("/")[0] in (hx(OBJECT), hx(COMPLETE)):
                raise ValueError("capture events reserved for shutter")
            self.extra[signature] = button

    def event(self, code, params):
        sig = "/".join([hx(code), *(f"0x{p:08X}" for p in params)])
        if hx(code) == self.shutter:
            return Input("shutter", sig)
        if sig in self.extra:
            return Input(self.extra[sig], sig)
        return None

    def property(self, prop, data):
        if prop not in DIALS:
            return None
        value = dial_value(prop, data)
        old = self.previous.get(prop)
        self.previous[prop] = value
        if value is None or old is None or old == value:
            return None
        direction = "inc" if value > old else "dec"
        source = f"{hx(prop)} {old}->{value} {direction}"
        if prop in self.bindings:
            wheel, sense = self.bindings[prop]
            return Input(wheel + ("_left" if direction == sense else "_right"), source)
        return Input(DIALS[prop] + "_" + direction, source)
