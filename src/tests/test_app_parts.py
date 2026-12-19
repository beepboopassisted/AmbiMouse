# Start With Windows, the Settings Folder decisions, the tray menu and in-place ticking.
#
# Never touches the real Run / StartupApproved values or Startup folder (throw-away keys and a temp folder),
# nor the real settings folder (AMBIMOUSE_DATA or patched datafolder functions). The menu test shows a menu for about a
# second.
import ctypes
import ctypes.wintypes
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import datafolder, menu_keep, settings, startup, tray  # noqa: E402
from src import native as n  # noqa: E402
from src import settings_window as sw  # noqa: E402

IDYES, IDNO, IDCANCEL = 6, 7, 2


class StartupTest(unittest.TestCase):
    # Start With Windows = AmbiMouse.lnk in the Startup folder. The folder is a temp folder (startup.path patched),
    # the registry keys are throw-away keys under HKCU\Software\AmbiMouse (unit test) (deleted after), the shell is not
    # told (SHChangeNotify patched): the real Startup folder, Run key and StartupApproved keys are never touched.
    # The .pyw association is patched to an opener (a test sets None for a PC without one).
    OPENER = r"C:\Windows\pyw.exe"
    BASE = r"Software\AmbiMouse (unit test)"
    REAL = ((r"Software\Microsoft\Windows\CurrentVersion\Run", "AmbiMouse"),
            (r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", "AmbiMouse"),
            (r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder", "AmbiMouse.lnk"))
    OFF = bytes.fromhex("01000000b441619f1b7fdd01")   # what the Startup Apps page writes when turned off
    ON = bytes(12)                                     # ... and when turned back on

    def setUp(self):
        from src import shortcut
        self.sc = shortcut
        self.real_opener = getattr(shortcut, "pyw_opener", None)
        winreg = startup.winreg
        self.real = [self._get(k, v) for k, v in self.REAL]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lnk = os.path.join(tmp.name, "AmbiMouse.lnk")
        env = {k: v for k, v in os.environ.items() if k != "AMBIMOUSE_DATA"}
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(startup, "path", lambda: self.lnk),
                  mock.patch.object(startup, "RUN_KEY", self.BASE + r"\Run"),
                  mock.patch.object(startup, "APPROVED_RUN", self.BASE + r"\Approved\Run"),
                  mock.patch.object(startup, "APPROVED_FOLDER", self.BASE + r"\Approved\StartupFolder"),
                  mock.patch.object(n.shell32, "SHChangeNotify", lambda *a: None),
                  mock.patch.object(shortcut, "pyw_opener", lambda: self.OPENER, create=True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._check_real_untouched)
        self.addCleanup(self._delete_tree, winreg.HKEY_CURRENT_USER, self.BASE)

    def _check_real_untouched(self):
        self.assertEqual([self._get(k, v) for k, v in self.REAL], self.real)

    @staticmethod
    def _get(key, name):
        try:
            with startup.winreg.OpenKey(startup.winreg.HKEY_CURRENT_USER, key) as k:
                return startup.winreg.QueryValueEx(k, name)
        except OSError:
            return None

    def _delete_tree(self, root, key):
        winreg = startup.winreg
        try:
            with winreg.OpenKey(root, key) as k:
                subs = []
                while True:
                    try:
                        subs.append(winreg.EnumKey(k, len(subs)))
                    except OSError:
                        break
        except FileNotFoundError:
            return
        for s in subs:
            self._delete_tree(root, key + "\\" + s)
        winreg.DeleteKey(root, key)

    def put(self, key, name, value):
        winreg = startup.winreg
        kind = winreg.REG_BINARY if isinstance(value, bytes) else winreg.REG_SZ
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, kind, value)

    def value(self, key, name):
        got = self._get(key, name)
        return None if got is None else got[0]

    def old_entry(self, approved=None):   # what 1.0.0 wrote (bare pythonw) + the page's mark for it
        self.put(startup.RUN_KEY, "AmbiMouse", f'pythonw -I -S -B "{startup.LAUNCHER}"')
        if approved is not None:
            self.put(startup.APPROVED_RUN, "AmbiMouse", approved)

    def assert_no_run_value(self):
        self.assertIsNone(self.value(startup.RUN_KEY, "AmbiMouse"))
        self.assertIsNone(self.value(startup.APPROVED_RUN, "AmbiMouse"))

    def test_shortcut_opens_the_pyw_itself(self):   # (listed as "AmbiMouse.pyw" on the Startup Apps page)
        self.assertTrue(startup.set_enabled(True))
        got = self.sc.read_link(self.lnk)
        self.assertEqual(os.path.normcase(got["exe"]), os.path.normcase(startup.LAUNCHER))
        self.assertTrue(os.path.isabs(got["exe"]) and got["exe"].endswith("AmbiMouse.pyw"))
        self.assertEqual(got["args"], "")
        self.assertEqual(os.path.normcase(got["work_dir"]), os.path.normcase(os.path.dirname(startup.LAUNCHER)))
        self.assertEqual(os.path.normcase(got["icon"]), os.path.normcase(self.sc.ICON))
        self.assertTrue(got["icon"].endswith(os.path.join("src", "app.ico")))
        self.assertEqual(got["app_id"], "AmbiMouse.App")
        self.assertTrue(self.sc.is_current(self.lnk, startup.target()))
        self.assertIsNone(self.value(startup.RUN_KEY, "AmbiMouse"))

    def test_no_pyw_association_runs_this_pythonw_by_full_path(self):
        self.OPENER = None
        self.assertTrue(startup.set_enabled(True))
        got = self.sc.read_link(self.lnk)
        exe = got["exe"]
        self.assertTrue(os.path.isabs(exe) and os.path.isfile(exe), exe)   # (never a bare "pythonw")
        self.assertEqual(os.path.basename(exe).lower(), "pythonw.exe")
        self.assertEqual(os.path.normcase(os.path.dirname(exe)),
                         os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))))
        self.assertEqual(got["args"], f'-I -S -B "{startup.LAUNCHER}"')
        self.assertEqual(os.path.normcase(got["work_dir"]), os.path.normcase(os.path.dirname(startup.LAUNCHER)))
        self.assertEqual(os.path.normcase(got["icon"]), os.path.normcase(self.sc.ICON))
        self.assertTrue(got["icon"].endswith(os.path.join("src", "app.ico")))
        self.assertEqual(got["app_id"], "AmbiMouse.App")
        self.assertEqual(startup.LNK, "AmbiMouse.lnk")
        self.assertEqual(startup.CSIDL_STARTUP, 7)
        self.assertIsNone(self.value(startup.RUN_KEY, "AmbiMouse"))       # no Run value any more

    def test_startup_folder_is_the_users(self):   # (only read)
        folder = n.shell_folder(startup.CSIDL_STARTUP)
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(folder.lower().endswith(r"\start menu\programs\startup"), folder)

    def test_enabled_reads_startup_approved(self):
        self.assertFalse(startup.enabled())
        self.assertTrue(startup.set_enabled(True))
        for mark, on in ((None, True), (self.ON, True), (bytes.fromhex("02") + bytes(11), True),
                         (bytes.fromhex("06") + bytes(11), True), (self.OFF, False),
                         (bytes.fromhex("03000000") + self.OFF[4:], False), (bytes.fromhex("07") + bytes(11), False)):
            if mark is None:
                startup._delete(startup.APPROVED_FOLDER, "AmbiMouse.lnk")
            else:
                self.put(startup.APPROVED_FOLDER, "AmbiMouse.lnk", mark)
            self.assertIs(startup.enabled(), on, mark)
        self.assertTrue(os.path.isfile(self.lnk))
        self.assertTrue(startup.set_enabled(True))                        # on again clears the page's off mark
        self.assertIsNone(self.value(startup.APPROVED_FOLDER, "AmbiMouse.lnk"))

    def test_off_deletes_shortcut_and_mark(self):
        self.assertTrue(startup.set_enabled(True))
        self.put(startup.APPROVED_FOLDER, "AmbiMouse.lnk", self.ON)
        self.assertFalse(startup.set_enabled(False))
        self.assertFalse(os.path.exists(self.lnk))
        self.assertIsNone(self.value(startup.APPROVED_FOLDER, "AmbiMouse.lnk"))
        self.assertFalse(startup.set_enabled(False))                      # (already off: no error)

    def test_migration_of_an_enabled_run_value(self):
        for mark in (None, self.ON, bytes.fromhex("02") + bytes(11)):
            with self.subTest(mark=mark):
                self.old_entry(mark)
                startup.refresh()
                self.assert_no_run_value()
                self.assertTrue(startup.enabled())
                self.assertTrue(self.sc.is_current(self.lnk, (startup.LAUNCHER, "")))
                os.remove(self.lnk)

    def test_migration_of_a_disabled_run_value(self):
        for mark in (self.OFF, bytes.fromhex("03000000") + self.OFF[4:]):
            with self.subTest(mark=mark):
                self.old_entry(mark)
                startup.refresh()
                self.assert_no_run_value()
                self.assertFalse(os.path.exists(self.lnk))
                self.assertFalse(startup.enabled())

    def test_leftover_mark_removed_and_nothing_added(self):
        self.put(startup.APPROVED_RUN, "AmbiMouse", self.OFF)
        startup.refresh()
        self.assert_no_run_value()
        self.assertFalse(os.path.exists(self.lnk))

    def test_on_also_removes_an_old_run_value(self):
        self.old_entry(self.OFF)
        self.assertTrue(startup.set_enabled(True))
        self.assert_no_run_value()
        self.old_entry(self.ON)
        self.assertFalse(startup.set_enabled(False))
        self.assert_no_run_value()

    def test_refresh_rewrites_an_outdated_shortcut_only(self):
        startup.refresh()
        self.assertFalse(os.path.exists(self.lnk))                        # off: nothing added
        self.assertTrue(startup.set_enabled(True))
        with mock.patch.object(self.sc, "write_link") as write:
            startup.refresh()
        write.assert_not_called()                                         # current: left alone
        self.sc.write_link(self.lnk, r"C:\Old\AmbiMouse.pyw", "", self.sc.REPO_DIR, self.sc.ICON, "d", self.sc.APP_ID)
        self.assertFalse(self.sc.is_current(self.lnk, startup.target()))
        startup.refresh()
        self.assertTrue(self.sc.is_current(self.lnk, startup.target()))
        self.put(startup.APPROVED_FOLDER, "AmbiMouse.lnk", self.OFF)       # off on the page: kept off
        startup.refresh()
        self.assertFalse(startup.enabled())
        self.assertEqual(self.value(startup.APPROVED_FOLDER, "AmbiMouse.lnk"), self.OFF)

    def test_pythonw_target_rewritten_to_the_pyw(self):   # (what the shortcut held before), the page's off mark kept
        exe, args = self.sc.target()
        self.sc.write_link(self.lnk, exe, args, self.sc.REPO_DIR, self.sc.ICON, self.sc.DESCRIPTION, self.sc.APP_ID)
        self.put(startup.APPROVED_FOLDER, "AmbiMouse.lnk", self.OFF)
        self.assertFalse(self.sc.is_current(self.lnk, startup.target()))
        startup.refresh()
        got = self.sc.read_link(self.lnk)
        self.assertEqual((os.path.normcase(got["exe"]), got["args"]), (os.path.normcase(startup.LAUNCHER), ""))
        self.assertFalse(startup.enabled())
        self.assertEqual(self.value(startup.APPROVED_FOLDER, "AmbiMouse.lnk"), self.OFF)
        self.OPENER = None                                                 # association gone: back to pythonw
        startup.refresh()
        got = self.sc.read_link(self.lnk)
        self.assertEqual((os.path.normcase(got["exe"]), got["args"]), (os.path.normcase(exe), args))
        self.assertEqual(self.value(startup.APPROVED_FOLDER, "AmbiMouse.lnk"), self.OFF)

    def test_pyw_opener_reads_the_open_command(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("pyw.exe", "pythonw.exe", "notepad.exe"):
            open(os.path.join(tmp.name, name), "wb").close()
        pyw, pythonw = os.path.join(tmp.name, "pyw.exe"), os.path.join(tmp.name, "pythonw.exe")
        other, gone = os.path.join(tmp.name, "notepad.exe"), os.path.join(tmp.name, "x", "pyw.exe")
        sc = self.sc
        for command, hr, want in ((f'"{pyw}" "%L" %*', 0, pyw), (f'{pythonw} "%1"', 0, pythonw),
                                  (f'"{pyw.upper()}" "%1"', 0, pyw.upper()), (f'"{pyw}" "%L"', -2147023741, None),
                                  (f'"{other}" "%1"', 0, None), (f'"{gone}" "%1"', 0, None),
                                  ('pyw.exe "%1"', 0, None), ("", 0, None)):
            def fake(flags, what, ext, verb, buf, size, command=command, hr=hr):
                self.assertEqual((what, ext, verb), (1, ".pyw", "open"))
                ctypes.memmove(buf, ctypes.create_unicode_buffer(command), (len(command) + 1) * 2)
                return hr
            with self.subTest(command=command), mock.patch.object(sc.shlwapi, "AssocQueryStringW", fake):
                self.assertEqual(self.real_opener(), want)
        real = self.real_opener()                                          # (this PC's own, only read)
        self.assertTrue(real is None or os.path.isfile(real), real)

    def test_test_mode_touches_nothing(self):
        self.old_entry(self.ON)
        with mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": "x"}), \
                mock.patch.object(self.sc, "write_link") as write, \
                mock.patch.object(startup.winreg, "DeleteValue") as delete:
            self.assertFalse(startup.can_manage())
            startup.refresh()
            self.assertFalse(startup.set_enabled(True))
            self.assertFalse(startup.set_enabled(False))
            write.assert_not_called()
            delete.assert_not_called()
        self.assertFalse(os.path.exists(self.lnk))
        self.assertIsNotNone(self.value(startup.RUN_KEY, "AmbiMouse"))
        self.assertTrue(startup.set_enabled(True))
        with mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": "x"}):
            self.assertTrue(startup.set_enabled(False))
        self.assertTrue(os.path.isfile(self.lnk))

    def test_no_pythonw_refuses_and_keeps_the_run_value(self):
        self.old_entry()
        self.OPENER = None
        with mock.patch.object(self.sc, "target", side_effect=OSError("no pythonw.exe")):
            self.assertFalse(startup.set_enabled(True))
            startup.refresh()
        self.assertFalse(os.path.exists(self.lnk))
        self.assertIsNotNone(self.value(startup.RUN_KEY, "AmbiMouse"))   # (still starts the old way)

    def test_write_failure_raises(self):
        with mock.patch.object(self.sc, "create", return_value=False), self.assertRaises(OSError):
            startup.set_enabled(True)
        self.assertTrue(startup.set_enabled(True))
        with mock.patch.object(self.sc, "remove", return_value=False), self.assertRaises(OSError):
            startup.set_enabled(False)


class FolderChoiceTest(unittest.TestCase):
    # choose_data / move_folder: which settings a move keeps, and what is refused.

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.old = os.path.join(self.root, "old")
        self.new = os.path.join(self.root, "new")
        os.makedirs(self.old)
        self.asked = []
        self.answer = IDYES
        self.patches = [
            mock.patch.object(datafolder, "current", lambda: self.old),
            mock.patch.object(datafolder, "default_folder", lambda: os.path.join(self.root, "default")),
            mock.patch.object(datafolder, "unreachable", None),
            mock.patch.object(sw, "message_box", self._box),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _box(self, owner, text, flags):
        self.asked.append(text.split("\n")[0])
        return self.answer

    def write(self, folder, text):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_empty_target_confirms_move(self):
        self.write(self.old, '{"Paused": true}')
        self.assertIs(sw.choose_data(self.new), False)
        self.assertEqual(self.asked, ["Move saved settings?"])
        self.answer = IDNO
        self.assertIsNone(sw.choose_data(self.new))

    def test_default_target_says_default(self):
        sw.choose_data(os.path.join(self.root, "default"))
        self.assertEqual(self.asked, ["Use the default folder?"])

    def test_target_with_data_and_none_here(self):
        self.write(self.new, '{"Paused": true}')
        self.assertIs(sw.choose_data(self.new), True)
        self.assertEqual(self.asked, ["Use the settings in that folder?"])
        self.answer = IDNO
        self.assertIsNone(sw.choose_data(self.new))

    def test_both_have_data(self):
        self.write(self.old, '{"Paused": true}')
        self.write(self.new, '{"Inverted": ["X"]}')
        for answer, expected in ((IDYES, True), (IDNO, False), (IDCANCEL, None)):
            self.answer = answer
            self.assertEqual(sw.choose_data(self.new), expected)
        self.assertTrue(all(a.startswith("Both folders have settings") for a in self.asked))

    def test_returning_to_unreachable_folder_takes_its_data(self):
        self.write(self.old, '{"Paused": true}')
        self.write(self.new, '{"Inverted": ["X"]}')
        with mock.patch.object(datafolder, "unreachable", self.new):
            self.assertIs(sw.choose_data(self.new), True)
        self.assertEqual(self.asked, ["Use the settings in that folder?"])

    def test_move_folder_refuses_bad_path_and_damaged_folder(self):
        with mock.patch.object(datafolder, "move_to") as move:
            self.assertFalse(sw.move_folder("relative\\x"))
            self.write(self.new, "[1")
            self.assertFalse(sw.move_folder(self.new))
            move.assert_not_called()
        self.assertEqual(self.asked[0], "The settings could not be moved.")
        self.assertTrue(self.asked[1].startswith("Some files in this folder can't be read"))

    def test_move_folder_moves_and_reports(self):
        self.write(self.old, '{"Paused": true}')
        seen = []
        with mock.patch.object(datafolder, "move_to", side_effect=lambda t, sw_, keep_new: sw_(t)) as move:
            self.assertTrue(sw.move_folder(self.new, seen.append))
        move.assert_called_once()
        self.assertEqual(seen, [False])                        # on_folder(keep_new)
        with mock.patch.object(datafolder, "move_to", side_effect=OSError("boom")):
            self.assertFalse(sw.move_folder(self.new))
        self.assertEqual(self.asked[-1], "The settings could not be moved.")


class TrayMenuTest(unittest.TestCase):
    def items(self, menu):
        n.user32.GetMenuItemCount.argtypes = [ctypes.c_void_p]
        n.user32.GetMenuStringW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_int,
                                            ctypes.c_uint]
        n.user32.GetMenuState.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        out = []
        for i in range(n.user32.GetMenuItemCount(menu)):
            buf = ctypes.create_unicode_buffer(64)
            n.user32.GetMenuStringW(menu, i, buf, 64, 0x400)   # MF_BYPOSITION
            state = n.user32.GetMenuState(menu, i, 0x400)
            out.append((buf.value, bool(state & n.MF_CHECKED), bool(state & n.MF_GRAYED)))
        return out

    def test_mice_and_items(self):
        menu = tray.build_menu([("A", "Desk Mouse"), ("B", "Travel Mouse")], {"B"}, True, "A", False)
        try:
            self.assertEqual(self.items(menu), [
                ("Desk Mouse", False, False), ("Travel Mouse", True, False), ("", False, True),
                ("Pause", True, False), ("Settings", False, False), ("", False, True), ("Exit", False, False)])
            # (separators report as greyed)
            n.user32.GetMenuDefaultItem.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
            self.assertEqual(n.user32.GetMenuDefaultItem(menu, 0, 0), tray.ID_MOUSE)
        finally:
            n.user32.DestroyMenu(menu)

    def test_no_mice_lines(self):
        for remote, text in ((False, "No Mice Found"), (True, "No Mice Over Remote Desktop")):
            menu = tray.build_menu([], set(), False, None, remote)
            try:
                self.assertEqual(self.items(menu)[0], (text, False, True))
            finally:
                n.user32.DestroyMenu(menu)


    def test_no_mice_line_above_mice_not_connected(self):
        menu = tray.build_menu([("A", "Gone Mouse (Not Connected)")], {"A"}, False, None, False, True)
        try:
            self.assertEqual(self.items(menu)[:2], [("No Mice Found", False, True),
                                                    ("Gone Mouse (Not Connected)", True, False)])
        finally:
            n.user32.DestroyMenu(menu)


class MenuKeepTest(unittest.TestCase):
    # Real menu: posted button-ups on two mouse items tick them in place, Down+Enter unticks the
    # first; the same menu window stays open throughout. (A posted button-DOWN would close the menu:
    # the menu hit-tests the real cursor.)

    def test_ticks_in_place(self):
        u = n.user32
        u.GetMenuItemRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.wintypes.RECT)]
        u.ScreenToClient.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.wintypes.POINT)]
        u.IsWindowVisible.argtypes = [ctypes.c_void_p]
        hinst = n.kernel32.GetModuleHandleW(None)
        state, windows, step, log = {}, [], [0], []
        menu = tray.build_menu([("A", "Desk Mouse"), ("B", "Travel Mouse")], set(), False, None, False)

        def wndproc(h, m, wp, lp):
            if m == n.WM_TIMER:
                mws = menu_keep._menu_windows()
                windows.append(tuple(mws))
                i = step[0]
                step[0] += 1
                if i in (0, 1) and mws:
                    r = ctypes.wintypes.RECT()
                    u.GetMenuItemRect(None, menu, i, ctypes.byref(r))
                    pt = ctypes.wintypes.POINT((r.left + r.right) // 2, (r.top + r.bottom) // 2)
                    u.ScreenToClient(mws[0], ctypes.byref(pt))
                    u.PostMessageW(mws[0], n.WM_LBUTTONUP, 0, (pt.y << 16) | (pt.x & 0xFFFF))
                elif i == 2:
                    u.PostMessageW(h, 0x100, 0x28, 0)   # Down: the first item
                    u.PostMessageW(h, 0x100, 0x0D, 0)   # Enter
                else:
                    log.append(bool(mws and u.IsWindowVisible(mws[0])))
                    u.KillTimer(h, 1)
                    u.EndMenu()
                return 0
            return u.DefWindowProcW(h, m, wp, lp)

        proc = n.WNDPROC(wndproc)
        u.RegisterClassW(ctypes.byref(n.WNDCLASSW(lpfnWndProc=proc, hInstance=hinst, lpszClassName="KeepTest")))
        hwnd = u.CreateWindowExW(0, "KeepTest", "", 0, 0, 0, 0, 0, None, None, hinst, None)

        def on_toggle(item_id):
            state[item_id] = not state.get(item_id, False)
            return state[item_id]

        try:
            u.SetTimer(hwnd, 1, 300, None)
            u.SetForegroundWindow(hwnd)
            cmd = menu_keep.track(hwnd, menu, 200, 200, n.TPM_RIGHTBUTTON | n.TPM_NONOTIFY,
                                  {tray.ID_MOUSE, tray.ID_MOUSE + 1}, on_toggle)
            checks = [bool(u.GetMenuState(menu, tray.ID_MOUSE + i, 0) & n.MF_CHECKED) for i in range(2)]
        finally:
            u.DestroyMenu(menu)
            u.DestroyWindow(hwnd)
            u.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
            u.UnregisterClassW("KeepTest", hinst)
        self.assertEqual(cmd, 0)
        self.assertEqual(state, {tray.ID_MOUSE: False, tray.ID_MOUSE + 1: True})
        self.assertEqual(checks, [False, True])
        self.assertEqual(log, [True])                          # still open before Esc
        self.assertEqual(len(set(windows)), 1)                 # never closed and reopened


class StartBoxTest(unittest.TestCase):
    # (pythonw has no console) an error before the tray exists is shown in a box: the launcher checks the Python
    # version, then imports the app inside a try; app.main has everything inside its try (the DPI call, tray's import)
    LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "AmbiMouse.pyw")

    def run_launcher(self, modules, version=None):
        said = []
        fake = mock.Mock()
        fake.user32.MessageBoxW.side_effect = lambda h, text, title, flags: said.append((text, title, flags))
        code = compile(open(self.LAUNCHER, encoding="utf-8").read(), self.LAUNCHER, "exec")
        path = list(sys.path)
        try:
            with mock.patch("ctypes.windll", fake), mock.patch.dict(sys.modules, modules), \
                    mock.patch.object(sys, "version_info", version or sys.version_info), \
                    self.assertRaises(SystemExit) as end:
                exec(code, {"__file__": self.LAUNCHER, "__name__": "__main__"})
        finally:
            sys.path[:] = path
        return end.exception.code, said

    def test_an_import_error_is_shown(self):
        code, said = self.run_launcher({"src.app": None})
        self.assertEqual(code, 1)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0][0].startswith("AmbiMouse stopped:\n\n"), said[0][0])
        self.assertIn("ModuleNotFoundError", said[0][0])
        self.assertEqual(said[0][1:], ("AmbiMouse", 0x10))

    def test_an_old_python_is_told_before_any_import(self):
        code, said = self.run_launcher({"src.app": None}, version=(3, 9, 7))
        self.assertEqual((code, [s[0] for s in said]), (1, ["AmbiMouse needs Python 3.10 or newer."]))

    def test_a_good_start_shows_nothing(self):
        from types import SimpleNamespace
        code, said = self.run_launcher({"src.app": SimpleNamespace(main=lambda: 0)})
        self.assertEqual((code, said), (0, []))

    def test_main_shows_an_error_before_the_tray_exists(self):
        from src import app as A
        said = []
        with mock.patch.object(A, "_box", side_effect=said.append), \
                mock.patch.object(A.n.user32, "SetProcessDpiAwarenessContext", side_effect=OSError("no DPI call")):
            self.assertEqual(A.main([]), 1)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("AmbiMouse stopped:\n\n") and "no DPI call" in said[0], said[0])


