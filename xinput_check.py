"""Windows XInput readback. Direct execution briefly tests a real virtual pad."""
import ctypes as c
from time import perf_counter, sleep

from output_pad import Pulses
from probe import settings
from signals import Decoder


class State(c.Structure):
    _fields_ = [("serial", c.c_uint32), ("buttons", c.c_uint16),
                ("lt", c.c_uint8), ("rt", c.c_uint8), ("sticks", c.c_int16 * 4)]


get_state = c.WinDLL("XInput1_4.dll", winmode=0x800).XInputGetState
get_state.argtypes = [c.c_uint32, c.POINTER(State)]
get_state.restype = c.c_uint32


def read(slot, axes=False):
    state = State()
    code = get_state(slot, c.byref(state))
    if code == 1167:  # ERROR_DEVICE_NOT_CONNECTED
        return None
    if code:
        raise c.WinError(code)
    buttons = state.buttons, state.lt, state.rt
    return buttons + tuple(state.sticks[:2]) if axes else buttons


def slots():
    return {i for i in range(4) if read(i) is not None}


def new_slot(before):
    end = perf_counter() + 5
    while perf_counter() < end:
        added = slots() - before
        if len(added) == 1:
            return added.pop()
        sleep(.05)
    raise RuntimeError("无法确认新增的 XInput 手柄。请关闭重复启动的程序，确认有空闲手柄槽位。")


def wait_for(slot, expected):
    end = perf_counter() + 1
    while perf_counter() < end:
        state = read(slot, axes=len(expected) == 5)
        if state == expected:
            return perf_counter()
        sleep(.002)
    raise RuntimeError(f"XInput {slot} 应为 {expected}，实际为 {state}")


def ensure_centered(slot, output):
    # Wait for Windows to finish publishing the new device before the first
    # report. Refuse to start the camera input loop with any non-neutral axis.
    neutral = (0, 0, 0, 0, 0)
    sleep(.1)
    for _ in range(4):
        if read(slot, axes=True) == neutral:
            sleep(.05)
            if read(slot, axes=True) == neutral:
                return
        output.center_on_connect()
        sleep(.08)
    wait_for(slot, neutral)


def self_test():
    # Camera-independent fixtures from the user's wheel and shutter recordings.
    config = settings()
    decoder = Decoder(config)
    decoder.property(0x5007, bytes.fromhex("2003"))
    decoder.property(0xD100, bytes.fromhex("14000100"))
    cases = [
        (decoder.property(0x5007, bytes.fromhex("c602")), (1, 0, 0)),
        (decoder.property(0x5007, bytes.fromhex("2003")), (2, 0, 0)),
        (decoder.property(0xD100, bytes.fromhex("0f000100")), (4, 0, 0)),
        (decoder.property(0xD100, bytes.fromhex("14000100")), (8, 0, 0)),
        (decoder.event(0x400D, (0,)), (0, 0, 255)),
    ]
    neutral = (0, 0, 0)
    before = slots()
    print("XInput before", before, flush=True)
    with Pulses(config) as output:
        slot = new_slot(before)
        print("XInput slot", slot, flush=True)
        ensure_centered(slot, output)
        for item, expected in cases:
            if not item:
                raise RuntimeError("校准配置缺失")
            output.push(item)
            start = wait_for(slot, expected)
            end = wait_for(slot, neutral)
            print(item.name, expected, "-> neutral", round(1000 * (end-start), 1), "ms", flush=True)
            sleep(.05)
    end = perf_counter() + 3
    while read(slot) is not None and perf_counter() < end:
        sleep(.05)
    if read(slot) is not None:
        raise RuntimeError("虚拟手柄仍在线，未验证退出卸载")
    print("XINPUT_OK 5/5, released and disconnected")


if __name__ == "__main__":
    self_test()
