# Show Console (as DisplayDesktop's): setting, log history, output capture, the separate viewer process, the
# console closed from its own window (the setting turns off: told by a watcher thread, no polling), the tray and the
# Settings checkbox
import ctypes
import ctypes.wintypes
import os
import tempfile
import time
import unittest
from unittest import mock

from src import console, settings, startup
from src import native as n


class ConsoleBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # test mode: settings in the temp folder, and the viewer never shows a window
        env = mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        settings.forget()
        self.addCleanup(settings.forget)
        console._history.clear()
        self.addCleanup(console._history.clear)
        self.addCleanup(console.close_console)
        p = mock.patch.object(console, "on_closed", None)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def settings_text(self):
        p = os.path.join(self.tmp.name, "settings.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return f.read()


class ConsoleTest(ConsoleBase):
    def test_off_by_default_and_stored_only_when_on(self):
        self.assertIs(settings.get("ShowConsole"), False)
        self.assertTrue(console.set_enabled(True))
        self.assertIn('"ShowConsole": true', self.settings_text())
        settings.forget()
        self.assertIs(settings.get("ShowConsole"), True)
        self.assertFalse(console.set_enabled(False))
        self.assertIsNone(self.settings_text(), "all defaults: no file")

    def test_viewer_uses_the_app_s_launch_flags(self):
        with mock.patch.object(startup, "FLAGS", "-I -X frozen_modules=off"), \
                mock.patch.object(console, "_python_exe", return_value=r"C:\Py\python.exe"), \
                mock.patch("subprocess.Popen") as popen:
            popen.return_value.wait.return_value = 0
            console._Viewer().close(True)
        self.assertEqual(popen.call_args[0][0][:5], [r"C:\Py\python.exe", "-I", "-X", "frozen_modules=off", "-c"])
        self.assertEqual(popen.call_args[0][0][6:], [console.TITLE, "nowait"], "test mode: no Enter to wait for")

    def test_history_is_bounded_and_timestamped(self):
        for i in range(console.HISTORY_LINES + 20):
            console.log(f"line {i}")
        self.assertEqual(len(console._history), console.HISTORY_LINES)
        self.assertTrue(console._history[-1].endswith(f"line {console.HISTORY_LINES + 19}"))
        self.assertTrue(console._history[0].endswith("line 20"))
        self.assertRegex(console._history[-1], r"^\[\d\d:\d\d:\d\d\] ")

    def test_tee_logs_whole_lines_and_forwards(self):
        forwarded = []
        tee = console._Tee(mock.Mock(write=forwarded.append), "out")
        tee.write("partial ")
        self.assertEqual(console._history, [])
        tee.write("line\nsecond\r\n")
        self.assertEqual([h.split("] ", 1)[1] for h in console._history], ["partial line", "second"])
        self.assertEqual("".join(forwarded), "partial line\nsecond\r\n")
        console._Tee(None, "err").write("no original stream is fine\n")   # (pythonw: sys.stderr is None)

    def test_viewer_opens_closes_and_never_blocks(self):
        console.log("before open")
        self.assertTrue(console.open_console())
        self.assertTrue(console.is_open())
        self.assertTrue(console.open_console())   # (already open: the same viewer)
        for i in range(2000):
            console.log(f"burst {i} " + "x" * 100)   # (far more than a pipe buffer: must not block)
        console.close_console()
        self.assertFalse(console.is_open())

    def test_closed_from_its_window_is_told_once_without_polling(self):
        told = []
        console.on_closed = lambda: told.append(1)
        self.assertTrue(console.open_console())
        proc = console._viewer.proc
        proc.kill()   # (what closing the console window does to the viewer)
        proc.wait(5)
        end = time.monotonic() + 5
        while not told and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual(told, [1], "the watcher thread tells at once")
        self.assertTrue(console.closed_by_user())
        self.assertFalse(console.closed_by_user(), "told once")
        self.assertFalse(console.is_open())
        console.log("after the viewer is gone: still fine")

    def test_closed_by_the_app_is_not_closed_by_the_user(self):
        told = []
        console.on_closed = lambda: told.append(1)
        for exiting in (False, True):
            self.assertTrue(console.open_console())
            proc = console._viewer.proc
            start = time.monotonic()
            console.close_console(app_exiting=exiting)
            self.assertEqual(proc.wait(5), 0, "test mode: no Enter to wait for")
            self.assertLess(time.monotonic() - start, 2.5)
        time.sleep(0.2)
        self.assertEqual(told, [])

    def test_missing_python_exe(self):
        with mock.patch.object(console, "_python_exe", return_value=None):
            self.assertFalse(console.set_enabled(True))
        self.assertFalse(console.is_open())
        self.assertIs(settings.get("ShowConsole"), False, "not stored on")

    def test_python_exe_beside_this_python_else_a_rooted_path_folder(self):
        with mock.patch.object(console.os.path, "isfile", lambda p: p.lower() == r"c:\py\python.exe"), \
                mock.patch.object(console.sys, "executable", r"C:\Py\pythonw.exe"):
            self.assertEqual(console._python_exe(), r"C:\Py\python.exe")
        found = {r"d:\tools\python.exe"}
        with mock.patch.object(console.os.path, "isfile", lambda p: p.lower() in found | {r"bin\python.exe"}), \
                mock.patch.object(console.sys, "executable", r"C:\Nowhere\pythonw.exe"), \
                mock.patch.dict(os.environ, {"PATH": r"bin;\Python310;D:\Tools"}):
            self.assertEqual(console._python_exe(), r"D:\Tools\python.exe", "never a relative PATH entry")


class TrayConsoleTest(ConsoleBase):
    # TrayApp with the tray icon stubbed (one thread, as the other tray tests)
    def app(self):
        from src import tray
        p = mock.patch.object(n.shell32, "Shell_NotifyIconW", lambda *a: 1)
        p.start()
        self.addCleanup(p.stop)
        app = tray.TrayApp()

        def gone():   # (as test_input_thread: the class goes too, so a later TrayApp registers its own window proc)
            if app.hwnd and n.user32.IsWindow(app.hwnd):
                with mock.patch.object(n.user32, "PostQuitMessage"):
                    n.user32.DestroyWindow(app.hwnd)
            n.user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
            n.user32.UnregisterClassW(tray.CLASS, app.hinst)
        self.addCleanup(gone)
        return tray, app

    def test_start_logs_and_opens_it_when_on(self):
        settings.set("ShowConsole", True)
        with mock.patch.object(console, "open_console", return_value=True) as opened:
            self.app()
        opened.assert_called_once_with()
        self.assertTrue(any("AmbiMouse " in h and "started" in h for h in console._history))
        settings.set("ShowConsole", False)
        with mock.patch.object(console, "open_console") as opened:
            self.app()
        opened.assert_not_called()

    def test_closed_from_its_window_turns_the_setting_off(self):
        tray, app = self.app()
        settings.set("ShowConsole", True)
        with mock.patch.object(console, "closed_by_user", return_value=True):
            console.on_closed()   # (as the watcher thread: a posted message)
            msg = ctypes.wintypes.MSG()
            self.assertTrue(n.user32.PeekMessageW(ctypes.byref(msg), app.hwnd, tray.WM_CONSOLE_CLOSED,
                                                  tray.WM_CONSOLE_CLOSED, 1))
            app._on_message(app.hwnd, msg.message, 0, 0)
        self.assertIs(settings.get("ShowConsole"), False)

    def test_user_actions_are_logged_and_exit_closes_it(self):
        tray, app = self.app()
        with mock.patch.object(tray.settings, "save"):
            app._toggle_mouse("HID\\MOUSE_A\\1")
            app._command(tray.ID_PAUSE, [])
        lines = [h.split("] ", 1)[1] for h in console._history]
        self.assertIn("HID\\MOUSE_A\\1: swapped.", lines)
        self.assertIn("Paused.", lines)
        # (the window class keeps the first TrayApp's window proc: this app's own handler is called)
        with mock.patch.object(console, "close_console") as closed, mock.patch.object(n.user32, "PostQuitMessage"):
            app._on_message(app.hwnd, n.WM_DESTROY, 0, 0)
        closed.assert_called_once_with(app_exiting=True)
        self.assertTrue(console._history[-1].endswith("AmbiMouse exited."))


class SettingsConsoleTest(ConsoleBase):
    def test_last_row_of_the_advanced_box_and_the_click(self):
        from src import settings_window as sw
        settings.set("ShowAdvanced", True)
        win = sw.SettingsWindow.show()
        self.addCleanup(sw.SettingsWindow.close_open)

        def rect(c):
            r = ctypes.wintypes.RECT()
            sw.u.GetWindowRect(win.controls[c], ctypes.byref(r))
            return r
        self.assertIn(sw.ID_CONSOLE, sw.IN_BOX)
        box_bottom = win.box_at[3]
        fast, cons = rect(sw.ID_FAST), rect(sw.ID_CONSOLE)
        cr = ctypes.wintypes.RECT()
        sw.u.GetWindowRect(win.hwnd, ctypes.byref(cr))
        self.assertTrue(fast.bottom <= cons.top and cons.left == fast.left, "under Machine-code Input")
        self.assertFalse(win.checked(sw.ID_CONSOLE))
        for asked, result, box in ((True, True, False), (False, False, False), (True, False, True)):
            with mock.patch.object(console, "set_enabled", return_value=result) as set_enabled, \
                    mock.patch.object(sw, "message_box") as told:
                win._check(sw.ID_CONSOLE, asked)   # (as the click leaves it)
                win._on_message(n.WM_COMMAND, sw.ID_CONSOLE, 0)
            set_enabled.assert_called_once_with(asked)
            self.assertIs(win.checked(sw.ID_CONSOLE), result, "shows what took effect")
            self.assertEqual(told.called, box, "python.exe not found: told")
        with mock.patch.object(console, "is_open", return_value=True):
            win._on_message(sw.WM_ACTIVATE, 1, 0)
        self.assertTrue(win.checked(sw.ID_CONSOLE), "refreshed when Settings is activated")
        self.assertLessEqual(cons.bottom - cr.top, box_bottom + (cr.bottom - cr.top), "inside the dialog")
        self.assertEqual(sw.u.GetWindowTextLengthW(win.controls[sw.ID_CONSOLE]), len("Show Console"))


if __name__ == "__main__":
    unittest.main()