class LazyImportTest(unittest.TestCase):
    # Starting the app loads none of the modules only needed later (optimize rule).

    def test_start_loads_nothing_extra(self):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..", "..")
        # a real start: TrayApp built (no settings file: nothing swapped), then destroyed; tray icon stubbed
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import src.app, src.tray as t; from src import native as n; "
                "n.shell32.Shell_NotifyIconW = lambda *a: 1; app = t.TrayApp(); n.user32.DestroyWindow(app.hwnd); "
                "print(' '.join(sorted(m for m in ('json', 're', 'shutil', 'traceback', 'uuid', 'subprocess', 'collections', 'queue', 'threading', "
                "'src.settings_window', 'src.menu_keep', 'src.mice', 'src.shortcut') if m in sys.modules)))")
        with tempfile.TemporaryDirectory() as data:
            out = subprocess.run([sys.executable] + startup.FLAGS.split() + ["-c", code, os.path.abspath(repo)],
                                 capture_output=True, text=True, env=dict(os.environ, AMBIMOUSE_DATA=data))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "")

    def test_start_with_a_swapped_mouse_loads_no_json(self):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..", "..")
        # active start (not paused): hook + raw input stubbed; FastInput off = no stubs built (no VirtualAlloc)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import src.app, src.tray as t; from src import native as n; "
                "n.shell32.Shell_NotifyIconW = lambda *a: 1; n.user32.SetWindowsHookExW = lambda *a: 4242; "
                "n.user32.UnhookWindowsHookEx = lambda h: 1; n.user32.RegisterRawInputDevices = lambda *a: 1; "
                "va = []; n.kernel32.VirtualAlloc = lambda *a: va.append(a) or 0; "
                "app = t.TrayApp(); print(sorted(app.swapper.inverted), app.swapper.active, app.hook, len(va)); "
                "n.user32.DestroyWindow(app.hwnd); "
                "print(' '.join(sorted(m for m in ('json', 're', 'encodings.utf_8_sig') if m in sys.modules)))")
        with tempfile.TemporaryDirectory() as data:
            with open(os.path.join(data, "settings.json"), "w", encoding="utf-8") as f:
                f.write('\ufeff{\n  "Inverted": [\n    "HID\\\\MOUSE_A\\\\1"\n  ],\n  "Paused": false\n}\n')
            out = subprocess.run([sys.executable] + startup.FLAGS.split() + ["-c", code, os.path.abspath(repo)],
                                 capture_output=True, text=True, env=dict(os.environ, AMBIMOUSE_DATA=data))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines(), ["['HID\\\\MOUSE_A\\\\1'] True 4242 0", ""])

    def test_flags(self):
        self.assertEqual(startup.FLAGS, "-I -S -B")   # never -OO with -B (recompiles the stdlib each start)


