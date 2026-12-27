"""Live calibrated buttons, with opt-in Z6 AF tracking."""
import argparse
from contextlib import nullcontext
import os
import subprocess
import sys

from probe import LOG, Log, run, settings
from signals import Decoder
from output_pad import Pulses, TARGET
from focus import FocusTracker
from liveview import session, read_header


class LiveLog(Log):
    visible = {"model", "ready", "input", "xinput", "stop", "poll_error", "fallback",
               "property_error", "warning", "vendor_error", "test_result",
               "lv_before", "lv_ready", "lv_restored", "af_start", "af_move", "af_error"}


def connect(name, reader, file, config, mode, joy=False, seconds=0, stick=False):
    from xinput_check import slots, new_slot, read, ensure_centered
    import msvcrt

    log = LiveLog(file)
    log("model", name=name, test="stick" if stick else ("joy" if joy else "live"))
    before = slots()
    with (session(reader, log) if stick else nullcontext()) as first, Pulses(config) as out:
        tracker = FocusTracker(first) if stick else None
        if tracker:
            log("af_start", position=tracker.previous, hold_ms=config.get("stick_hold_ms", 180))
        slot = new_slot(before)
        ensure_centered(slot, out)
        previous = None
        observed = set()
        print(f"Xbox 360 已连接 | XInput {slot} | 脉冲 {config['pulse_ms']} ms")
        print("等 ready 后再操作。切回本窗口按 Q 或 Ctrl+C 退出。")
        if joy:
            control = os.path.join(os.environ["SystemRoot"], "System32", "control.exe")
            subprocess.Popen([control, "joy.cpl"])

        def send(item):
            out.push(item)
            log("input", name=item.name, source=item.source, output=TARGET.get(item.name))

        def monitor():
            nonlocal previous
            out.check()
            state = read(slot, axes=True)
            if state is None:
                raise RuntimeError("XInput 设备已断开")
            if state != previous:
                previous = state
                buttons, lt, rt, lx, ly = state
                directions = [key for i, key in enumerate(("UP", "DOWN", "LEFT", "RIGHT"))
                              if buttons & (1 << i)]
                observed.update(directions)
                if rt == 255:
                    observed.add("RT")
                if lx:
                    observed.add("LS_LEFT" if lx < 0 else "LS_RIGHT")
                if ly:
                    observed.add("LS_DOWN" if ly < 0 else "LS_UP")
                log("xinput", dpad="+".join(directions) or "-", LT=lt, RT=rt, LX=lx, LY=ly)
            if sys.stdin.isatty() and msvcrt.kbhit() and msvcrt.getwch().lower() == "q":
                return False
            if tracker:
                try:
                    motion = tracker.update(read_header(reader, timeout=1.5))
                except (ValueError, OSError) as exc:
                    log("af_error", reason=str(exc))
                    raise
                if motion:
                    out.push(motion)
                    log("af_move", source=motion.source, x=motion.x, y=motion.y)

        try:
            run(reader, config, log, send, mode, seconds=seconds, health=monitor, live=True)
        finally:
            if joy:
                log("test_result", observed=sorted(observed))
            log("stop")
    print("已归零并断开虚拟手柄。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enable-xbox", action="store_true")
    parser.add_argument("--stick", action="store_true", help="开启临时 USB 取景并将对焦点移动映射为左摇杆")
    parser.add_argument("--joy", action="store_true", help="挂载后打开 Windows 游戏控制器测试面板")
    parser.add_argument("--seconds", type=int, default=0, help="限时运行，默认持续至退出")
    parser.add_argument("--mode", choices=["auto","ex","get","props"], default="auto")
    args = parser.parse_args()
    config = settings()
    decoder = Decoder(config)
    if not args.enable_xbox or not (decoder.bindings or decoder.shutter or decoder.extra):
        raise SystemExit("手柄未启用。先实测、校准 settings.json，再显式指定 --enable-xbox。")
    from wpd import camera
    with camera() as (name, reader), LOG.open("a", encoding="utf-8") as file:
        connect(name, reader, file, config, args.mode, args.joy, args.seconds, args.stick)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止并请求手柄归零。")
    except (ValueError, OSError, RuntimeError) as exc:
        raise SystemExit(str(exc))
