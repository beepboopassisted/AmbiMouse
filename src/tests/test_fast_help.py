"""The ? after Machine-code Input: placed right after the checkbox's text, in the Advanced box, and its box."""
import ctypes
import os
import sys
import tempfile
import unittest
from ctypes import wintypes as w
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import native as n  # noqa: E402
from src import settings  # noqa: E402


class FastHelpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name})
        self.env.start()
        settings.forget()
        from src import settings_window
        self.sw = settings_window

    def tearDown(self):
        self.sw.SettingsWindow.close_open()
        self.env.stop()
        settings.forget()
        self.tmp.cleanup()

    def rect(self, h):
        r = w.RECT()
        n.user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.RECT)]
        n.user32.GetWindowRect(h, ctypes.byref(r))
        return r

    def test_right_after_the_checkbox_and_explains(self):
        settings.set("ShowAdvanced", True)
        win = self.sw.SettingsWindow.show(0)
        fast, help_ = win.controls[self.sw.ID_FAST], win.controls[self.sw.ID_FAST_HELP]
        rf, rh = self.rect(fast), self.rect(help_)
        self.assertEqual(rh.left - rf.right, win.s(4))                # just after the (narrowed) checkbox
        self.assertEqual((rh.top, rh.bottom - rh.top), (rf.top, win.s(self.sw.HELP_W)))
        self.assertLess(rh.right, self.rect(win.hwnd).right)            # inside the dialog
        shown = []

        def box(p):
            p = p._obj
            shown.append((p.hwndOwner, p.lpszText, p.lpszCaption, p.dwStyle, p.lpszIcon, p.hInstance))
            return 1
        with mock.patch.object(n.user32, "MessageBoxIndirectW", box), \
                mock.patch.object(n.user32, "MessageBoxW", lambda *a: self.fail("a box with its sound")):
            n.user32.SendMessageW(win.hwnd, n.WM_COMMAND, self.sw.ID_FAST_HELP, 0)
        self.assertEqual(len(shown), 1)
        owner, text, title, style, icon, inst = shown[0]
        self.assertEqual((owner, title), (win.hwnd, "Machine-code Input"))
        # the system information icon as a user icon: no MB_ICON* bits, so Windows plays no sound
        self.assertEqual((style, icon, inst), (0x80, 32516, None))
        self.assertTrue(text.startswith("Handles mouse moves and normal scrolling entirely in a few hundred bytes "
                                        "of x64 machine code, without Python."))
        self.assertIn("about 40% less CPU", text)   # (measured: 238 -> 146 M cycles per 1000 moves)
        self.assertNotRegex(text, r"\bthen[.!?]", "no sentence ends with 'then' (user's rule)")
        self.assertFalse(settings.get("FastInput"))                     # (explaining changes nothing)

    def test_hidden_with_the_advanced_box(self):
        win = self.sw.SettingsWindow.show(0)
        n.user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        self.assertIn(self.sw.ID_FAST_HELP, self.sw.IN_BOX)
        self.assertFalse(n.user32.IsWindowVisible(win.controls[self.sw.ID_FAST_HELP]))

    def box_with_hook(self, no_transitions):
        # info_box with SetWindowsHookExW / MessageBoxIndirectW faked: the "box" activates itself (and a second
        # window) through the hook the way Windows would
        hooks, unhooked, activated = [], [], []

        def set_hook(kind, proc, inst, tid):
            hooks.append((kind, proc, inst, tid))
            return 77

        def box(p):
            proc = hooks[-1][1]
            proc(self.sw.HCBT_ACTIVATE, 1001, 0)   # the box
            proc(self.sw.HCBT_ACTIVATE, 1002, 0)   # (anything after it: left alone)
            return 1
        with mock.patch.object(n.user32, "SetWindowsHookExW", set_hook), \
                mock.patch.object(n.user32, "UnhookWindowsHookEx", lambda h: unhooked.append(h) or 1), \
                mock.patch.object(n.user32, "CallNextHookEx", lambda *a: 0), \
                mock.patch.object(n.user32, "MessageBoxIndirectW", box), \
                mock.patch.object(self.sw, "_no_transitions", no_transitions(activated)):
            result = self.sw.info_box(None, "text", "title")
        return result, hooks, unhooked, activated

    def test_shown_without_the_opening_animation(self):
        result, hooks, unhooked, activated = self.box_with_hook(lambda log: log.append)
        self.assertEqual(result, 1)
        self.assertEqual([(k, i, t) for k, _, i, t in hooks],
                         [(self.sw.WH_CBT, None, n.kernel32.GetCurrentThreadId())])   # (this thread only)
        self.assertEqual(activated, [1001])                                            # the box, once
        self.assertEqual(unhooked, [77])                                               # removed after

    def test_animation_failure_still_shows_the_box(self):
        def failing(log):
            def f(hwnd):
                log.append(hwnd)
                raise OSError("no DWM")
            return f
        result, _, unhooked, activated = self.box_with_hook(failing)
        self.assertEqual((result, activated, unhooked), (1, [1001], [77]))

    def test_transitions_turned_off_on_a_real_window(self):
        hwnd =n.user32.CreateWindowExW(0, "STATIC", "probe", 0, 0, 0, 10, 10, None, None, None, None)
        try:
            self.assertEqual(self.sw._no_transitions(hwnd), 0)   # (S_OK)
        finally:
            n.user32.DestroyWindow(hwnd)


if __name__ == "__main__":
    unittest.main()
