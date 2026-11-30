"""The input thread (the app's mode): hook, raw input, timers and resends on a thread of their own, so a busy
tray thread (menu, Settings, a box, a stuck call) never holds up clicks. Hook / raw input / tray icon stubbed."""
import ctypes
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402
from src.swapper import LEFT, RIGHT  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"
MAIN = threading.get_ident()


def tid():
    return n.kernel32.GetCurrentThreadId()


class InputThreadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hooked, self.raw_targets, self.sent, self.unhooked = [], [], [], []
        real_quit = n.user32.PostQuitMessage
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda *a: self.hooked.append(tid()) or 4242),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: self.unhooked.append(tid()) or 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", self.register),
            mock.patch.object(n.user32, "SendInput", self.send_input),
            mock.patch.object(startup, "refresh", lambda: None),
            # (the tray thread's quit message would end the test runner's own loop: only the input thread's)
            mock.patch.object(n.user32, "PostQuitMessage",
                              lambda code: None if threading.get_ident() == MAIN else real_quit(code)),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        settings.save({A}, False)
        settings.forget()
        self.app = tray.TrayApp(input_thread=True)
        self.app.ids.update({11: A, 22: B})

    def tearDown(self):
        if self.app.hwnd:
            n.user32.DestroyWindow(self.app.hwnd)
        n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        n.user32.UnregisterClassW(tray.CLASS, self.app.hinst)
        n.user32.UnregisterClassW(tray.ICLASS, self.app.hinst)
        for p in reversed(self.patches):
            p.stop()
        settings.forget()
        self.tmp.cleanup()

    def register(self, rid, count, size):
        self.raw_targets.append((rid._obj.dwFlags, rid._obj.hwndTarget, tid()))
        return 1

    def send_input(self, count, arr, size):
        self.sent += [(arr[i].mi.dwFlags, tid()) for i in range(count)]
        return count

    def hook(self, wparam):   # (Windows calls the hook on the thread that installed it: the input thread)
        ll = (ctypes.c_uint32 * 6)()
        with mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0):
            return self.app._in(self.app._on_hook, 0, wparam, ctypes.addressof(ll))

    def test_hook_and_raw_input_belong_to_the_input_thread(self):
        app = self.app
        self.assertNotEqual(app._ithread, tid())
        self.assertNotEqual(app.ihwnd, app.hwnd)
        self.assertEqual(self.hooked, [app._ithread])
        self.assertEqual(self.raw_targets, [(n.RIDEV_INPUTSINK | n.RIDEV_DEVNOTIFY, app.ihwnd, app._ithread)])

    def test_tray_changes_run_on_the_input_thread(self):
        app = self.app
        self.assertFalse(app._toggle_mouse(A))                 # (A unticked from the tray thread: idle)
        self.assertEqual(self.unhooked, [app._ithread])
        self.assertTrue(app._toggle_mouse(B))
        self.assertEqual(self.hooked, [app._ithread] * 2)
        app._command(tray.ID_PAUSE, [])
        self.assertTrue(app.swapper.paused)
        self.assertEqual(self.unhooked, [app._ithread] * 2)
        settings.forget()
        self.assertEqual((settings.get("Inverted"), settings.get("Paused")), ([B], True))   # (saved)

    def test_a_blocked_tray_thread_never_holds_a_click(self):
        app = self.app
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 1)      # held: its raw input never comes...
        time.sleep(0.6)                                         # ...and this (tray) thread handles no message
        self.assertEqual(self.sent, [(n.MOUSEEVENTF_LEFTDOWN, app._ithread)])   # the input thread's timer did
        self.assertEqual(app.swapper.pending, [])

    def test_raw_input_resolves_on_the_input_thread(self):
        app = self.app
        self.assertEqual(self.hook(n.WM_LBUTTONDOWN), 1)

        def raw():
            app.swapper.moved(B)
            return app.swapper.raw(A, LEFT, True, tray.now_ms())
        self.assertEqual(app._in(raw), [(RIGHT, True)])        # A is swapped

    def test_errors_come_back_to_the_tray_thread(self):
        def boom():
            raise ValueError("input side")
        with self.assertRaises(ValueError):
            self.app._in(boom)
        self.assertIsNone(self.app.error)

    def test_exit_lets_held_buttons_go_and_ends_the_thread(self):
        app = self.app
        app._in(lambda: app.swapper.held.append([A, LEFT, RIGHT, A]))   # a swapped button held down
        n.user32.DestroyWindow(app.hwnd)
        self.assertTrue(app._idone.acquire(timeout=2))          # the input thread ended
        app._idone.release()
        self.assertEqual(self.sent, [(n.MOUSEEVENTF_RIGHTUP, app._ithread)])
        self.assertEqual(self.unhooked, [app._ithread])
        app.hwnd = None

    @unittest.skipUnless(sys.maxsize > 2 ** 32 and "AMD64" in sys.version, "x64 machine code")
    def test_machine_code_input_on_the_input_window(self):
        app = self.app
        u = ctypes.WinDLL("user32")
        u.GetWindowLongPtrW.restype = ctypes.c_void_p
        u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        tray_proc = u.GetWindowLongPtrW(app.hwnd, n.GWLP_WNDPROC)
        self.assertTrue(app.set_fast_now(True))
        stub = ctypes.cast(app._fast[1], ctypes.c_void_p).value
        self.assertEqual(u.GetWindowLongPtrW(app.ihwnd, n.GWLP_WNDPROC), stub)     # the input window's proc
        self.assertEqual(u.GetWindowLongPtrW(app.hwnd, n.GWLP_WNDPROC), tray_proc)  # the tray's untouched
        self.assertEqual(self.hooked, [app._ithread] * 2)                          # re-hooked there
        self.assertFalse(app.set_fast_now(False))
        self.assertNotEqual(u.GetWindowLongPtrW(app.ihwnd, n.GWLP_WNDPROC), stub)

    def test_main_runs_the_threaded_app(self):
        import ast
        import inspect
        import textwrap
        tree = ast.parse(textwrap.dedent(inspect.getsource(tray.main)))
        calls = [c for c in ast.walk(tree) if isinstance(c, ast.Call) and ast.unparse(c.func) == "TrayApp"]
        self.assertEqual([(k.arg, ast.unparse(k.value)) for c in calls for k in c.keywords], [("input_thread", "True")])


if __name__ == "__main__":
    unittest.main()
