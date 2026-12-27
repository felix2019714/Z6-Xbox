"""Offline field search and relative movement for the measured Z6 frame layout."""
from dataclasses import dataclass
from struct import unpack_from, calcsize
from signals import StickMotion


def header_only(frame):
    # Candidate boundary only. Never persist the JPEG.
    pos = frame.find(b"\xff\xd8\xff")
    if not 0 < pos <= 65536:
        raise ValueError("找不到可信的 JPEG 起点")
    return frame[:pos]


@dataclass(frozen=True)
class Field:
    offset: int
    fmt: str

    def read(self, header):
        return unpack_from(self.fmt, header, self.offset)[0]


def candidates(center, left, right, up, down):
    """Return possible fields from five controlled samples, never auto-bind."""
    samples = (center, left, right, up, down)
    if len({len(s) for s in samples}) != 1:
        raise ValueError("请以相同的取景格式、尺寸和缩放重新采样")
    result = {"x": [], "y": []}
    for fmt in (">H", "<H", ">I", "<I"):
        for offset in range(len(center) - calcsize(fmt) + 1):
            f = Field(offset, fmt)
            c, l, r, u, d = (f.read(s) for s in samples)
            if u == d == c and min(l,r) < c < max(l,r):
                result["x"].append(f)
            if l == r == c and min(u,d) < c < max(u,d):
                result["y"].append(f)
    return result


def stick_delta(previous, current, deadzone=0, *, periods=None):
    """Movement only. For a9 wrap, use calibrated grid periods (span + step)."""
    if previous is None or current is None:
        return 0, 0
    def axis(delta, period):
        if period is not None:
            if period <= 0:
                raise ValueError("坐标周期必须为正数")
            delta %= period
            if delta * 2 == period:
                return 0  # No unique shortest path.
            if delta * 2 > period:
                delta -= period
        return 0 if abs(delta) <= deadzone else (32767 if delta > 0 else -32767)
    px, py = periods if periods is not None else (None, None)
    return axis(current[0] - previous[0], px), axis(previous[1] - current[1], py)


def af_position(header):
    # Six positions in focus.log, offset counted from the first header byte.
    if len(header) != 384 or unpack_from(">4H", header, 12) != (6048, 4024, 6048, 4024):
        raise ValueError("未知取景格式。请恢复全画幅照片模式、退出放大，重新检查。")
    x, y = unpack_from(">HH", header, 28)
    if not (0 < x < 6048 and 0 < y < 4024):
        return None
    return x, y


class FocusTracker:
    def __init__(self, first):
        self.previous = af_position(first)

    def update(self, header):
        previous, self.previous = self.previous, af_position(header)
        # The frame dimensions give a half-frame threshold for a9 wrap jumps.
        x, y = stick_delta(previous, self.previous, deadzone=8, periods=(6048, 4024))
        if x or y:
            return StickMotion(x, y, f"{previous}->{self.previous}")
        return None