class ShortcutTest(unittest.TestCase):
    # Add To Start Menu. The shortcut goes to a temp folder (shortcut.path patched), the shell is not told
    # (SHChangeNotify patched): the real Start menu is never touched.

    def setUp(self):
        from src import shortcut
        self.sc = shortcut
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lnk = os.path.join(tmp.name, "AmbiMouse.lnk")
        self.notified = []
        for p in (mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": tmp.name}),
                  mock.patch.object(shortcut, "path", lambda: self.lnk),
                  mock.patch.object(n.shell32, "SHChangeNotify", lambda *a: self.notified.append(a[0])),
                  mock.patch.object(startup, "can_manage", lambda: True)):
            p.start()
            self.addCleanup(p.stop)
        settings.forget()
        self.addCleanup(settings.forget)

    def test_name_folder_and_icon(self):
        import struct
        import zlib
        sc = self.sc
        self.assertTrue(os.path.isdir(sc.programs_dir()))
        self.assertEqual(sc.NAME + ".lnk", "AmbiMouse.lnk")
        self.assertEqual(sc.APP_ID, "AmbiMouse.App")
        self.assertEqual(sc.args(), f'-I -S -B "{startup.LAUNCHER}"')
        with open(sc.ICON, "rb") as f:   # the tray icon's pixels, 32x32, rows bottom-up
            ico = f.read()
        self.assertEqual(struct.unpack("<HHH", ico[:6]), (0, 1, 1))
        self.assertEqual(struct.unpack("<ii", ico[26:34]), (32, 64))
        px = zlib.decompress(tray.ICON_PIXELS[False])
        rows = [px[i * 128:(i + 1) * 128] for i in range(32)]
        self.assertEqual(ico[62:62 + 4096], b"".join(reversed(rows)))

    def test_target_is_this_pythonw_else_the_launcher(self):
        sc = self.sc
        with mock.patch.object(sc, "_launcher", return_value=r"C:\Windows\pyw.exe"):
            exe, args = sc.target()
        self.assertEqual(os.path.normcase(os.path.dirname(exe)), os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))))
        self.assertTrue(exe.lower().endswith("pythonw.exe"))
        self.assertEqual(args, f'-I -S -B "{startup.LAUNCHER}"')
        with mock.patch.object(sc.os.path, "isfile", return_value=False), \
                mock.patch.object(sc.sys, "executable", r"C:\Py\python.exe"), \
                mock.patch.object(sc, "_launcher", return_value=r"C:\Windows\pyw.exe"):
            self.assertEqual(sc.target(), (r"C:\Windows\pyw.exe", f'-3 -I -S -B "{startup.LAUNCHER}"'))
        with mock.patch.object(sc.os.path, "isfile", return_value=False), \
                mock.patch.object(sc.sys, "executable", r"C:\Py\pythonw.exe"):
            self.assertEqual(sc.target(), (r"C:\Py\pythonw.exe", sc.args()))   # (running pythonw itself)
        with mock.patch.object(sc.os.path, "isfile", return_value=False), \
                mock.patch.object(sc, "_launcher", return_value=None), \
                mock.patch.object(sc.sys, "executable", r"C:\Py\python.exe"), self.assertRaises(OSError):
            sc.target()   # (never a console python.exe)

    def test_launcher_only_from_rooted_path_folders(self):
        sc = self.sc
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "pyw.exe"), "w").close()
            drive, rest = os.path.splitdrive(d)
            cwd = os.getcwd()
            try:
                os.chdir(d)
                for path in (".", "", rest, os.path.basename(d)):   # (current, relative, drive-relative)
                    with mock.patch.dict(os.environ, {"PATH": path}):
                        self.assertIsNone(sc._launcher(), path)
            finally:
                os.chdir(cwd)
            with mock.patch.dict(os.environ, {"PATH": os.pathsep.join(("relative", d))}):
                self.assertEqual(os.path.normcase(sc._launcher()), os.path.normcase(os.path.join(d, "pyw.exe")))

    def test_off_by_default_nothing_added(self):
        self.assertIs(settings.get("StartMenu"), False)
        self.assertEqual(self.sc.ensure(), "")
        self.assertFalse(os.path.exists(self.lnk))

    def test_on_adds_it_off_deletes_it(self):
        sc = self.sc
        self.assertTrue(sc.set_enabled(True))
        self.assertTrue(os.path.isfile(self.lnk) and sc.is_current())
        settings.forget()
        self.assertIs(settings.get("StartMenu"), True)
        self.assertEqual(sc.ensure(), "")                    # current: left alone
        self.assertFalse(sc.set_enabled(False))
        self.assertFalse(os.path.exists(self.lnk))
        settings.forget()
        self.assertIs(settings.get("StartMenu"), False)
        self.assertEqual(sc.ensure(), "")                    # off: the next start doesn't add it back
        self.assertFalse(os.path.exists(self.lnk))
        self.assertEqual(self.notified, [sc.SHCNE_CREATE, sc.SHCNE_UPDATEDIR, sc.SHCNE_DELETE, sc.SHCNE_UPDATEDIR])

    def test_ensure_adds_a_missing_one_and_rewrites_an_outdated_one(self):
        sc = self.sc
        settings.set("StartMenu", True)
        self.assertEqual(sc.ensure(), "added")
        read = sc.read_link(self.lnk)
        exe, args = sc.target()
        good = dict(exe=exe, args=args, work_dir=sc.REPO_DIR, icon=sc.ICON, app_id=sc.APP_ID)
        self.assertEqual(read, good)
        for field, value in (("exe", r"C:\Old Python\pythonw.exe"), ("args", r'-B "D:\moved\AmbiMouse.pyw"'),
                             ("args", f'-B "{startup.LAUNCHER}"'), ("work_dir", r"D:\moved"),
                             ("icon", r"D:\moved\src\app.ico"), ("app_id", "Other.App")):
            old = dict(good, **{field: value})
            sc.write_link(self.lnk, old["exe"], old["args"], old["work_dir"], old["icon"], "d", old["app_id"])
            self.assertFalse(sc.is_current(), field)
            self.assertEqual(sc.ensure(), "updated", field)
            self.assertTrue(sc.is_current(), field)
        with open(self.lnk, "wb") as f:
            f.write(b"not a shortcut")
        self.assertEqual(sc.ensure(), "updated")             # an unreadable one too
        with mock.patch.object(sc, "write_link", side_effect=RuntimeError("boom")):
            os.remove(self.lnk)
            self.assertEqual(sc.ensure(), "")                # never raises

    def test_paths_in_any_letter_case_are_current(self):
        sc = self.sc
        settings.set("StartMenu", True)
        exe, args = sc.target()
        odd = args.replace(startup.LAUNCHER, startup.LAUNCHER.upper())
        self.assertNotEqual(odd, args)
        sc.write_link(self.lnk, exe.upper(), odd, sc.REPO_DIR.lower(), sc.ICON.upper(), "d", sc.APP_ID)
        self.assertTrue(sc.is_current())
        with mock.patch.object(sc, "write_link") as write:
            self.assertEqual(sc.ensure(), "")
        write.assert_not_called()
        sc.write_link(self.lnk, exe, odd.replace("-I -S -B", "-i -s -b"), sc.REPO_DIR, sc.ICON, "d", sc.APP_ID)
        self.assertFalse(sc.is_current())                    # (flags exactly)

    def test_no_windowless_python_never_turns_it_on(self):
        sc = self.sc
        with mock.patch.object(sc, "target", side_effect=OSError("no pythonw.exe")):
            self.assertFalse(sc.set_enabled(True))
        self.assertIs(settings.get("StartMenu"), False)
        self.assertFalse(os.path.exists(self.lnk))

    def test_test_mode_never_touches_it(self):
        sc = self.sc
        settings.set("StartMenu", True)
        with mock.patch.object(startup, "can_manage", lambda: False), \
                mock.patch.object(sc, "write_link") as write:
            self.assertEqual(sc.ensure(), "")
            self.assertFalse(sc.set_enabled(True))
            write.assert_not_called()
        self.assertFalse(os.path.exists(self.lnk))
        self.assertTrue(sc.set_enabled(True))
        with mock.patch.object(startup, "can_manage", lambda: False):
            self.assertTrue(sc.set_enabled(False))
            self.assertFalse(sc.remove())
        self.assertTrue(os.path.isfile(self.lnk))
        self.assertIs(settings.get("StartMenu"), True)

    def test_checkbox_below_start_with_windows_and_greyed_rule(self):
        sc = self.sc

        def dialog(on, has_target, manage=True):
            settings.set("StartMenu", on)
            fail = None if has_target else OSError("no pythonw.exe")
            with mock.patch.object(startup, "can_manage", lambda: manage), \
                    mock.patch.object(startup, "enabled", lambda: False), \
                    mock.patch.object(sc, "target", side_effect=fail, return_value=("x", "y")):
                win = sw.SettingsWindow.show()
                try:
                    return (bool(sw.u.IsWindowEnabled(win.controls[sw.ID_START_MENU])), win.checked(sw.ID_START_MENU),
                            [rect(win.controls[c]).top for c in (sw.ID_STARTUP, sw.ID_START_MENU, sw.ID_ADVANCED)])
                finally:
                    sw.SettingsWindow.close_open()

        def rect(h):
            r = ctypes.wintypes.RECT()
            sw.u.GetWindowRect(h, ctypes.byref(r))
            return r

        enabled, ticked, tops = dialog(False, True)
        self.assertEqual((enabled, ticked), (True, False))
        self.assertTrue(tops[0] < tops[1] < tops[2])
        self.assertEqual(dialog(False, False)[:2], (False, False))   # off with nothing to start: greyed
        self.assertEqual(dialog(True, False)[:2], (True, True))      # on: can still be turned off
        self.assertEqual(dialog(False, True, manage=False)[:2], (False, False))   # test mode

    def test_a_line_above_show_advanced(self):
        # as DisplayDesktop's: an etched line, as wide as the rows, centered in the gap above Show Advanced
        def rect(h):
            r = ctypes.wintypes.RECT()
            sw.u.GetWindowRect(h, ctypes.byref(r))
            return r
        with mock.patch.object(startup, "enabled", lambda: False):
            win = sw.SettingsWindow.show()
        try:
            # (menu: the last option row above the line, Invert Mouse Clicks since it came: Add To Start Menu before)
            line, menu, adv, keys = (rect(win.controls[c]) for c in (sw.ID_RULE_ADVANCED, sw.ID_CLICKS,
                                                                     sw.ID_ADVANCED, sw.ID_KEYS))
            self.assertEqual(sw.u.GetWindowLongW(win.controls[sw.ID_RULE_ADVANCED], -16) & 0x1F, sw.SS_ETCHEDHORZ)
            self.assertEqual((line.left, line.bottom - line.top), (menu.left, 2))
            self.assertLessEqual(keys.right - line.right, 2, "as wide as the rows (an etched line draws 2 px short)")
            self.assertLessEqual(line.right, keys.right)
            self.assertLessEqual(menu.bottom, line.top)
            self.assertLessEqual(line.bottom, adv.top)
            self.assertLessEqual(abs((line.top - menu.bottom) - (adv.top - line.bottom)), 1, "in the middle")
            self.assertNotIn(sw.ID_RULE_ADVANCED, sw.IN_BOX, "shown with Advanced hidden too")
        finally:
            sw.SettingsWindow.close_open()

    def test_checkbox_shows_the_result(self):
        sc = self.sc
        with mock.patch.object(startup, "enabled", lambda: False):
            win = sw.SettingsWindow.show()
        try:
            for on, result in ((True, True), (False, False), (True, False)):
                with mock.patch.object(sc, "set_enabled", return_value=result) as set_enabled:
                    win._check(sw.ID_START_MENU, on)                  # as the click leaves it
                    win._on_message(n.WM_COMMAND, sw.ID_START_MENU, 0)
                set_enabled.assert_called_once_with(on)
                self.assertIs(win.checked(sw.ID_START_MENU), result)
            settings.set("StartMenu", True)
            win.refresh_options()
            self.assertTrue(win.checked(sw.ID_START_MENU))
        finally:
            sw.SettingsWindow.close_open()


