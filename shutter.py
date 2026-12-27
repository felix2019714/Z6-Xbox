"""Stage 1C. Observe physical captures, then replay only unambiguous events."""
from collections import Counter
from threading import Event
from time import perf_counter

from output_pad import Pulses
from probe import LOG, Log, run, settings
from signals import COMPLETE, OBJECT, Decoder, hx

STEPS = [
    ("idle", "静止，不碰相机"),
    ("half", "仅半按快门约 1 秒后松开，不拍照"),
    ("full_1", "第 1 张，机身全按一次后立即松开"),
    ("full_2", "第 2 张，机身全按一次后立即松开"),
]
SHOTS = ("full_1", "full_2")
CODES = (hx(COMPLETE), hx(OBJECT))


class ShutterLog(Log):
    def __init__(self, file):
        super().__init__(file)
        self.finished = []
        self.events = []
        self.unreliable = False

    def __call__(self, kind, **fields):
        super().__call__(kind, **fields)
        if kind == "end":
            self.finished.append(self.label)
        elif kind == "event" and fields["code"] in CODES:
            self.events.append((self.label, fields["code"], fields["params"]))
        elif kind in ("poll_error", "fallback"):
            self.unreliable = True
            if kind == "fallback" and not fields["mode"].startswith("0x"):
                raise OSError("事件队列不可用，已停止。无需继续拍照。")

    def source(self):
        if self.unreliable or self.finished != [name for name, _ in STEPS]:
            return None
        for code in CODES:
            # Count every matching event, including those outside the shot windows.
            counts = Counter(label for label, event, _ in self.events if event == code)
            if counts == Counter(SHOTS):
                return code
        return None


class TerminalRT:
    """Test adapter for the normal pulse worker. No virtual bus."""
    def __init__(self, log):
        self.log = log
        self.released = Event()
        self.start = None

    def send(self, active):
        if "RT" in active and self.start is None:
            self.start = perf_counter()
            self.log("RT_DOWN", value=255)
        elif "RT" not in active and self.start is not None:
            duration = round(1000 * (perf_counter() - self.start), 1)
            self.start = None
            self.log("RT_UP", value=0, duration_ms=duration)
            self.released.set()


def report(log, config):
    log.poll_ms = None
    log.label = "shutter_report"
    for code in CODES:
        counts = Counter(label for label, c, _ in log.events if c == code)
        log("counts", code=code, windows=dict(counts))
    code = log.source()
    if not code:
        log("REVIEW", reason="窗口未完成、轮询异常或没有稳定的单次事件。保留原始日志，未模拟 RT。")
        return
    log("replay", source=code, target_ms=config["pulse_ms"])
    decoder = Decoder(dict(config, shutter=code))
    terminal = TerminalRT(log)
    with Pulses(config, factory=lambda: terminal) as pulses:
        for label, event, params in log.events:
            if event != code:
                continue
            item = decoder.event(int(event, 16), tuple(int(p, 16) for p in params))
            log.label = "replay_" + label
            log("input", name=item.name, source=item.source)
            terminal.released.clear()
            pulses.push(item)
            if not terminal.released.wait(2):
                pulses.check()
                raise RuntimeError("等待 RT 归零超时")
    log.label = "shutter_report"
    log("RT_REPLAY_OK", source=code, pulses=2)


def main():
    from wpd import camera
    print("阶段 1C | 仅监听。请用单张模式，机身全按会真实拍照并写卡。")
    print("每步按空格，看到 begin 再操作。结束后仅在终端回放 RT。")
    config = settings()
    with LOG.open("a", encoding="utf-8") as file:
        log = ShutterLog(file)
        with camera() as (name, reader):
            log("model", name=name, test="shutter")
            try:
                run(reader, config, log, lambda item: log("input", name=item.name,
                    source=item.source), steps=STEPS)
            finally:
                log("stop")
        report(log, config)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止。")
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc))
