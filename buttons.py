"""Stage 1D. Compare two labeled runs. Never infer or install a binding."""
from collections import Counter, defaultdict

from probe import LOG, Log, run, settings
from signals import COMPLETE, OBJECT, hx


DIRECTIONS = tuple(zip(("up", "down", "left", "right"), "上下左右"))
ACTIONS = {
    "idle": "静止，手离开相机",
    "fn1": "镜头旁 Fn1 按住约 1 秒后松开，不转拨轮",
    "fn2": "镜头旁 Fn2 按住约 1 秒后松开，不转拨轮",
    "menu": "点按 Menu 一次，等 end 后再退出菜单",
    "ok": "确认在拍摄画面且无对话框，再点按 OK 一次",
    "release": "右下角释放模式键按住约 1 秒后松开，不转拨轮",
    "play": "点按播放一次，等 end 后再退出回放",
    **{f"multi_{k}": f"OK 周围的多重选择器，点按{v}一次" for k, v in DIRECTIONS},
    **{f"sub_{k}": f"副选择器小摇杆，向{v}轻推一次，不按下中心" for k, v in DIRECTIONS},
    "delete": "建议按 S 跳过。仅在拍摄画面可单按一次删除键，严禁再次按下或确认",
}
STEPS = [(f"r{n}_{key}", f"第 {n}/2 轮  {text}")
         for n in (1, 2) for key, text in ACTIONS.items()]


class ButtonLog(Log):
    # All raw data still goes to events.log. Keep the next prompt visible.
    visible = {"begin", "end", "skip", "model", "start", "stop", "fallback",
               "poll_error", "property_error", "warning", "vendor_error"}

    def __init__(self, file):
        super().__init__(file)
        self.seen = defaultdict(Counter)
        self.finished = set()
        self.noisy = set()
        self.owners = defaultdict(set)
        self.unreliable = False

    def __call__(self, kind, **fields):
        super().__call__(kind, **fields)
        label = self.label
        if kind == "event":
            signature = fields["signature"]
            self.seen[label][signature] += 1
            # Outside a guided window every event counts as background.
            action = label.split("_", 1)[-1]
            self.owners[signature].add(action)
            if fields["code"] in (hx(COMPLETE), hx(OBJECT)):
                self.noisy.add(label)
        elif kind == "end":
            self.finished.add(label)
            print(f"该步记录 {self.seen[label].total()} 条事件。现在可以退出菜单或回放。")
        elif kind in ("poll_error", "fallback"):
            self.unreliable = True
            if kind == "fallback" and not fields["mode"].startswith("0x"):
                raise OSError("事件通道已不可用。停止测试，避免把通信失败判成无信号。")
        elif kind == "property_error":
            self.noisy.add(label)

    def result(self, key):
        pair = [f"r{n}_{key}" for n in (1, 2)]
        required = set(pair) | {"r1_idle", "r2_idle"}
        if not required <= self.finished:
            return "未完成两轮或缺少静止对照", []
        if self.unreliable or required & self.noisy:
            return "有通信异常或拍摄干扰，需复核", []
        first, second = (self.seen[label] for label in pair)
        if not first and not second:
            return "两轮均未记录到事件", []
        common = first.keys() & second.keys()
        if not common:
            return "两轮信号不一致，需复核原始参数", []
        unique = sorted(s for s in common if self.owners[s] == {key})
        if not unique:
            return "与背景或其他操作共用信号", sorted(common)
        if any(first[s] == second[s] == 1 for s in unique):
            return "发现独立候选，待复核", unique
        return "候选重复出现，需检查按下和松开", unique

    def report(self):
        self.label = "body_report"
        self.poll_ms = None
        print("\n===== BUTTON REPORT =====")
        for key in ACTIONS:
            if key == "idle":
                continue
            status, signatures = self.result(key)
            counts = [self.seen[f"r{n}_{key}"].total() for n in (1, 2)]
            print(f"{key:12} {counts[0]:3}/{counts[1]:3}  {status}")
            self("button_result", key=key, counts=counts, status=status, signatures=signatures)
        print("报告已追加到 events.log。候选仅供分析，未自动绑定按键。")


def main():
    from wpd import camera
    print("阶段 1D | 两轮，每步按空格，看到 begin 再操作，看到 end 后恢复拍摄画面。")
    print("不要操作快门或拨轮。请在两步之间退出菜单、回放及任何确认框。")
    print("删除键可跳过。S 跳过当前待测项，Q 结束并汇总。")
    with LOG.open("a", encoding="utf-8") as file:
        log = ButtonLog(file)
        with camera() as (name, reader):
            log("model", name=name, test="body")
            try:
                run(reader, settings(), log,
                    lambda i: log("input", name=i.name, source=i.source), steps=STEPS)
            finally:
                log("stop")
        log.report()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止。已记录的数据保留在 events.log。")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
