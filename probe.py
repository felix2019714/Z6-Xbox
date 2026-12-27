"""Stage 1b. JSON Lines diagnostics, optional timed labels and offline replay."""
import argparse
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import time

from signals import GET, EX, VALUE, PROP, OBJECT, COMPLETE, DIALS, Decoder, hx, unpack_events

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "events.log"
STEPS = [
    ("idle", "保持静止，记录背景事件"),
    ("front_left", "前拨轮左转一格"), ("front_right", "前拨轮右转一格"),
    ("rear_left", "后拨轮左转一格"), ("rear_right", "后拨轮右转一格"),
    ("shutter", "单张全按一次，会真实拍照并写卡，可跳过"),
    ("fn1", "按 Fn1"), ("fn2", "按 Fn2"), ("menu", "按 Menu"),
    ("ok", "拍摄界面按 OK"), ("play", "按播放"),
    ("delete", "仅在拍摄界面单按一次删除，勿确认删除，建议跳过"),
    ("release", "按右下角释放模式键"),
    *((f"multi_{en}", f"多重选择器按{zh}") for en, zh in zip(("up","down","left","right"), "上下左右")),
    ("sub", "轻推副选择器，用于对比信号"),
]
NAMES = {PROP: "DevicePropChanged", OBJECT: "ObjectAdded", COMPLETE: "CaptureComplete"}


class Log:
    visible = None

    def __init__(self, file):
        self.file = file
        self.label = "free"
        self.poll_ms = None

    def __call__(self, kind, **fields):
        row = dict(time=datetime.now().astimezone().isoformat(timespec="milliseconds"),
                   label=self.label, poll_ms=self.poll_ms, kind=kind, **fields)
        print(json.dumps(row, ensure_ascii=False), file=self.file, flush=True)
        if self.visible is not None and kind not in self.visible:
            return
        print(row["time"][11:23], self.label, f"{self.poll_ms}ms" if self.poll_ms is not None else "-",
              kind, *(f"{k}={v}" for k, v in fields.items()), flush=True)


class Guide:
    def __init__(self, log, steps):
        self.steps = steps
        self.log = log
        self.index = 0
        self.end = None
        self.prompt()

    def prompt(self):
        self.log.label = "gap"
        if self.index < len(self.steps):
            print(f"\n{self.index+1}/{len(self.steps)} {self.steps[self.index][1]} | 先回拍摄界面。空格开始 5 秒，S 跳过，Q 退出")

    def update(self):
        import msvcrt
        if self.end and time.perf_counter() >= self.end:
            self.log("end")
            self.index += 1
            self.end = None
            self.prompt()
        if self.index == len(self.steps):
            return False
        if msvcrt.kbhit():
            key = msvcrt.getwch().lower()
            if key == "q":
                return False
            if self.end is None and key == " ":
                self.log.label = self.steps[self.index][0]
                self.log("begin", action=self.steps[self.index][1])
                self.end = time.perf_counter() + 5
            elif self.end is None and key == "s":
                self.log("skip", step=self.steps[self.index][0])
                self.index += 1
                self.prompt()
        return self.index < len(self.steps)


def select_op(reader, mode, log):
    if mode == "props":
        return None
    if mode in ("get", "ex"):
        return GET if mode == "get" else EX
    try:
        options = reader.supported()
        log("vendor", GetEvent=GET in options, GetEventEx=EX in options)
        for op in (EX, GET):
            if op in options:
                return op
    except OSError as exc:
        log("vendor_error", reason=str(exc))
    log("warning", reason="未取得尼康事件能力，尝试只读 0x90C7")
    return GET


