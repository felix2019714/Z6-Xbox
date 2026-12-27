"""Summarize labeled windows in the latest session. Never write bindings."""
from collections import Counter, defaultdict
import json

from probe import LOG
from signals import Decoder


def summarize(lines):
    rows = defaultdict(Counter)
    observed = defaultdict(set)
    decoder = Decoder({"shutter":"","front":{"property":""},"rear":{"property":""},"verified":{}})
    for line in lines:
        r = json.loads(line)
        if r["kind"] == "start":
            rows.clear()
            observed.clear()
            decoder.previous.clear()
        label = r["label"]
        if r["kind"] == "begin":
            rows[label]
        elif r["kind"] == "event":
            sig = r["signature"]
            rows[label][sig] += 1
            observed[sig].add(label)
        elif r["kind"] == "property":
            item = decoder.property(int(r["prop"],16), bytes.fromhex(r["raw"]))
            if item:
                rows[label][item.name] += 1
        elif r["kind"] in ("poll_error", "property_error", "fallback"):
            rows[label][r["kind"]] += 1
    for label, counts in rows.items():
        parts = []
        for signal,n in counts.items():
            shared = " [多窗口出现]" if len(observed[signal]) > 1 else ""
            parts.append(f"{signal} ×{n}{shared}")
        print(label, " | ".join(parts) or "本窗口未记录到变化")


if __name__ == "__main__":
    if not LOG.exists():
        raise SystemExit("尚无 events.log，请先完成引导探测。")
    with LOG.open(encoding="utf-8") as f:
        summarize(f)
