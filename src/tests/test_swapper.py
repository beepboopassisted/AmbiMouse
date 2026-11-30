import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import datafolder, mice, settings  # noqa: E402
from src.swapper import LEFT, RIGHT, Swapper  # noqa: E402

A, B = "HID\\MOUSE_A\\1", "HID\\MOUSE_B\\1"


def click(s, device, button, t=0):
    """Hook then raw input for a down+up; returns what gets sent (None = passed through)."""
    out = []
    for down in (True, False):
        swallow, now = s.hook(button, down, t)
        if swallow:
            out += now + s.raw(device, button, down, t)
        else:
            out.append(None)
    return out


def click_raw_first(s, device, button, t=0):
    """Raw input then hook (what physical mice do)."""
    out = []
    for down in (True, False):
        out += s.raw(device, button, down, t)
        swallow, now = s.hook(button, down, t)
        out += now if swallow else [None]
    return out


class SwapperTest(unittest.TestCase):
    def setUp(self):
        self.s = Swapper(timeout_ms=150)
        self.s.inverted = {B}

    def test_idle_passes_through(self):
        self.s.inverted = set()
        self.assertEqual(click(self.s, A, LEFT), [None, None])

    def test_paused_passes_through(self):
        self.s.paused = True
        self.assertEqual(click(self.s, B, LEFT), [None, None])

    def test_normal_mouse_unchanged(self):
        self.assertEqual(click(self.s, A, LEFT), [(LEFT, True), (LEFT, False)])
        self.assertEqual(click(self.s, A, RIGHT), [(RIGHT, True), (RIGHT, False)])

    def test_inverted_mouse_swapped(self):
        self.assertEqual(click(self.s, B, LEFT), [(RIGHT, True), (RIGHT, False)])
        self.assertEqual(click(self.s, B, RIGHT), [(LEFT, True), (LEFT, False)])

    def test_click_without_moving_uses_its_own_device(self):
        self.s.moved(A)
        self.assertEqual(click(self.s, B, LEFT), [(RIGHT, True), (RIGHT, False)])

    def test_raw_first_resolved_by_hook(self):
        self.s.moved(A)
        self.assertEqual(click_raw_first(self.s, B, LEFT), [(RIGHT, True), (RIGHT, False)])
        self.assertEqual(click_raw_first(self.s, A, LEFT), [(LEFT, True), (LEFT, False)])
        self.assertFalse(self.s.pending or self.s.early)

    def test_raw_first_idle_passes_and_is_dropped(self):
        self.s.inverted = set()
        self.assertEqual(click_raw_first(self.s, B, LEFT), [None, None])
        self.assertFalse(self.s.early)

    def test_stale_early_raw_ignored(self):
        self.s.raw(B, LEFT, True, 0)
        self.s.moved(A)
        self.assertEqual(self.s.hook(LEFT, True, 500), (True, []))
        self.assertEqual(self.s.expire(650), [(LEFT, True)])

    def test_up_follows_down_after_toggle(self):
        self.assertTrue(self.s.hook(LEFT, True, 0)[0])
        self.assertEqual(self.s.raw(B, LEFT, True), [(RIGHT, True)])
        self.s.inverted = set()
        self.s.paused = True
        self.assertTrue(self.s.hook(LEFT, False, 0)[0])
        self.assertEqual(self.s.raw(B, LEFT, False), [(RIGHT, False)])
        self.assertEqual(self.s.held, [])

    def test_unmatched_raw_ignored(self):
        self.assertEqual(self.s.raw(B, LEFT, True), [])
        self.assertEqual(self.s.last_device, B)

    def test_expire_uses_last_device(self):
        self.s.moved(B)
        self.s.hook(LEFT, True, 0)
        self.assertEqual(self.s.expire(100), [])
        self.assertEqual(self.s.expire(150), [(RIGHT, True)])
        self.assertFalse(self.s.pending)

    def test_skipped_pending_resolved_in_order(self):
        self.s.moved(A)
        self.s.hook(LEFT, True, 0)
        self.s.hook(RIGHT, True, 0)
        self.assertEqual(self.s.raw(B, RIGHT, True), [(LEFT, True), (LEFT, True)])   # (older: the mouse before, A)

    def test_flush_releases_held(self):
        self.s.hook(LEFT, True, 0)
        self.s.raw(B, LEFT, True)
        self.s.hook(RIGHT, True, 0)
        self.s.moved(A)
        self.assertEqual(self.s.flush(), [(RIGHT, True), (RIGHT, False), (RIGHT, False)])

    def test_order_kept_while_pending(self):
        self.s.inverted = {B}
        self.s.hook(LEFT, True, 0)
        self.s.inverted = set()
        self.assertTrue(self.s.hook(RIGHT, True, 0)[0])


