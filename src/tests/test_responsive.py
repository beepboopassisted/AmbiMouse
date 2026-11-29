"""The mouse hook's thread is never power-throttled (Windows 11's Efficiency mode stalled every mouse event,
moves included, after a long idle) and runs at high priority."""
import ast
import inspect
import os
import subprocess
import sys
import textwrap
import unittest
from unittest import mock

from src import native as n
from src import tray

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class KeepResponsive(unittest.TestCase):
    def test_the_calls(self):
        with mock.patch.object(n.kernel32, "SetProcessInformation", return_value=1) as info, \
                mock.patch.object(n.kernel32, "SetThreadPriority", return_value=1) as prio, \
                mock.patch.object(n.kernel32, "GetCurrentThread", return_value=0x77):
            self.assertEqual(n.keep_responsive(), (True, True))
        proc, cls, state, size = info.call_args.args
        self.assertEqual((proc, cls, size), (-1, n.ProcessPowerThrottling, 12))
        st = state._obj
        self.assertEqual((st.Version, st.ControlMask, st.StateMask), (1, 1, 0), "execution speed: never throttled")
        prio.assert_called_once_with(0x77, n.THREAD_PRIORITY_HIGHEST)

    def test_a_failure_is_never_fatal(self):
        with mock.patch.object(n.kernel32, "SetProcessInformation", side_effect=OSError("refused")):
            self.assertEqual(n.keep_responsive(), (False, False))
        with mock.patch.object(n.kernel32, "SetProcessInformation", return_value=0), \
                mock.patch.object(n.kernel32, "SetThreadPriority", return_value=0):
            self.assertEqual(n.keep_responsive(), (False, False))

    def test_really_takes_effect(self):
        """In a child process: Windows reports throttling off and the thread's priority highest afterwards."""
        code = textwrap.dedent("""
            import ctypes, sys
            from ctypes import wintypes as w
            sys.path.insert(0, '.')
            from src import native as n
            print(n.keep_responsive())
            k = ctypes.WinDLL('kernel32')
            k.GetProcessInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
            s = n.PROCESS_POWER_THROTTLING_STATE(1, 0, 0)
            print(bool(k.GetProcessInformation(w.HANDLE(-1), 4, ctypes.byref(s), ctypes.sizeof(s))),
                  s.ControlMask, s.StateMask)
            k.GetThreadPriority.argtypes = [w.HANDLE]
            k.GetCurrentThread.restype = w.HANDLE
            print(k.GetThreadPriority(k.GetCurrentThread()))
        """)
        out = subprocess.run([sys.executable, "-B", "-c", code], cwd=REPO, capture_output=True, text=True,
                             timeout=60, creationflags=0x08000000)
        self.assertEqual(out.stderr, "")
        self.assertEqual(out.stdout.split("\n")[:3], ["(True, True)", "True 1 0", "2"])

    def test_done_at_start_before_the_hook_exists(self):
        tree = ast.parse(textwrap.dedent(inspect.getsource(tray.main)))
        calls = [ast.unparse(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)]
        self.assertIn("n.keep_responsive", calls, "a call, not text in a comment")
        self.assertLess(calls.index("n.keep_responsive"), calls.index("TrayApp"),
                        "on the thread that installs the hook, before it does")


if __name__ == "__main__":
    unittest.main()
