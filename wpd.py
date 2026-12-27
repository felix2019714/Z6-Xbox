"""Minimal Windows WPD bindings. Slots and keys from PortableDevice{Api,Types}.h,
PortableDevice.h and WpdMtpExtensions.h (Windows SDK 10.0.26100).
"""
import ctypes as c
from contextlib import contextmanager
from uuid import UUID

P, U, W, HR = c.c_void_p, c.c_uint32, c.c_wchar_p, c.c_int32
ref = c.byref
ole = c.WinDLL("ole32")
ole.CoInitializeEx.argtypes = [P, U]
ole.CoCreateInstance.argtypes = [P, P, U, P, P]
ole.CoTaskMemFree.argtypes = [P]
ole.CoTaskMemFree.restype = ole.CoUninitialize.restype = None
ole.PropVariantClear.argtypes = [P]


class GUID(c.Structure):
    _fields_ = [("data", U * 4)]


def guid(s):
    return GUID.from_buffer_copy(UUID(s).bytes_le)


class Key(c.Structure):
    _fields_ = [("category", GUID), ("pid", U)]


class Variant(c.Structure):
    # PROPVARIANT payload starts at offset 8. Only VT_UI4 inputs are generated.
    _fields_ = [("vt", c.c_uint16), ("reserved", c.c_uint16 * 3),
                ("value", U), ("padding", U * (3 if c.sizeof(P) == 8 else 1))]


MANAGER = ("0af10cec-2ecd-4b92-9581-34f6ae0637f3", "a1567595-4c2f-4574-a6fa-ecef917b9a40")
DEVICE = ("f7c0039a-4762-488a-b4b3-760ef9a1ba9b", "625e2df8-6392-4cf0-9ad1-3cfa5f17775c")
VALUES = ("0c15d503-d017-47ce-9016-7b3f978721cc", "6848f6f2-3155-4f86-b6f5-263eeeab3143")
KEYS = ("de2d022d-2480-43be-97f0-d1fa2cf98f4f", "dada2357-e0ad-492e-98db-dd61c53ba353")
PARAMS = ("08a99e2f-6d6d-4b80-af5a-baf2bcbe4cb9", "89b2e422-4f1b-4316-bcef-a44afea83eb3")
CLIENT = guid("204d9f0c-2292-4080-9f42-40664e70f859")
MODEL = Key(guid("26d4979a-e643-4626-9e2b-736dc0c92fdc"), 8)
COMMON = guid("f0422a9c-5dc8-4440-b5bd-5df28835658a")
MTP = guid("4d545058-1a2e-4106-a357-771e0819fc56")


def check(hr, where):
    if hr < 0:
        raise OSError(f"{where}: HRESULT 0x{hr & 0xffffffff:08X}")


@contextmanager
def apartment():
    check(ole.CoInitializeEx(None, 0), "CoInitializeEx")
    try:
        yield
    finally:
        ole.CoUninitialize()


class Com:
    """Own exactly one interface reference. Calls are on the creating thread."""
    def __init__(self, kind=None):
        self.ptr = P()
        if kind:
            cls, iid = map(guid, kind)
            check(ole.CoCreateInstance(ref(cls), None, 1, ref(iid), ref(self.ptr)),
                  f"CoCreateInstance {kind[0]}")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.ptr:
            self.call(2, ())  # IUnknown::Release
            self.ptr = P()

    def call(self, slot, types, *args):
        if not self.ptr:
            raise OSError(f"WPD null interface, slot {slot}")
        table = c.cast(self.ptr, c.POINTER(c.POINTER(P))).contents
        method = c.WINFUNCTYPE(HR, P, *types)(table[slot])
        hr = method(self.ptr, *args)
        if slot != 2:
            check(hr, f"WPD slot {slot}")

    def put(self, key, value):
        if isinstance(value, str):
            self.call(7, (P, W), ref(key), value)
        else:
            self.call(9, (P, U), ref(key), value)

    def string(self, key):
        buf = P()
        self.call(8, (P, P), ref(key), ref(buf))
        try:
            return c.wstring_at(buf) if buf else ""
        finally:
            ole.CoTaskMemFree(buf)

    def number(self, pid, wide=False):
        value = c.c_uint64() if wide else U()
        self.call(14 if wide else 10, (P, P), ref(Key(MTP, pid)), ref(value))
        return value.value

    def buffer(self, count):
        buf, size = P(), U()
        self.call(30, (P, P, P), ref(Key(MTP, 1012)), ref(buf), ref(size))
        try:
            if count > size.value or (count and not buf):
                raise OSError("WPD returned a short buffer")
            return c.string_at(buf, count) if count else b""
        finally:
            ole.CoTaskMemFree(buf)

    def set_params(self, params):
        with Com(PARAMS) as items:
            for value in params:
                item = Variant(vt=19, value=value)
                items.call(5, (P,), ref(item))
            self.call(33, (P, P), ref(Key(MTP, 1002)), items.ptr)

    def collection(self, pid):
        with Com() as items:
            self.call(34, (P, P), ref(Key(MTP, pid)), ref(items.ptr))
            count = U()
            items.call(3, (P,), ref(count))
            result = set()
            for i in range(count.value):
                item = Variant()
                items.call(4, (U, P), i, ref(item))
                try:
                    if item.vt not in (18, 19):
                        raise OSError(f"Unexpected VARTYPE {item.vt}")
                    result.add(item.value & (65535 if item.vt == 18 else 0xffffffff))
                finally:
                    ole.PropVariantClear(ref(item))
            return result


