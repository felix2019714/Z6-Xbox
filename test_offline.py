"""No camera, driver or vgamepad required. No USB requests."""
from contextlib import contextmanager, redirect_stdout
from io import StringIO
import json
from queue import Queue
from struct import pack
import sys
import time
import unittest
from unittest.mock import patch

from signals import GET, EX, VALUE, PROP, COMPLETE, OBJECT, Decoder, Input, unpack_events
from probe import run, Log, settings
from report import summarize
from output_pad import Pulses, Xbox
from focus import Field, candidates, header_only, stick_delta
from shutter import ShutterLog, report as shutter_report
from buttons import ACTIONS, STEPS as BODY_STEPS, ButtonLog
from signals import KEYS

if sys.platform == "win32":
    import wpd


def calibrated():
    s = settings()
    s.update(front={"property":"0x5007","left_when":"inc"},
             rear={"property":"0xD100","left_when":"dec"},
             shutter="0x400D", verified={}, pulse_ms=100, debounce_ms=25)
    return s


class Signals(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(unpack_events(GET, b"\0\0"), [])
        raw = pack("<HHIHI", 2, PROP, 0x5007, 0xffff, 0x1234abcd)
        self.assertEqual(unpack_events(GET, raw), [(PROP,(0x5007,)), (65535,(0x1234abcd,))])

    def test_extended(self):
        raw = pack("<IHHIIHH", 2, 0xffff, 2, 11, 22, COMPLETE, 0)
        self.assertEqual(unpack_events(EX, raw), [(65535,(11,22)), (COMPLETE,())])
        for i in range(len(raw)):
            with self.assertRaises(ValueError):
                unpack_events(EX, raw[:i])
        with self.assertRaises(ValueError):
            unpack_events(GET, b"\1\0\0")

    def test_calibration(self):
        d = Decoder(calibrated())
        self.assertIsNone(d.property(0x5007, pack("<H", 400)))
        self.assertEqual(d.property(0x5007, pack("<H", 450)).name, "front_left")
        self.assertEqual(d.property(0x5007, pack("<H", 400)).name, "front_right")
        self.assertIsNone(d.property(0x5007, pack("<H", 400)))
        d.property(0xD100, pack("<HH", 125, 1))
        self.assertEqual(d.property(0xD100, pack("<HH", 250, 1)).name, "rear_left")
        self.assertEqual(d.property(0xD100, pack("<HH", 60, 1)).name, "rear_right")
        self.assertIsNone(d.property(0xD100, b"\xff"*4))
        self.assertIsNone(d.property(0xD100, pack("<HH", 30, 1)))

    def test_no_implicit_keys(self):
        d = Decoder(calibrated())
        self.assertIsNone(d.event(0xffff, (1,)))
        self.assertIsNone(d.event(OBJECT, (10,)))
        self.assertEqual(d.event(COMPLETE, ()).name, "shutter")
        s = calibrated()
        s["verified"] = {"fn1":"0xFFFF/0x00000001", "fn2":"0xFFFF/0x00000002"}
        self.assertEqual(Decoder(s).event(65535, (2,)).name, "fn2")
        s["verified"]["fn2"] = s["verified"]["fn1"]
        with self.assertRaises(ValueError):
            Decoder(s)

    def test_full_probe(self):
        class Sim:
            tick = 0
            def supported(self):
                return {GET}
            def read(self, op, *args):
                if op == GET:
                    self.tick += 1
                    if self.tick == 1:
                        return b"\0\0"
                    if self.tick == 2:
                        return pack("<H", 4) + b"".join(pack("<HI", *e) for e in
                            [(PROP,0x5007), (0xffff,0xabba), (OBJECT,1), (COMPLETE,0)])
                    raise KeyboardInterrupt
                assert op == VALUE
                return pack("<H", self.tick*100) if args[0] == 0x5007 else bytes(4)
        file, items = StringIO(), []
        with redirect_stdout(StringIO()), self.assertRaises(KeyboardInterrupt):
            run(Sim(), calibrated(), Log(file), items.append)
        self.assertEqual([i.name for i in items], ["shutter","front_left"])
        rows = [json.loads(line) for line in file.getvalue().splitlines()]
        self.assertTrue(any(r.get("signature") == "0xFFFF/0x0000ABBA" for r in rows))
        self.assertTrue(all(isinstance(r["poll_ms"],float) for r in rows if r["kind"] == "event"))
        with redirect_stdout(StringIO()) as output:
            summarize(file.getvalue().splitlines())
        self.assertIn("f_number_inc", output.getvalue())

    def test_live_discards_stale_shutter_and_reads_calibrated_values_only(self):
        class Sim:
            tick = 0
            def supported(self):
                return {GET}
            def read(self, op, *args):
                if op == GET:
                    self.tick += 1
                    return pack("<HHIHI", 2, COMPLETE, 0, PROP, 0x5007)
                self_test.assertIn(args[0], (0x5007, 0xD100))
                return pack("<H", 400 + self.tick * 50) if args[0] == 0x5007 else bytes(4)
        self_test = self
        sim, items = Sim(), []
        with redirect_stdout(StringIO()):
            run(sim, calibrated(), Log(StringIO()), items.append,
                health=lambda: sim.tick < 2, live=True)
        self.assertEqual([i.name for i in items], ["shutter", "front_left"])

    def test_fallback(self):
        class NoEvents:
            def supported(self):
                return {EX, GET}
            def read(self, op, *args):
                raise OSError("disabled")
        file = StringIO()
        with patch("probe.time.sleep"), redirect_stdout(StringIO()), self.assertRaises(OSError):
            run(NoEvents(), calibrated(), Log(file), lambda item: None)
        self.assertEqual(file.getvalue().count('"kind": "fallback"'), 2)


class Body(unittest.TestCase):
    def setUp(self):
        self.log = ButtonLog(StringIO())
        self.log.finished.update(label for label, _ in BODY_STEPS)

    def hit(self, label, signature="0xFFFF/0x00000001"):
        self.log.label = label
        self.log("event", signature=signature, code=signature.split("/")[0])

    def test_coverage_and_empty(self):
        self.assertEqual(len(BODY_STEPS), 32)
        self.assertTrue(set(KEYS) <= ACTIONS.keys())
        self.assertIn("未记录", self.log.result("ok")[0])
        self.log.finished.remove("r1_delete")
        self.assertIn("未完成", self.log.result("delete")[0])

    def test_background_and_shared(self):
        for action in ("multi_up", "sub_up"):
            for n in (1, 2):
                self.hit(f"r{n}_{action}")
        self.assertIn("共用", self.log.result("multi_up")[0])
        self.assertIn("共用", self.log.result("sub_up")[0])
        for label in ("r1_idle", "r1_fn2", "r2_fn2"):
            self.hit(label, "0xFFFF")
        self.assertIn("共用", self.log.result("fn2")[0])

    def test_repeatability_and_noise(self):
        self.hit("r1_fn1")
        self.assertIn("不一致", self.log.result("fn1")[0])
        self.hit("r2_fn1")
        self.assertIn("独立候选", self.log.result("fn1")[0])
        self.hit("r1_fn1")
        self.assertIn("重复", self.log.result("fn1")[0])
        self.hit("r1_fn1", "0x400D")
        self.assertIn("干扰", self.log.result("fn1")[0])

    def test_connection_loss(self):
        with redirect_stdout(StringIO()), self.assertRaises(OSError):
            self.log("fallback", mode="properties")
        self.assertIn("异常", self.log.result("menu")[0])


class Shutter(unittest.TestCase):
    def session(self):
        log = ShutterLog(StringIO())
        log.finished = ["idle", "half", "full_1", "full_2"]
        log.events = [("full_1", "0x4002", ["0x00000001"]),
                      ("full_2", "0x4002", ["0x00000002"])]
        return log

    def test_object_only(self):
        self.assertEqual(self.session().source(), "0x4002")

    def test_duplicates_and_background(self):
        for label in ("idle", "half", "gap", "free", "full_1", "full_2"):
            log = self.session()
            log.events.append((label, "0x4002", ["0x00000003"]))
            self.assertIsNone(log.source())

    def test_incomplete_or_error(self):
        log = self.session()
        log.unreliable = True
        self.assertIsNone(log.source())
        log.unreliable = False
        log.events.pop()
        self.assertIsNone(log.source())
        log = self.session()
        log.finished.remove("half")
        self.assertIsNone(log.source())

    def test_one_pulse_per_capture(self):
        log = self.session()
        log.events.extend([("full_1","0x400D",[]), ("full_2","0x400D",[])])
        with redirect_stdout(StringIO()):
            shutter_report(log, settings())
        rows = [json.loads(line) for line in log.file.getvalue().splitlines()]
        self.assertEqual(rows[-1]["source"], "0x400D")
        self.assertEqual(rows[-1]["kind"], "RT_REPLAY_OK")
        self.assertEqual([r["value"] for r in rows if "value" in r], [255,0,255,0])


class Focus(unittest.TestCase):
    def test_z6_positions(self):
        from focus import FocusTracker
        def header(x, y):
            return bytes(12) + pack(">10H",6048,4024,6048,4024,3024,2012,285,308,x,y) + bytes(352)
        tracker = FocusTracker(header(3025,2012))
        for p, expected in [((2764,2012),(-32767,0)), ((3547,2012),(32767,0)),
                            ((3286,1728),(-32767,32767)), ((3286,2296),(0,-32767)),
                            ((3286,2012),(0,32767))]:
            motion = tracker.update(header(*p))
            self.assertEqual((motion.x,motion.y),expected)
        self.assertIsNone(tracker.update(header(3286,2012)))
        self.assertIsNone(tracker.update(header(0,0)))
        self.assertIsNone(tracker.update(header(200,2012)))
        self.assertEqual(tracker.update(header(5800,2012)).x,-32767)
        with self.assertRaises(ValueError):
            tracker.update(bytes(384))

    def test_wrap_edges(self):
        for start, end, expected in [
            ((0,3),(8,3),(-32767,0)), ((8,3),(0,3),(32767,0)),
            ((4,0),(4,6),(0,32767)), ((4,6),(4,0),(0,-32767)),
            ((3,2),(3,2),(0,0)), ((2,2),(3,2),(32767,0))]:
            self.assertEqual(stick_delta(start,end,periods=(9,7)), expected)
        self.assertEqual(stick_delta((0,0),(4,0),periods=(8,6)), (0,0))

    def test_read_only_focus(self):
        from focus_probe import capture, IMAGE, PROPS, STATUS
        coords = [(50,50),(40,50),(60,50),(50,40),(50,60),(50,50)]
        for online in (False, True):
            file = StringIO()
            log = Log(file)
            class Camera:
                index = 0
                def supported(self):
                    return {IMAGE}
                def read(self, op, *params):
                    if op == IMAGE:
                        if not online:
                            raise OSError("0xA00B")
                        return pack(">HH", *coords[self.index])+b"\xff\xd8\xffPRIVATE"
                    if op != VALUE or params[0] not in (*PROPS, STATUS, 0xD1B8):
                        raise AssertionError("unexpected camera operation")
                    return bytes([coords[self.index][0] if params[0]==PROPS[0] else 0])
            camera = Camera()
            it = iter(range(6))
            def ask(prompt):
                camera.index = next(it)
                return ""
            with redirect_stdout(StringIO()), patch("focus_probe.sleep"):
                capture(camera, log, ask)
            rows = [json.loads(line) for line in file.getvalue().splitlines()]
            self.assertEqual(rows[-1]["kind"], "complete")
            self.assertNotIn("PRIVATE", file.getvalue())
            self.assertEqual([r["props"] for r in rows if "props" in r], [["0xD08D"]])
            self.assertEqual(sum(bool(r.get("fields")) for r in rows), 2 if online else 0)

    def test_offline_candidates(self):
        def frame(x, y):
            return header_only(pack(">HH", x, y) + b"\xff\xd8\xff" + bytes(32))
        found = candidates(frame(50,50),frame(30,50),frame(70,50),frame(50,30),frame(50,70))
        self.assertIn(Field(0, ">H"), found["x"])
        self.assertIn(Field(2, ">H"), found["y"])
        with self.assertRaises(ValueError):
            header_only(b"")

    def test_delta(self):
        self.assertEqual(stick_delta((50,50),(30,40)), (-32767,32767))
        self.assertEqual(stick_delta((50,50),(50,50)), (0,0))
        self.assertEqual(stick_delta((50,50),None), (0,0))


class LiveView(unittest.TestCase):
    def setUp(self):
        from unittest.mock import Mock
        from liveview import IMAGE, STATUS
        self.active = False
        self.point = (500, 300)
        self.reader = Mock()
        self.reader.supported.return_value = {0x9201, 0x9202, IMAGE}

        def read(op, *args):
            if op == VALUE:
                self.assertEqual(args, (STATUS,))
                return bytes([self.active])
            self.assertEqual(op, IMAGE)
            self.assertTrue(self.active)
            return pack(">HH", *self.point) + b"\xff\xd8\xffPRIVATE"

        def switch(*, enable):
            self.active = enable

        self.reader.read.side_effect = read
        self.reader.live_view.side_effect = switch
        self.log = Log(StringIO())
        for target in ("liveview.sleep", "focus_live.sleep"):
            self.enterContext(patch(target))
        self.enterContext(redirect_stdout(StringIO()))

    def test_sample_and_restore(self):
        from focus_live import measure
        points = iter(((500,300),(490,300),(510,300),(500,290),(500,310),(500,300)))
        def wait(reader, deadline):
            self.point = next(points)
            return True
        measure(self.reader, self.log, wait)
        rows = [json.loads(line) for line in self.log.file.getvalue().splitlines()]
        self.assertFalse(self.active)
        self.assertTrue(rows[-1]["x"] and rows[-1]["y"])
        self.assertNotIn("PRIVATE", self.log.file.getvalue())
        self.assertIn("lv_restored", [r["kind"] for r in rows])

    def test_quit_and_interrupt(self):
        from focus_live import measure
        measure(self.reader, self.log, lambda *_: False)
        self.assertFalse(self.active)
        def interrupt(*args):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            measure(self.reader, self.log, interrupt)
        self.assertFalse(self.active)

    def test_existing_session_untouched(self):
        from liveview import session
        self.active = True
        with self.assertRaises(OSError), session(self.reader, self.log):
            self.fail("Unexpected takeover")
        self.reader.live_view.assert_not_called()

    def test_no_frames_cleanup(self):
        from liveview import session
        with patch("liveview.read_header", side_effect=OSError("no frame")):
            with self.assertRaises(OSError), session(self.reader, self.log):
                self.fail("Expected read error")
        self.assertFalse(self.active)


class Output(unittest.TestCase):
    def test_stick_and_trigger_release_independently(self):
        from signals import StickMotion
        reports = Queue()
        class Fake:
            def send(self, keys, stick=(0,0)):
                reports.put((keys,stick))
        get = lambda: reports.get(timeout=1)
        with Pulses(dict(calibrated(), stick_hold_ms=300), Fake) as worker:
            self.assertEqual(get(),(set(),(0,0)))
            worker.push(StickMotion(32767,0,"test"))
            self.assertEqual(get(),(set(),(32767,0)))
            worker.push(Input("shutter",""))
            self.assertEqual(get(),({"RT"},(32767,0)))
            self.assertEqual(get(),(set(),(32767,0)))
            self.assertEqual(get(),(set(),(0,0)))

    def test_worker(self):
        reports = Queue()
        class Fake:
            def send(self, keys):
                reports.put((time.monotonic(),keys))
        get = lambda: reports.get(timeout=1)
        with Pulses(calibrated(), Fake) as worker:
            self.assertEqual(get()[1],set())
            worker.push(Input("shutter",""))
            worker.push(Input("shutter",""))
            start, active = get()
            end, neutral = get()
            self.assertEqual(active, {"RT"})
            self.assertEqual(neutral, set())
            self.assertTrue(.08 <= end-start < .5)
            worker.push(Input("front_left",""))
            self.assertEqual(get()[1], {"DPAD_UP"})
            worker.push(Input("front_right",""))
            self.assertEqual(get()[1], {"DPAD_DOWN"})
            worker.push(Input("fn2",""))
            self.assertEqual(get()[1], {"LT","DPAD_DOWN"})
        self.assertEqual(get()[1], set())

    def test_adapter(self):
        from unittest.mock import Mock
        fake = Mock()
        with patch.dict(sys.modules, vgamepad=fake):
            pad = Xbox()
            pad.send({"RT", "GUIDE", "LT"})
            pad.device.right_trigger.assert_called_once_with(value=255)
            pad.device.left_trigger.assert_called_once_with(value=255)
            pad.device.press_button.assert_called_once_with(button=fake.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE)
            pad.device.update.assert_called_once()

    def test_bad_duration(self):
        with self.assertRaises(ValueError):
            Pulses(dict(calibrated(), pulse_ms=500))


@unittest.skipUnless(sys.platform == "win32", "Windows WPD")
class Windows(unittest.TestCase):
    def test_local_com(self):
        with wpd.apartment(), wpd.Com(wpd.VALUES) as v, wpd.Com(wpd.KEYS) as keys:
            keys.call(5, (wpd.P,), wpd.ref(wpd.MODEL))
            v.put(wpd.MODEL, "Z 6 test")
            self.assertEqual(v.string(wpd.MODEL),"Z 6 test")
            v.set_params([])
            self.assertEqual(v.collection(1002), set())
            v.set_params([0x5007, 0x500D])
            self.assertEqual(v.collection(1002), {0x5007, 0x500D})
            v.call(29, (wpd.P,wpd.P,wpd.U), wpd.ref(wpd.Key(wpd.MTP,1012)),
                   wpd.c.create_string_buffer(b"abc"),3)
            self.assertEqual(v.buffer(3),b"abc")

    def test_block_other_commands(self):
        for op, params in [(0x100E,()), (0x1016,(0x5007,)), (GET,(1,)), (VALUE,())]:
            with self.assertRaises(ValueError):
                wpd.Reader(None).read(op,*params)

    def test_transfer_cleanup(self):
        class Transfer(wpd.Reader):
            @contextmanager
            def _command(self, cmd, **kw):
                self.trace.append(cmd)
                yield self
            def string(self, key):
                return "test"
            def number(self, pid, **kw):
                return {1007:5, 1013:3, 1009:next(self.lengths) if pid==1009 else 0, 1003:0x2001}[pid]
            def buffer(self, count):
                return b"x"*count
        t = Transfer(None)
        t.trace, t.lengths = [], iter([3,2])
        self.assertEqual(t.read(GET), b"xxxxx")
        self.assertEqual(t.trace,[13,15,15,17])
        t.trace, t.lengths = [], iter([0])
        with self.assertRaises(OSError):
            t.read(GET)
        self.assertEqual(t.trace,[13,15,17])


if __name__ == "__main__":
    unittest.main()
