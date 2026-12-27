"""Stage 3B. Compare six positions in the header of the active USB stream."""
from time import perf_counter, sleep

from focus import candidates
from focus_probe import PATH
from liveview import read_header, session
from probe import Log

POSITIONS = (
    ("center", "保持起点不动"),
    ("left", "从起点向左轻推 1 格"),
    ("right", "从当前位置向右轻推 2 格，至起点右侧"),
    ("up", "向左 1 格回到起点，再向上 1 格"),
    ("down", "向下 2 格，至起点下方"),
    ("return", "向上 1 格，回到起点"),
)


def analyze(groups, log):
    """Only export differences, not the image, entire header or any fixed offsets."""
    if len(groups) != len(POSITIONS) or any(not g for g in groups):
        raise ValueError("位置样本不完整")
    first = [g[0] for g in groups]
    length = len(first[0])
    if any(len(h) != length for g in groups for h in g):
        raise ValueError("取景头长度有变化，无法对齐")
    log.label = "report"
    log.poll_ms = None
    # Identify changes in single bytes as well as multi-byte fields. A real
    # coordinate may occupy a packed structure or have one constant byte.
    stable = {i for i in range(length)
              if all(all(h[i] == g[0][i] for h in g) for g in groups)}
    changes = {i: [h[i] for h in first] for i in sorted(stable)
               if any(h[i] != first[0][i] for h in first[1:])}
    log("lv_differences", offsets=changes)
    axes = {}
    for axis, fields in candidates(*first[:5]).items():
        found = []
        for field in fields:
            values = [field.read(h) for h in first]
            if values[0] != values[-1]:
                continue
            if all(all(field.read(h) == value for h in g)
                   for g, value in zip(groups, values)):
                found.append([field.offset, field.fmt, values])
        axes[axis] = found
        log("lv_axis", axis=axis, fields=found)
    return axes


def position_ready(reader, deadline):
    import msvcrt
    while perf_counter() < deadline:
        if msvcrt.kbhit():
            key = msvcrt.getwch()
            if key.lower() == "q":
                return False
            if key in ("\r", " "):
                return True
        # Keep the USB view alive even when the operator is not moving.
        read_header(reader)
        sleep(.1)
    raise TimeoutError("已到 3 分钟上限，结束取景")


def measure(reader, log, wait=position_ready):
    groups = []
    with session(reader, log) as first:
        deadline = perf_counter() + 180
        print("已开启 USB 取景。按提示推小摇杆，松开后按回车。按 Q 可提前结束。")
        print("若机身屏幕熄灭，请按下方相对步数操作，勿按快门或转动拨轮。")
        for i, (label, prompt) in enumerate(POSITIONS, 1):
            log.label = label
            print(f"\n{i}/6  {prompt}  [Enter]", flush=True)
            if not wait(reader, deadline):
                log("cancel")
                return
            # Discard the first frame after movement; it may still be queued.
            read_header(reader)
            sleep(.18)
            samples = []
            start = perf_counter()
            for _ in range(5):
                header = read_header(reader)
                if len(header) != len(first):
                    raise ValueError("取景格式改变，请保持相同画面缩放")
                samples.append(header)
                sleep(.07)
            groups.append(samples)
            log("lv_position", frames=len(samples), elapsed_ms=round((perf_counter()-start)*1000))
    axes = analyze(groups, log)
    log("lv_complete", positions=len(groups), x=len(axes["x"]), y=len(axes["y"]))
    if all(axes.values()):
        print("找到双轴候选，待复核。尚未输出左摇杆。")
    else:
        print("未找到完整双轴，请保留 focus.log 用于分析。")


def main():
    from wpd import camera
    print("阶段 3B | 请先关闭其他联机程序，选单点 AF，把对焦框放到画面中央。")
    print("按回车开启 USB 取景，最多 3 分钟。请用 Q 退出，勿直接关闭窗口。")
    if input("准备就绪 [Enter]，取消 [Q + Enter] ").strip().lower() == "q":
        return
    with camera() as (name, reader), PATH.open("a", encoding="utf-8") as f:
        log = Log(f)
        log("model", name=name, test="lv_positions")
        try:
            measure(reader, log)
        except (OSError, ValueError) as exc:
            log("lv_error", error=str(exc))
            raise


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("已中止。")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