class SettingsFlagsTest(unittest.TestCase):
    def test_start_menu_off_by_default_stored_only_when_on(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            try:
                self.assertIs(settings.get("StartMenu"), False)
                settings.set("StartMenu", True)
                settings.forget()
                self.assertIs(settings.get("StartMenu"), True)
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(f.read().split(), ['{', '"StartMenu":', 'true', '}'])
                settings.set("StartMenu", False)
                self.assertFalse(os.path.exists(settings.path()))
            finally:
                settings.forget()

    def test_fast_input_off_by_default_stored_only_when_on(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            try:
                self.assertIs(settings.get("FastInput"), False)
                settings.set("FastInput", True)
                settings.forget()
                self.assertIs(settings.get("FastInput"), True)
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(f.read().split(), ['{', '"FastInput":', 'true', '}'])
                settings.set("FastInput", False)
                self.assertFalse(os.path.exists(settings.path()))   # all defaults = no file
            finally:
                settings.forget()

    def test_show_advanced_kept_with_mice(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": d}):
            settings.forget()
            try:
                settings.set("ShowAdvanced", True)
                settings.save({"A"}, False)
                settings.forget()
                self.assertTrue(settings.get("ShowAdvanced"))
                self.assertEqual(settings.load(), ({"A"}, False))
            finally:
                settings.forget()


if __name__ == "__main__":
    unittest.main()