class PassThroughTest(unittest.TestCase):
    """Raw input first: an unswapped mouse's click passes untouched (no copy sent) when nothing is ahead of it."""

    def setUp(self):
        self.s = Swapper()
        self.s.inverted = {A}

    def raw_first(self, device, button, down, can_pass=True):
        self.s.raw(device, button, down, 0)
        return self.s.hook(button, down, 0, can_pass)

    def test_unswapped_click_passes(self):
        self.assertEqual(self.raw_first(B, LEFT, True), (False, []))
        self.assertEqual(len(self.s.held), 1)                       # (still known: its up must match)
        self.assertEqual(self.raw_first(B, LEFT, False), (False, []))
        self.assertEqual(self.s.held, [])

    def test_not_when_something_is_ahead(self):
        self.assertEqual(self.raw_first(B, LEFT, True, can_pass=False), (True, [(LEFT, True)]))
        self.assertEqual(self.raw_first(B, LEFT, False, can_pass=False), (True, [(LEFT, False)]))

    def test_swapped_mouse_still_sends_the_other_button(self):
        self.assertEqual(self.raw_first(A, LEFT, True), (True, [(RIGHT, True)]))
        self.assertEqual(self.raw_first(A, LEFT, False), (True, [(RIGHT, False)]))

    def test_swapped_mid_click_its_up_still_passes(self):
        self.raw_first(B, LEFT, True)
        self.s.inverted.add(B)
        self.assertEqual(self.raw_first(B, LEFT, False), (False, []))   # (the up matches the down it let through)
        self.assertEqual(self.s.held, [])

    def test_hook_first_still_waits(self):
        self.assertEqual(self.s.hook(LEFT, True, 0, True), (True, []))  # (mouse unknown yet: held back)
        self.assertEqual(self.s.raw(B, LEFT, True, 0), [(LEFT, True)])

    def test_older_pending_click_means_a_copy(self):
        self.s.hook(RIGHT, True, 0, True)                                # pending, mouse unknown
        self.assertEqual(self.raw_first(B, LEFT, True), (True, [(RIGHT, True), (LEFT, True)]))

    def test_a_lost_up_is_released_first(self):
        self.raw_first(B, LEFT, True)
        self.s.inverted.add(B)                                           # another down of B: the first one's up
        self.assertEqual(self.raw_first(B, LEFT, True), (True, [(LEFT, False), (RIGHT, True)]))   # never came


class MiceTest(unittest.TestCase):
    def test_instance_id(self):
        path = "\\\\?\\HID#VID_AAAA&PID_0001&MI_01#8&abc&0&0000#{378de44c-56ef-11d1-bc8c-00a0c91405dd}"
        self.assertEqual(mice.instance_id(path), "HID\\VID_AAAA&PID_0001&MI_01\\8&ABC&0&0000")

    def test_generic_names(self):
        for name in ("HID-compliant mouse", "USB Composite Device", "Bluetooth LE Device aabbccddeeff",
                     "Bluetooth LE Service {00001812-0000-1000-8000-00805f9b34fb}"):
            self.assertTrue(mice.is_generic(name), name)
        for name in ("Desk Mouse", "Bluetooth Mouse 3"):
            self.assertFalse(mice.is_generic(name), name)

    def test_labels(self):
        got = mice.label_all([("1", "Desk Mouse"), ("2", "Desk Mouse"), ("3", "")])
        self.assertEqual(got, [("1", "Desk Mouse"), ("2", "Desk Mouse 2"), ("3", "Mouse")])


