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
        with mock.patch.object(n.user32, "MessageBoxW", lambda *a: shown.append(a) or 1):
            n.user32.SendMessageW(win.hwnd, n.WM_COMMAND, self.sw.ID_FAST_HELP, 0)
        self.assertEqual(len(shown), 1)
        owner, text, title, flags = shown[0]
        self.assertEqual((owner, title, flags), (win.hwnd, "Machine-code Input", self.sw.MB_ICONINFORMATION))
        self.assertTrue(text.startswith("With this on, AmbiMouse puts a few hundred bytes of x64 machine code"))
        self.assertIn("about 30% less CPU", text)
        self.assertFalse(settings.get("FastInput"))                     # (explaining changes nothing)

    def test_hidden_with_the_advanced_box(self):
        win = self.sw.SettingsWindow.show(0)
        n.user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        self.assertIn(self.sw.ID_FAST_HELP, self.sw.IN_BOX)
        self.assertFalse(n.user32.IsWindowVisible(win.controls[self.sw.ID_FAST_HELP]))


if __name__ == "__main__":
    unittest.main()
