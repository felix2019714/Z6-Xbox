"""Stage 1a. No vendor commands, no gamepad."""
from wpd import camera

if __name__ == "__main__":
    try:
        with camera() as (name, _):
            print(f"OK  USB 04B0:0443  WPD_DEVICE_MODEL = {name}")
    except OSError as exc:
        raise SystemExit(f"连接检查失败 | {exc}")