class SettingsTest(unittest.TestCase):
    def test_round_trip_and_damaged(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["AMBIMOUSE_DATA"] = d
            settings.forget()
            try:
                self.assertEqual(settings.load(), (set(), False))
                self.assertFalse(os.path.exists(settings.path()))      # all defaults = no file
                settings.save({"x\\a"}, True)
                settings.set("ShowAdvanced", True)
                settings.forget()
                self.assertEqual(settings.load(), ({"X\\A"}, True))
                self.assertTrue(settings.get("ShowAdvanced"))
                with open(settings.path(), encoding="utf-8") as f:
                    self.assertEqual(json.load(f), {"Inverted": ["X\\A"], "Paused": True, "ShowAdvanced": True})
                settings.save(set(), False)
                settings.set("ShowAdvanced", False)
                self.assertFalse(os.path.exists(settings.path()))
                with open(settings.path(), "w") as f:
                    f.write("[1")
                settings.forget()
                self.assertEqual(settings.load(), (set(), False))
            finally:
                del os.environ["AMBIMOUSE_DATA"]
                settings.forget()


class JsonLoadsTest(unittest.TestCase):
    """datafolder._loads (json's C scanner without importing json) = json.loads: same results, same errors."""
    VALID = ['{"Inverted": ["HID\\\\MOUSE_A\\\\1"], "Paused": true}', ' \t\r\n{}\n ', '[1, -2.5e3, null, false]',
             '"\\u00e9\\/\\n\\"x"', '{"a": 1, "a": 2}', '[NaN, Infinity, -Infinity]', '{"k": {"n": [[], {}]}}', '0']
    INVALID = ['', ' ', '{', '{"a": }', '{"a": 1} x', '["\\q"]', '[1,]', "{'a': 1}", '"tab\there"', '{} {}', 'tru']

    def test_same_as_json(self):
        for text in self.VALID:
            got, want = datafolder._loads(text), json.loads(text)
            self.assertEqual(repr(got), repr(want), text)
        for text in self.INVALID:
            with self.assertRaises(json.JSONDecodeError, msg=text) as cm:
                json.loads(text)
            with self.assertRaises(json.JSONDecodeError, msg=text) as mine:
                datafolder._loads(text)
            self.assertEqual(str(mine.exception), str(cm.exception), text)

    def test_deep_nesting_is_damaged(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "settings.json")
            with open(p, "w") as f:
                f.write("[" * 100000)
            with self.assertRaises(ValueError):
                datafolder.read_file(p)
            self.assertEqual(datafolder.unreadable_in(d), [("settings.json", "Damaged")])

    def test_without_json_loaded(self):
        # under the app's flags, json not imported yet (the C scanner alone raises SystemError on 3.10 there)
        import subprocess
        from src import startup
        repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        code = ("import sys, os; sys.path.insert(0, sys.argv[1]); from src import datafolder as d, settings; "
                "print('json' in sys.modules)\n"
                "try:\n d._loads('{\"a\": }')\nexcept Exception as e:\n print(type(e).__module__, type(e).__name__, e)\n"
                "p = os.path.join(os.environ['AMBIMOUSE_DATA'], 'settings.json')\n"
                "for text in ('{\"Inverted\": [\"A\"', '[' * 100000):\n"
                " open(p, 'w').write(text); settings.forget(); print(settings.load(), settings.get('FastInput'))\n")
        with tempfile.TemporaryDirectory() as data:
            out = subprocess.run([sys.executable] + startup.FLAGS.split() + ["-c", code, repo],
                                 capture_output=True, text=True, env=dict(os.environ, AMBIMOUSE_DATA=data))
        self.assertEqual(out.returncode, 0, out.stderr)
        with self.assertRaises(json.JSONDecodeError) as cm:
            json.loads('{"a": }')
        self.assertEqual(out.stdout.splitlines(), ["False", f"json.decoder JSONDecodeError {cm.exception}",
                                                   "(set(), False) False", "(set(), False) False"])

    def test_bom_stripped_once(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            with open(p, "wb") as f:
                f.write(b'\xef\xbb\xbf{"a": "\xc3\xa9"}')
            self.assertEqual(datafolder.read_file(p), {"a": "\u00e9"})
            with open(p, "wb") as f:
                f.write(b'\xef\xbb\xbf\xef\xbb\xbf{}')
            with self.assertRaises(ValueError):
                datafolder.read_file(p)


class DataFolderTest(unittest.TestCase):
    """move_to and its checks on temp folders; the registry is never touched (_store patched)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.old = os.path.join(self.root, "old")
        os.makedirs(self.old)
        self.stored = []
        self.env = os.environ.pop("AMBIMOUSE_DATA", None)
        self.patches = [mock.patch.object(datafolder, "_store", self.stored.append),
                        mock.patch.object(datafolder, "chosen_folder", lambda: None),
                        mock.patch.object(datafolder, "default_folder", lambda: os.path.join(self.root, "default")),
                        mock.patch.object(datafolder, "_in_use", self.old),
                        mock.patch.object(datafolder, "unreachable", None)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        if self.env is not None:
            os.environ["AMBIMOUSE_DATA"] = self.env
        self.tmp.cleanup()

    def write(self, folder, text):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, folder):
        with open(os.path.join(folder, "settings.json"), encoding="utf-8") as f:
            return f.read()

    def test_problem(self):
        self.assertIsNone(datafolder.problem(self.root))
        self.assertIsNotNone(datafolder.problem("relative\\x"))
        self.assertIsNotNone(datafolder.problem("%NO_SUCH_VARIABLE_X%\\x"))
        self.write(self.old, "{}")
        self.assertIsNotNone(datafolder.problem(os.path.join(self.old, "settings.json")))

    def test_has_data_and_unreadable(self):
        new = os.path.join(self.root, "new")
        self.assertFalse(datafolder.has_data(new))
        self.write(new, "[1")
        self.assertFalse(datafolder.has_data(new))
        self.assertEqual(datafolder.unreadable_in(new), [("settings.json", "Damaged")])
        self.write(new, '{"Paused": true}')
        self.assertTrue(datafolder.has_data(new))
        self.assertEqual(datafolder.unreadable_in(new), [])

    def test_move_copies_and_cleans_old(self):
        self.write(self.old, '{"Paused": true}')
        new = os.path.join(self.root, "a", "b")
        seen = []
        self.assertEqual(datafolder.move_to(new, seen.append), new)
        self.assertEqual(self.read(new), '{"Paused": true}')
        self.assertEqual(seen, [new])
        self.assertFalse(os.path.exists(self.old))             # emptied old folder removed
        self.assertEqual(datafolder.current(), new)
        self.assertEqual(self.stored, [new])
        self.assertEqual(sorted(os.listdir(new)), ["settings.json"])

    def test_move_replaces_target_settings(self):
        self.write(self.old, '{"Paused": true}')
        new = os.path.join(self.root, "new")
        self.write(new, '{"Inverted": ["X"]}')
        with open(os.path.join(new, "other.txt"), "w") as f:
            f.write("kept")
        datafolder.move_to(new)
        self.assertEqual(self.read(new), '{"Paused": true}')
        self.assertEqual(sorted(os.listdir(new)), ["other.txt", "settings.json"])

    def test_keep_new_copies_nothing(self):
        self.write(self.old, '{"Paused": true}')
        new = os.path.join(self.root, "new")
        self.write(new, '{"Inverted": ["X"]}')
        datafolder.move_to(new, keep_new=True)
        self.assertEqual(self.read(new), '{"Inverted": ["X"]}')
        self.assertFalse(os.path.exists(os.path.join(self.old, "settings.json")))

    def test_old_without_settings_removes_targets(self):
        new = os.path.join(self.root, "new")
        self.write(new, '{"Inverted": ["X"]}')
        datafolder.move_to(new)
        self.assertFalse(os.path.exists(os.path.join(new, "settings.json")))

    def test_damaged_old_file_stays(self):
        self.write(self.old, "[1")
        new = os.path.join(self.root, "new")
        datafolder.move_to(new)
        self.assertEqual(self.read(self.old), "[1")
        self.assertFalse(os.path.exists(os.path.join(new, "settings.json")))

    def test_failure_rolls_back(self):
        self.write(self.old, '{"Paused": true}')
        new = os.path.join(self.root, "x", "new")
        with mock.patch("shutil.copy2", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                datafolder.move_to(new)
        self.assertFalse(os.path.exists(os.path.join(self.root, "x")))   # made folders removed again
        self.assertEqual(self.read(self.old), '{"Paused": true}')
        self.assertEqual(datafolder.current(), self.old)
        self.assertEqual(self.stored, [])

    def test_same_folder_only_stores_choice(self):
        self.write(self.old, '{"Paused": true}')
        datafolder.move_to(self.old + "\\")
        self.assertEqual(self.read(self.old), '{"Paused": true}')
        self.assertEqual(self.stored, [os.path.normpath(self.old)])

    def test_test_mode_refuses(self):
        with mock.patch.dict(os.environ, {"AMBIMOUSE_DATA": self.root}):
            with self.assertRaises(OSError):
                datafolder.move_to(os.path.join(self.root, "new"))

    def test_shown(self):
        with mock.patch.dict(os.environ, {"APPDATA": self.root}):
            self.assertEqual(datafolder.shown(os.path.join(self.root, "AmbiMouse")), "%APPDATA%\\AmbiMouse")
            self.assertTrue(datafolder.same("%APPDATA%\\AmbiMouse", os.path.join(self.root, "ambimouse")))


if __name__ == "__main__":
    unittest.main()
