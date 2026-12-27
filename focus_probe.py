"""Stage 3A. Only read existing camera state. No JPEG or full header on disk."""
from collections import Counter
from pathlib import Path
from time import sleep, perf_counter

from focus import header_only, candidates
from probe import Log
from signals import VALUE, hx

PATH = Path(__file__).with_name("focus.log")
STATUS, IMAGE = 0xD1A2, 0x9203
# Nikon properties readable on this body. Treat changes as clues only.
PROPS = (0xD08D, 0xD1BD, 0xD04F, 0xD061, 0x501C)
STEPS = (("center", "中心"), ("left", "中心左一格"), ("right", "中心右一格"),
         ("up", "中心上一格"), ("down", "中心下一格"), ("return", "回到中心"))


def inspect_stream(reader, log):
    status = reader.read(VALUE, STATUS)
    log("status", usb=status.hex(), body=reader.read(VALUE, 0xD1B8).hex())
    if IMAGE not in reader.supported():
        log("stream", available=False, reason="设备未列出 0x9203")
        return False
    try:
        header = header_only(reader.read(IMAGE))
    except (OSError, ValueError) as err:
        log("stream", available=False, reason=str(err))
        return False
    log("stream", available=True, header_bytes=len(header))
    return True


def capture(reader, log, ask=input):
    streaming = inspect_stream(reader, log)
    print("请用小摇杆把对焦框移到指定位置，松手后再按电脑回车。Q 加回车退出。")
    print("所有方向都相对屏幕中心。若看不到对焦框移动，请退出。")
    records = []
    headers = []
    for i, (label, text) in enumerate(STEPS, 1):
        if ask(f"{i}/6  {text}  [Enter] ").strip().lower() == "q":
            log("cancel")
            return
        log.label = label
        samples = []
        for _ in range(3):
            start = perf_counter()
            sample = {hx(p): reader.read(VALUE, p).hex() for p in PROPS}
            if streaming:
                headers.append(header_only(reader.read(IMAGE)))
            log.poll_ms = round((perf_counter() - start) * 1000, 2)
            log("sample", values=sample)
            samples.append(sample)
            sleep(.08)
        records.append(samples)

    log.label = "report"
    log.poll_ms = None
    stable = []
    for p in map(hx, PROPS):
        groups = [Counter(row[p] for row in group) for group in records]
        if any(len(g) > 1 for g in groups):
            log("unstable", prop=p)
            continue
        values = [next(iter(g)) for g in groups]
        if values[0] == values[-1] and len(set(values)) >= 3:
            stable.append(p)
    log("property_candidates", props=stable)
    if streaming:
        # Keep fields stable across samples and the final return to center.
        if len({len(h) for h in headers}) != 1:
            raise ValueError("取景头长度变化，无法按相同偏移比较")
        for axis, fields in candidates(*headers[:15:3]).items():
            matches = []
            for field in fields:
                values = [field.read(h) for h in headers]
                if values[0] == values[-1] and all(
                        len(set(values[i:i+3])) == 1 for i in range(0, len(values), 3)):
                    matches.append((field.offset, field.fmt, values[::3]))
            log("header_candidates", axis=axis, fields=matches)
    log("complete", positions=len(records))


def main():
    from wpd import camera
    with camera() as (name, reader), PATH.open("a", encoding="utf-8") as file:
        log = Log(file)
        log("model", name=name)
        try:
            capture(reader, log)
        except (ValueError, OSError) as exc:
            log("error", reason=str(exc))
            raise


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("已停止。")
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
