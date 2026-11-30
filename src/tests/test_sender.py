"""The Sender: SendInput on its own thread (the hook's thread never waits in SendInput), events in order,
drained at exit; the hook hands its events straight to it; main runs the app with one."""
import ast
import ctypes
import inspect
import os
import sys
import tempfile
import textwrap
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"


class Recorder:
    # SendInput stub: (thread, dwFlags, mouseData) per event; optionally blocks until `go` is set
    def __init__(self, block=False):
        self.sent, self.go, self.entered = [], threading.Event(), threading.Event()
        if not block:
            self.go.set()

    def __call__(self, count, arr, size):
        self.entered.set()
        self.go.wait(5)
        self.sent += [(threading.get_ident(), arr[i].mi.dwFlags, arr[i].mi.mouseData) for i in range(count)]
        return count

    def flags(self):
        return [f for _, f, _ in self.sent]


class SenderTest(unittest.TestCase):
    def test_in_order_on_its_own_thread(self):
        rec = Recorder()
        s = tray.Sender()
        with mock.patch.object(n.user32, "SendInput", rec):
            s.put([(tray.LEFT, True)])
            s.put([(tray.LEFT, False), (tray.RIGHT, True)])
            s.put([(tray.RIGHT, False)])
            s.close()
        self.assertEqual(rec.flags(), [n.MOUSEEVENTF_LEFTDOWN, n.MOUSEEVENTF_LEFTUP,
                                       n.MOUSEEVENTF_RIGHTDOWN, n.MOUSEEVENTF_RIGHTUP])
        self.assertNotIn(threading.get_ident(), {t for t, _, _ in rec.sent})

    def test_put_never_waits_for_sendinput(self):
        rec = Recorder(block=True)
        s = tray.Sender()
        with mock.patch.object(n.user32, "SendInput", rec):
            s.put([(tray.LEFT, True)])
            self.assertTrue(rec.entered.wait(5))     # SendInput running (and stuck) on the sender thread...
            s.put([(tray.LEFT, False)])               # ...and put still returns at once
            self.assertEqual(rec.sent, [])
            rec.go.set()
            s.close()
        self.assertEqual(rec.flags(), [n.MOUSEEVENTF_LEFTDOWN, n.MOUSEEVENTF_LEFTUP])

    def test_close_sends_what_is_queued(self):
        rec = Recorder(block=True)
        s = tray.Sender()
        with mock.patch.object(n.user32, "SendInput", rec):
            s.put([(tray.RIGHT, True)])
            rec.entered.wait(5)
            for _ in range(5):
                s.put([(tray.WHEEL, -120)])
            threading.Timer(0.1, rec.go.set).start()
            s.close()
        self.assertEqual(rec.flags(), [n.MOUSEEVENTF_RIGHTDOWN] + [n.MOUSEEVENTF_WHEEL] * 5)

    def test_after_close_sent_at_once(self):
        rec = Recorder()
        s = tray.Sender()
        s.close()
        with mock.patch.object(n.user32, "SendInput", rec):
            s.put([(tray.LEFT, False)])
        self.assertEqual(rec.sent, [(threading.get_ident(), n.MOUSEEVENTF_LEFTUP, 0)])

    def test_nothing_to_send_starts_nothing(self):
        s = tray.Sender()
        s.put([])
        self.assertIsNone(s._done)
        s.close()

    def test_a_failing_send_does_not_stop_it(self):
        rec, calls = Recorder(), []

        def flaky(count, arr, size):
            calls.append(count)
            if len(calls) == 1:
                raise OSError("failed")
            return rec(count, arr, size)
        s = tray.Sender()
        with mock.patch.object(n.user32, "SendInput", flaky):
            s.put([(tray.LEFT, True)])
            while not calls:
                threading.Event().wait(0.01)
            s.put([(tray.LEFT, False)])
            s.close()
        self.assertEqual(rec.flags(), [n.MOUSEEVENTF_LEFTUP])

    def test_main_runs_the_app_with_a_sender(self):
        tree = ast.parse(textwrap.dedent(inspect.getsource(tray.main)))
        calls = [ast.unparse(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)]
        self.assertLess(calls.index("Sender"), calls.index("TrayApp"), "the hook is made with the sender")
        closes = [ast.unparse(c.func) for t in ast.walk(tree) if isinstance(t, ast.Try)
                  for s in t.finalbody for c in ast.walk(s) if isinstance(c, ast.Call)]
        self.assertIn("sender.close", closes, "drained whatever happens (held buttons let go)")


class HookToSenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rec = Recorder(block=True)
        self.sender = tray.Sender()
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda *a: 4242),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", lambda *a: 1),
            mock.patch.object(n.user32, "SendInput", self.rec),
            mock.patch.object(startup, "refresh", lambda: None),
            mock.patch.object(tray, "sender", self.sender),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        settings.save({A, B}, False)
        settings.set("ScrollInverted", {B})
        settings.forget()
        self.app = tray.TrayApp()
        self.app.ids.update({11: A, 22: B})

    def tearDown(self):
        self.rec.go.set()
        with mock.patch.object(n.user32, "PostQuitMessage", lambda code: None):
            n.user32.DestroyWindow(self.app.hwnd)
        self.sender.close()
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        for p in reversed(self.patches):
            p.stop()
        settings.forget()
        self.tmp.cleanup()

    def hook(self, wparam, delta=0):
        ll = (ctypes.c_uint32 * 6)()   # MSLLHOOKSTRUCT: pt, mouseData, flags, time, dwExtraInfo
        ll[2] = (delta & 0xFFFF) << 16
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            return self.app._on_hook(0, wparam, ctypes.addressof(ll))

    def test_reversed_wheel_sent_by_the_sender_not_the_hook(self):
        self.app.swapper.moved(B)
        self.assertEqual(self.hook(n.WM_MOUSEWHEEL, 120), 1)
        self.assertTrue(self.rec.entered.wait(5))   # SendInput already running, without WM_SEND...
        self.assertEqual(self.hook(n.WM_MOUSEWHEEL, 120), 1)   # ...and the hook still answers meanwhile
        self.assertEqual(self.app.outbox, [])
        self.rec.go.set()
        self.sender.close()
        self.assertEqual([(f, d) for _, f, d in self.rec.sent], [(n.MOUSEEVENTF_WHEEL, (-120) & 0xFFFFFFFF)] * 2)
        self.assertNotIn(threading.get_ident(), {t for t, _, _ in self.rec.sent})

    def test_unswapped_click_passes_untouched(self):
        self.app.swapper.inverted = {A}
        self.app.swapper.raw(B, tray.LEFT, True, tray.now_ms())
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 0)            # (CallNextHookEx: let through)
        self.app.swapper.raw(B, tray.LEFT, False, tray.now_ms())
        self.assertEqual(self.hook(n.WM_LBUTTONUP), 0)
        self.rec.go.set()
        self.sender.close()
        self.assertEqual(self.rec.sent, [])                          # no copy sent
        self.assertIsNone(self.app.error)                            # (let through on purpose, not by a failure)

    def test_no_pass_while_ours_are_still_going_out(self):
        self.app.swapper.inverted = {A}
        self.app.swapper.raw(A, tray.LEFT, True, tray.now_ms())
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 1)             # A swapped: RIGHT down queued...
        self.assertTrue(self.rec.entered.wait(5))                    # ...and stuck in SendInput
        self.app.swapper.raw(B, tray.RIGHT, True, tray.now_ms())
        self.assertEqual(self.hook(n.WM_RBUTTONDOWN), 1)             # so B's click can't overtake it: a copy
        self.rec.go.set()
        self.sender.close()
        self.assertEqual([f for _, f, _ in self.rec.sent], [n.MOUSEEVENTF_RIGHTDOWN, n.MOUSEEVENTF_RIGHTDOWN])
        self.assertEqual(self.sender.count, 0)

    def test_clicks_in_order_through_the_sender(self):
        self.app.swapper.moved(B)
        self.app.swapper.raw(B, tray.LEFT, True, tray.now_ms())    # raw first: the hook resolves it at once
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 1)
        self.app.swapper.raw(B, tray.LEFT, False, tray.now_ms())
        self.assertEqual(self.hook(n.WM_LBUTTONUP), 1)
        self.rec.go.set()
        self.sender.close()
        self.assertEqual([f for _, f, _ in self.rec.sent], [n.MOUSEEVENTF_RIGHTDOWN, n.MOUSEEVENTF_RIGHTUP])


if __name__ == "__main__":
    unittest.main()