def devices():
    with Com(MANAGER) as manager:
        count = U()
        manager.call(3, (P, P), None, ref(count))
        if not count.value:
            return []
        ids = (P * count.value)()
        try:
            manager.call(3, (P, P), ids, ref(count))
            return [c.wstring_at(p) for p in ids if p]
        finally:
            for p in ids:
                ole.CoTaskMemFree(p)


def model(device):
    with Com() as content, Com() as props, Com(KEYS) as keys, Com() as values:
        device.call(5, (P,), ref(content.ptr))
        content.call(4, (P,), ref(props.ptr))
        keys.call(5, (P,), ref(MODEL))
        props.call(5, (W, P, P), "DEVICE", keys.ptr, ref(values.ptr))
        return values.string(MODEL)


@contextmanager
def camera():
    with apartment():
        ids = [s for s in devices() if "vid_04b0&pid_0443" in s.lower()]
        if len(ids) != 1:
            raise OSError(f"WPD 找到 {len(ids)} 台初代 Z6 (04B0:0443)，请仅连接一台并开机，确认系统识别为便携设备。")
        with Com(DEVICE) as dev, Com(VALUES) as client:
            client.put(Key(CLIENT, 2), "Z6 Input Probe")
            for key, val in [(3, 1), (4, 0), (5, 0)]:
                client.put(Key(CLIENT, key), val)
            dev.call(3, (W, P), ids[0], client.ptr)  # Open, WPD manages the PTP session
            try:
                name = model(dev)
                if not name.strip():
                    raise OSError("WPD_DEVICE_MODEL 为空")
                yield name, Reader(dev)
            finally:
                dev.call(8, ())  # Close


class Reader:
    def __init__(self, device):
        self.device = device

    @contextmanager
    def _command(self, cmd, *, token=None, size=None, operation=None):
        with Com(VALUES) as request, Com() as reply:
            request.call(27, (P, P), ref(Key(COMMON, 1001)), ref(MTP))
            request.put(Key(COMMON, 1002), cmd)
            if operation is not None:
                opcode, params = operation
                request.put(Key(MTP, 1001), opcode)
                request.set_params(params)
            if token is not None:
                request.put(Key(MTP, 1006), token)
            if size is not None:
                request.put(Key(MTP, 1008), size)
                request.call(29, (P, P, U), ref(Key(MTP, 1012)), c.create_string_buffer(size), size)
            self.device.call(4, (U, P, P), 0, request.ptr, ref(reply.ptr))
            result = HR()
            reply.call(20, (P, P), ref(Key(COMMON, 1003)), ref(result))
            check(result.value, f"WPD MTP command {cmd}")
            yield reply

    def supported(self):
        with self._command(11) as reply:
            return reply.collection(1005)

    def live_view(self, *, enable):
        """The only allowed non-read operations. No parameters or data payload."""
        if type(enable) is not bool:
            raise ValueError("Expected a boolean Live View switch")
        opcode = 0x9201 if enable else 0x9202
        with self._command(12, operation=(opcode, ())) as reply:
            rc = reply.number(1003)
            if rc != 0x2001:
                raise OSError(f"PTP 0x{opcode:04X} response 0x{rc:04X}")

    def read(self, opcode, *params):
        # No arbitrary pass-through, write data phase, control mode or capture.
        if not ((opcode in (0x90C7, 0x941C, 0x9203) and not params) or
                (opcode == 0x1015 and len(params) == 1 and 0 <= params[0] <= 0xffff)):
            raise ValueError("Only approved data-in operations are available")
        with self._command(13, operation=(opcode, params)) as start:
            token = start.string(Key(MTP, 1006))
            try:
                total = start.number(1007, wide=True)
                chunk = min(start.number(1013) or 65536, 1024 * 1024)
                data = self._receive(token, total, chunk)
            finally:
                with self._command(17, token=token) as end:
                    rc = end.number(1003)
                    if rc != 0x2001:
                        raise OSError(f"PTP 0x{opcode:04X} response 0x{rc:04X}")
            return data

    def _receive(self, token, total, chunk):
        data = bytearray()
        unknown = total in (0xffffffff, 0xffffffffffffffff)
        while unknown or len(data) < total:
            size = chunk if unknown else min(chunk, total - len(data))
            if len(data) + size > 16 * 1024 * 1024:
                raise OSError("WPD data exceeds 16 MiB")
            with self._command(15, token=token, size=size) as reply:
                n = reply.number(1009)
                if n > size or (not n and not unknown):
                    raise OSError(f"Invalid WPD read size {n}/{size}")
                if n:
                    data.extend(reply.buffer(n))
                if unknown and n < size:
                    break
        return bytes(data)