def run(reader, config, log, sink, mode="auto", steps=None, seconds=0, health=None, live=False):
    decoder = Decoder(config)
    op = select_op(reader, mode, log)
    log("start", op=hx(op) if op else "properties")
    period = config["poll_ms"] / 1000
    sample = (config.get("live_sample_ms", 60) if live else config["sample_ms"]) / 1000
    watched = set(decoder.bindings) if live else set(DIALS)
    ready = not live
    if period < .01 or sample < .05:
        raise ValueError("poll_ms >= 10, sample_ms >= 50")
    previous, retry_at = {}, {}
    started = time.perf_counter()
    next_sample = started
    heartbeat = started + 5
    guide = None
    errors = 0
    while not seconds or time.perf_counter() - started < seconds:
        if health and health() is False:
            break
        if guide and not guide.update():
            break
        t = time.perf_counter()
        due = t >= next_sample
        props = {p for p in watched if retry_at.get(p, 0) <= t} if due else set()
        if due:
            next_sample = t + sample
        packet = b""
        events = []
        if op:
            try:
                packet = reader.read(op)
                events = unpack_events(op, packet)
                errors = 0
            except (OSError, ValueError) as exc:
                log.poll_ms = round((time.perf_counter() - t)*1000, 3)
                log("poll_error", op=hx(op), error=str(exc), raw=packet.hex())
                errors += 1
                if errors < 3:
                    time.sleep(.15)
                    continue
                if mode != "auto":
                    raise
                op = GET if op == EX else None
                errors = 0
                next_sample = 0
                log("fallback", mode=hx(op) if op else "仅属性采样，无法探测快门和 UI 事件")
                continue
        for code, params in events:
            if code == PROP and params and params[0] <= 0xffff and (not live or params[0] in watched):
                props.add(params[0])
        reads = {}
        for prop in sorted(props):
            try:
                reads[prop] = reader.read(VALUE, prop)
            except OSError as exc:
                reads[prop] = str(exc)
        log.poll_ms = round((time.perf_counter() - t)*1000, 3)
        if events:
            log("packet", op=hx(op), raw=packet.hex())
        for code, params in events:
            sig = "/".join([hx(code), *(f"0x{p:08X}" for p in params)])
            log("event", code=hx(code), params=[f"0x{p:08X}" for p in params],
                signature=sig, event=NAMES.get(code, "unknown"))
            if not ready:
                continue  # Drain stale capture events on initial connection.
            if item := decoder.event(code, params):
                sink(item)
            elif code in (OBJECT, COMPLETE):
                log("candidate", name="capture", source=sig)
        for prop, data in reads.items():
            if isinstance(data, str):
                log("property_error", prop=hx(prop), error=data)
                retry_at[prop] = t + 5
                continue
            retry_at.pop(prop, None)
            if data != previous.get(prop) or any(c == PROP and p and p[0] == prop for c,p in events):
                fields = {"value": "0x" + data[::-1].hex().upper()} if prop in DIALS else {}
                log("property", prop=hx(prop), raw=data.hex(), **fields)
                previous[prop] = data
                if item := decoder.property(prop, data):
                    sink(item)
        if not op and retry_at.keys() >= watched:
            raise OSError("事件和拨轮属性均不可读，请查看 events.log")
        if not ready:
            ready = True
            log("ready", op=hx(op) if op else "properties", sample_ms=round(sample * 1000))
        if steps and guide is None:
            guide = Guide(log, steps)
        if t >= heartbeat:
            log("alive", op=hx(op) if op else "properties")
            heartbeat = t + 5
        time.sleep(max(0, period - (time.perf_counter() - t)))


def replay(path, config):
    decoder = Decoder(config)
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        item = None
        if row["kind"] == "start":
            decoder = Decoder(config)
        elif row["kind"] == "event":
            item = decoder.event(int(row["code"], 16), tuple(int(p,16) for p in row["params"]))
        elif row["kind"] == "property":
            item = decoder.property(int(row["prop"], 16), bytes.fromhex(row["raw"]))
        if item:
            print(row["time"], row["label"], item)


def settings():
    return json.loads((ROOT / "settings.json").read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--guided", action="store_true")
    group.add_argument("--wheels", action="store_true", help="静止基线及四个拨轮方向")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--mode", choices=["auto","get","ex","props"], default="auto")
    parser.add_argument("--seconds", type=int, default=0)
    args = parser.parse_args()
    config = settings()
    if args.replay:
        return replay(args.replay, config)
    from wpd import camera
    with camera() as (name, reader), LOG.open("a", encoding="utf-8") as file:
        log = Log(file)
        log("model", name=name)
        try:
            steps = STEPS[:5] if args.wheels else STEPS if args.guided else None
            run(reader, config, log, lambda e: log("input", **asdict(e)),
                args.mode, steps, args.seconds)
        finally:
            log("stop")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止。")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
