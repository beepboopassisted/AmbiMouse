"""Machine-code Input's message loop (native.message_loop): every branch with ctypes stubs for GetMessageW /
DispatchMessageW, its unwind data, freeing, the failure paths, and the input thread switching loops."""
import ctypes
import os
import sys
import tempfile
import threading
import unittest
from ctypes import wintypes as w
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings, startup, tray  # noqa: E402

X64 = sys.maxsize > 2 ** 32 and "AMD64" in sys.version
SWITCH = 0x8008
GETPROC = ctypes.WINFUNCTYPE(w.BOOL, ctypes.c_void_p, w.HWND, w.UINT, w.UINT)
DISPPROC = ctypes.WINFUNCTYPE(n.LRESULT, ctypes.c_void_p)


class RUNTIME_FUNCTION(ctypes.Structure):
    _fields_ = [("BeginAddress", w.DWORD), ("EndAddress", w.DWORD), ("UnwindData", w.DWORD)]


@unittest.skipUnless(X64, "x64 machine code")
class MessageLoopTest(unittest.TestCase):
    def build(self, script):
        # script: (GetMessageW result, message) per call; returns (loop, mem, calls, dispatched)
        calls, dispatched, steps = [], [], list(script)

        def get(pmsg, hwnd, lo, hi):
            result, message = steps.pop(0)
            calls.append((pmsg, hwnd, lo, hi))
            ctypes.c_uint.from_address(pmsg + 8).value = message
            return result

        def dispatch(pmsg):
            dispatched.append((pmsg, ctypes.c_uint.from_address(pmsg + 8).value))
            return 0
        self.keep = GETPROC(get), DISPPROC(dispatch)
        loop, mem = n.message_loop(SWITCH, *self.keep)
        self.addCleanup(n.free_loop, mem)
        return loop, mem, calls, dispatched

    def test_dispatches_until_the_switch_message(self):
        loop, _, calls, dispatched = self.build([(1, 0x100), (1, 0x200), (1, SWITCH)])
        msg = w.MSG()
        self.assertEqual(loop(ctypes.addressof(msg)), 1)                    # switch: 1, not dispatched
        a = ctypes.addressof(msg)
        self.assertEqual(calls, [(a, None, 0, 0)] * 3)                         # GetMessageW(&MSG, NULL, 0, 0)
        self.assertEqual(dispatched, [(a, 0x100), (a, 0x200)])

    def test_quit_and_error_end_it(self):
        loop, _, _, dispatched = self.build([(1, 0x100), (0, 0x12)])
        msg = w.MSG()
        self.assertEqual(loop(ctypes.addressof(msg)), 0)                    # WM_QUIT
        self.assertEqual([m for _, m in dispatched], [0x100])
        loop, _, _, dispatched = self.build([(-1, 0)])
        self.assertEqual(loop(ctypes.addressof(msg)), -1)                   # GetMessageW failed
        self.assertEqual(dispatched, [])

    def test_unwind_data_registered_and_freed(self):
        k = ctypes.WinDLL("kernel32")
        k.RtlLookupFunctionEntry.restype = ctypes.POINTER(RUNTIME_FUNCTION)
        k.RtlLookupFunctionEntry.argtypes = [ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64), ctypes.c_void_p]
        _, mem = n.message_loop(SWITCH)
        base = ctypes.c_uint64()
        rf = k.RtlLookupFunctionEntry(mem + 40, ctypes.byref(base), None)
        self.assertEqual((base.value, rf.contents.BeginAddress, rf.contents.EndAddress, rf.contents.UnwindData),
                         (mem, 0, 74, 76))
        self.assertEqual(ctypes.string_at(mem + 76, 8).hex(), "0105020005320130")   # push rbx; sub rsp,0x20
        n.free_loop(mem)
        self.assertFalse(k.RtlLookupFunctionEntry(mem + 40, ctypes.byref(base), None))

    def test_failures_leave_nothing(self):
        k, freed = n.kernel32, []
        with mock.patch.object(k, "VirtualAlloc", lambda *a: None):
            self.assertIsNone(n.message_loop(SWITCH))
        for name in ("VirtualProtect", "RtlAddFunctionTable"):
            real_free = k.VirtualFree
            with mock.patch.object(k, name, lambda *a: 0), \
                    mock.patch.object(k, "VirtualFree", lambda m, s, t: freed.append((s, t)) or real_free(m, s, t)):
                self.assertIsNone(n.message_loop(SWITCH), name)
        self.assertEqual(freed, [(0, 0x8000)] * 2)                            # MEM_RELEASE once each

    def test_not_x64(self):
        with mock.patch.object(n, "_x64", lambda: False):
            self.assertIsNone(n.message_loop(SWITCH))


