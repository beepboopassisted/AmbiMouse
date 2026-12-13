# AmbiMouse launcher (pythonw: no console). Any error before the tray exists is shown in a box, never lost: the
# Python version first, then the app's modules imported inside a try (an import-time error too), then src.app.main
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _box(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "AmbiMouse", 0x10)  # (MB_ICONERROR; native may not load)
    except Exception:  # noqa: BLE001 - not Windows: the console
        print(text, file=sys.stderr)


if sys.version_info < (3, 10):
    _box("AmbiMouse needs Python 3.10 or newer.")
    raise SystemExit(1)
try:
    from src.app import main
except Exception:  # noqa: BLE001
    import traceback
    _box("AmbiMouse stopped:\n\n" + traceback.format_exc())
    raise SystemExit(1)

raise SystemExit(main())
