"""Bounded Nikon USB Live View session. Only return the bytes preceding JPEG."""
from contextlib import contextmanager
from time import perf_counter, sleep

from focus import header_only
from signals import VALUE

STATUS = 0xD1A2
IMAGE = 0x9203


def status(reader):
    return reader.read(VALUE, STATUS)


def read_header(reader, timeout=1.0):
    end = perf_counter() + timeout
    while True:
        try:
            return header_only(reader.read(IMAGE))
        except (OSError, ValueError):
            if perf_counter() >= end:
                raise
            sleep(.08)


def stop(reader):
    """Wait out DeviceBusy and verify the original OFF state."""
    for attempt in range(8):
        try:
            if attempt and status(reader) == b"\0":
                return
            reader.live_view(enable=False)
            for _ in range(5):
                sleep(.08)
                if status(reader) == b"\0":
                    return
        except OSError:
            if attempt == 7:
                raise
            sleep(.15)
    raise OSError("无法确认 USB 取景已关闭，请检查相机并在必要时手动关机。")


@contextmanager
def session(reader, log):
    if not {0x9201, 0x9202, IMAGE} <= reader.supported():
        raise OSError("未检测到完整的 USB Live View 操作支持")
    initial = status(reader)
    log("lv_before", usb=initial.hex())
    if initial != b"\0":
        raise OSError("USB 取景已开启或状态不明，不接管已有会话。")
    started = False
    try:
        reader.live_view(enable=True)
        started = True
        sleep(.25)
        header = read_header(reader, timeout=3.0)
        log("lv_ready", usb=status(reader).hex(), header_bytes=len(header))
        yield header
    finally:
        # Also handle an interrupted command whose response never reached Python.
        if started or status(reader) == b"\x01":
            stop(reader)
            log("lv_restored", usb="00")


def preflight():
    from wpd import camera
    from focus_probe import PATH
    from probe import Log
    with camera() as (name, reader), PATH.open("a", encoding="utf-8") as f:
        log = Log(f)
        log("model", name=name, test="lv_preflight")
        try:
            with session(reader, log) as first:
                for _ in range(3):
                    t = perf_counter()
                    header = read_header(reader)
                    log("lv_sample", header_bytes=len(header), same_size=len(header)==len(first),
                        read_ms=round((perf_counter() - t) * 1000, 2))
                    sleep(.08)
        except (ValueError, OSError) as exc:
            log("lv_error", error=str(exc))
            raise


if __name__ == "__main__":
    preflight()