MAIN = threading.get_ident()
PY_LOOP = "if get(ref, None, 0, 0) <= 0:"   # (a sent message arrives inside GetMessageW)


@unittest.skipUnless(X64, "x64 machine code")
class InputLoopSwitchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        real_quit = n.user32.PostQuitMessage
        self.patches = [
            mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name}),
            mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1),
            mock.patch.object(n.user32, "SetWindowsHookExW", lambda *a: 4242),
            mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: 1),
            mock.patch.object(n.user32, "RegisterRawInputDevices", lambda *a: 1),
            mock.patch.object(startup, "refresh", lambda: None),
            mock.patch.object(n.user32, "PostQuitMessage",
                              lambda code: None if threading.get_ident() == MAIN else real_quit(code)),
        ]
        for p in self.patches:
            p.start()
        settings.forget()
        self.app = tray.TrayApp(input_thread=True)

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

    def running_loop(self):
        # which loop the input thread is in: the line of _input_main below this call (run through WM_CALL)
        def where():
            f = sys._getframe()
            while f is not None and f.f_code.co_name != "_input_main":
                f = f.f_back
            import linecache
            return linecache.getline(f.f_code.co_filename, f.f_lineno).strip()
        return self.app._in(where)

    def test_python_loop_while_off(self):
        self.assertIsNone(self.app._loop)
        self.assertEqual(self.running_loop(), PY_LOOP)

    def test_switched_both_ways(self):
        app = self.app
        self.assertTrue(app.set_fast_now(True))
        self.assertIsNotNone(app._loop)
        self.assertEqual(self.running_loop(), "running = loop(addr) == 1")    # (the native loop called it)
        self.assertFalse(app.set_fast_now(False))
        self.assertIsNone(app._loop)
        self.assertEqual(self.running_loop(), PY_LOOP)
        mem = app._loop_mem
        self.assertTrue(app.set_fast_now(True))
        self.assertEqual(app._loop_mem, mem)                                   # (built once)
        self.assertEqual(self.running_loop(), "running = loop(addr) == 1")

    def test_freed_when_the_thread_ends(self):
        app = self.app
        app.set_fast_now(True)
        mem, freed = app._loop_mem, []
        with mock.patch.object(n, "free_loop", freed.append):
            n.user32.DestroyWindow(app.hwnd)
            self.assertTrue(app._idone.acquire(timeout=2))
            app._idone.release()
        app.hwnd = None
        self.assertEqual(freed, [mem])

    def test_loop_failure_keeps_the_stubs_and_the_python_loop(self):
        app, built = self.app, []
        with mock.patch.object(n, "message_loop", lambda m: built.append(m)):
            self.assertTrue(app.set_fast_now(True))        # (the stubs still took: the option stays on)
            self.assertIsNone(app._loop)
            self.assertFalse(app.set_fast_now(False))
            self.assertTrue(app.set_fast_now(True))
        self.assertEqual(built, [tray.WM_LOOP])             # never retried
        self.assertEqual(self.running_loop(), PY_LOOP)


if __name__ == "__main__":
    unittest.main()
