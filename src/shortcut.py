import ctypes
import os
import sys
from ctypes import wintypes as w

from . import settings, startup
from . import native as n

# Start menu shortcut while "Add To Start Menu" is on (each start rewrites a missing/outdated one); never in test mode.
# The same code writes the Startup-folder shortcut of Start With Windows (startup.py passes its own lnk and target).
# Target = this Python's pythonw.exe (never the .pyw: the Start menu may not list a shortcut to a document), else
# pyw.exe -3 from a PATH folder; a fixed AppUserModelID, or the Start menu keeps a stale cached entry
NAME = "AmbiMouse"
APP_ID = "AmbiMouse.App"
DESCRIPTION = "Swap mouse buttons on the mice you pick"
REPO_DIR = os.path.dirname(startup.LAUNCHER)
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
CSIDL_PROGRAMS = 0x0002
SHCNE_CREATE, SHCNE_DELETE, SHCNE_UPDATEDIR, SHCNE_UPDATEITEM = 0x2, 0x4, 0x1000, 0x2000
SHCNF_PATHW, SHCNF_FLUSH = 0x5, 0x1000

ole32 = ctypes.WinDLL("ole32")
P = ctypes.POINTER
n._sig(n.shell32.SHChangeNotify, None, ctypes.c_long, w.UINT, w.LPCWSTR, ctypes.c_void_p)
n._sig(ole32.CoInitializeEx, ctypes.c_long, ctypes.c_void_p, w.DWORD)
n._sig(ole32.CoUninitialize, None)
n._sig(ole32.CoCreateInstance, ctypes.c_long, P(n.GUID), ctypes.c_void_p, w.DWORD, P(n.GUID), P(ctypes.c_void_p))
n._sig(ole32.PropVariantClear, ctypes.c_long, ctypes.c_void_p)
shlwapi = ctypes.WinDLL("shlwapi")
n._sig(shlwapi.AssocQueryStringW, ctypes.c_long, w.DWORD, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.LPWSTR, P(w.DWORD))
ASSOCSTR_COMMAND = 1
OPENERS = ("pyw.exe", "pythonw.exe")

COINIT_APARTMENTTHREADED, RPC_E_CHANGED_MODE = 0x2, -2147417850
CLSCTX_INPROC_SERVER, VT_LPWSTR, STGM_READ, SLGP_RAWPATH = 0x1, 31, 0, 0x4
CLSID_ShellLink = "00021401-0000-0000-C000-000000000046"
IID_IShellLinkW = "000214F9-0000-0000-C000-000000000046"
IID_IPersistFile = "0000010B-0000-0000-C000-000000000046"
IID_IPropertyStore = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
PKEY_AppUserModel_ID = ("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3", 5)
# vtable slots
_QI, _RELEASE = 0, 2
_SL_GET_PATH, _SL_SET_DESCRIPTION, _SL_GET_WORKING_DIR, _SL_SET_WORKING_DIR = 3, 7, 8, 9
_SL_GET_ARGUMENTS, _SL_SET_ARGUMENTS, _SL_GET_ICON, _SL_SET_ICON, _SL_SET_PATH = 10, 11, 16, 17, 20
_PF_LOAD, _PF_SAVE = 5, 6
_PS_GET_VALUE, _PS_SET_VALUE, _PS_COMMIT = 5, 6, 7


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", n.GUID), ("pid", w.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", w.USHORT), ("r1", w.USHORT), ("r2", w.USHORT), ("r3", w.USHORT),
                ("ptr", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


def _call(obj, slot, *args):   # COM method `slot` of obj; args are (ctype, value) pairs
    vtbl = ctypes.cast(obj, P(P(ctypes.c_void_p)))[0]
    hr = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *(t for t, _ in args))(vtbl[slot])(
        obj, *(v for _, v in args))
    if hr < 0:
        raise OSError(f"COM call failed (0x{hr & 0xFFFFFFFF:08X})")


def _release(obj):
    if obj:
        vtbl = ctypes.cast(obj, P(P(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(vtbl[_RELEASE])(obj)


def _query(obj, iid):
    out = ctypes.c_void_p()
    _call(obj, _QI, (P(n.GUID), ctypes.byref(n.guid(iid))), (P(ctypes.c_void_p), ctypes.byref(out)))
    return out


def _app_id_key():
    return PROPERTYKEY(n.guid(PKEY_AppUserModel_ID[0]), PKEY_AppUserModel_ID[1])


class Com:   # COM on this thread for a with-block
    def __enter__(self):
        hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        self.owned = hr >= 0
        if hr < 0 and hr != RPC_E_CHANGED_MODE:
            raise OSError("COM could not be initialized")
        return self

    def __exit__(self, *exc):
        if self.owned:
            ole32.CoUninitialize()


def _shell_link():
    link = ctypes.c_void_p()
    if ole32.CoCreateInstance(ctypes.byref(n.guid(CLSID_ShellLink)), None, CLSCTX_INPROC_SERVER,
                              ctypes.byref(n.guid(IID_IShellLinkW)), ctypes.byref(link)) < 0:
        raise OSError("ShellLink not available")
    return link


def write_link(lnk, exe, args, work_dir, icon, desc, app_id):   # overwrites; OSError on failure
    s = w.LPCWSTR
    with Com():
        link = _shell_link()
        store = persist = ctypes.c_void_p()
        try:
            _call(link, _SL_SET_PATH, (s, exe))
            _call(link, _SL_SET_ARGUMENTS, (s, args))
            _call(link, _SL_SET_WORKING_DIR, (s, work_dir))
            _call(link, _SL_SET_ICON, (s, icon), (ctypes.c_int, 0))
            _call(link, _SL_SET_DESCRIPTION, (s, desc))
            store = _query(link, IID_IPropertyStore)
            text = ctypes.create_unicode_buffer(app_id)   # (SetValue copies it)
            pv = PROPVARIANT(vt=VT_LPWSTR, ptr=ctypes.cast(text, ctypes.c_void_p))
            key = _app_id_key()
            _call(store, _PS_SET_VALUE, (P(PROPERTYKEY), ctypes.byref(key)), (P(PROPVARIANT), ctypes.byref(pv)))
            _call(store, _PS_COMMIT)
            persist = _query(link, IID_IPersistFile)
            _call(persist, _PF_SAVE, (s, lnk), (ctypes.c_int, 1))
        finally:
            _release(persist)
            _release(store)
            _release(link)


def read_link(lnk):   # {exe, args, work_dir, icon (variables expanded), app_id ("" = none)}; OSError if unreadable
    with Com():
        link = _shell_link()
        store = persist = ctypes.c_void_p()
        try:
            persist = _query(link, IID_IPersistFile)
            _call(persist, _PF_LOAD, (w.LPCWSTR, lnk), (w.DWORD, STGM_READ))
            size = 32768
            buf = ctypes.create_unicode_buffer(size)
            out = {}
            _call(link, _SL_GET_PATH, (ctypes.c_void_p, ctypes.addressof(buf)), (ctypes.c_int, size),
                  (ctypes.c_void_p, None), (w.DWORD, SLGP_RAWPATH))
            out["exe"] = buf.value
            _call(link, _SL_GET_ARGUMENTS, (ctypes.c_void_p, ctypes.addressof(buf)), (ctypes.c_int, size))
            out["args"] = buf.value
            _call(link, _SL_GET_WORKING_DIR, (ctypes.c_void_p, ctypes.addressof(buf)), (ctypes.c_int, size))
            out["work_dir"] = buf.value
            index = ctypes.c_int()
            _call(link, _SL_GET_ICON, (ctypes.c_void_p, ctypes.addressof(buf)), (ctypes.c_int, size),
                  (P(ctypes.c_int), ctypes.byref(index)))
            out["icon"] = buf.value
            store = _query(link, IID_IPropertyStore)
            pv, key = PROPVARIANT(), _app_id_key()
            _call(store, _PS_GET_VALUE, (P(PROPERTYKEY), ctypes.byref(key)), (P(PROPVARIANT), ctypes.byref(pv)))
            try:
                out["app_id"] = ctypes.wstring_at(pv.ptr) if pv.vt == VT_LPWSTR and pv.ptr else ""
            finally:
                ole32.PropVariantClear(ctypes.byref(pv))
            for k in ("exe", "work_dir", "icon"):
                out[k] = os.path.expandvars(out[k])
            return out
        finally:
            _release(persist)
            _release(store)
            _release(link)


def programs_dir():   # the user's Start menu "Programs" folder
    return n.shell_folder(CSIDL_PROGRAMS)


def path():
    return os.path.join(programs_dir(), NAME + ".lnk")


def exists(lnk=None):
    try:
        return os.path.isfile(lnk or path())
    except OSError:
        return False


def args():
    return f'{startup.FLAGS} "{startup.LAUNCHER}"'


def target():   # (exe, arguments): this Python's pythonw.exe, else pyw.exe -3 on PATH; neither = OSError
    exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "pythonw.exe")
    if os.path.isfile(exe):
        return exe, args()
    if os.path.basename(sys.executable).lower() == "pythonw.exe":
        return os.path.abspath(sys.executable), args()
    launcher = _launcher()
    if launcher:
        return launcher, "-3 " + args()
    raise OSError("no pythonw.exe for this Python")


def pyw_opener():   # the windowless Python that opens a .pyw (its "open" command), else None
    size = w.DWORD(1024)
    buf = ctypes.create_unicode_buffer(size.value)
    if shlwapi.AssocQueryStringW(0, ASSOCSTR_COMMAND, ".pyw", "open", buf, ctypes.byref(size)) < 0:
        return None
    cmd = os.path.expandvars(buf.value.strip())
    exe = cmd[1:].split('"', 1)[0] if cmd.startswith('"') else cmd.split(" ", 1)[0]
    if os.path.basename(exe).lower() in OPENERS and os.path.isabs(exe) and os.path.isfile(exe):
        return exe
    return None


def _launcher():   # pyw.exe in a PATH folder with a drive or UNC root (never the current or a relative folder)
    for d in os.environ.get("PATH", "").split(os.pathsep):
        d = d.strip().strip('"')
        if d and os.path.isabs(d) and os.path.splitdrive(d)[0]:
            p = os.path.join(d, "pyw.exe")
            if os.path.isfile(p):
                return os.path.abspath(p)
    return None


def _notify(event, lnk):   # tells the shell (and so the Start menu), as installers do
    n.shell32.SHChangeNotify(event, SHCNF_PATHW | SHCNF_FLUSH, lnk, None)
    n.shell32.SHChangeNotify(SHCNE_UPDATEDIR, SHCNF_PATHW | SHCNF_FLUSH, os.path.dirname(lnk), None)


def create(lnk=None, tgt=None):   # lnk None = the Start menu one; tgt (exe, args), None = target()
    if not startup.can_manage():
        return False
    try:
        lnk = lnk or path()
        existed = os.path.isfile(lnk)
        exe, arg = tgt or target()
        write_link(lnk, exe, arg, REPO_DIR, ICON, DESCRIPTION, APP_ID)
    except OSError:
        return False
    _notify(SHCNE_UPDATEITEM if existed else SHCNE_CREATE, lnk)
    return exists(lnk)


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _same_args(got, want):   # paths in any letter case, the flags exactly
    return got == want or (os.path.normcase(got) == os.path.normcase(want) and f" {startup.FLAGS} " in f" {got} ")


def is_current(lnk=None, tgt=None):   # exists and is what create(lnk, tgt) writes; an unreadable one is outdated
    try:
        got = read_link(lnk or path())
        exe, arg = tgt or target()
    except OSError:
        return False
    return (_same_path(got["exe"], exe) and _same_args(got["args"], arg) and _same_path(got["work_dir"], REPO_DIR)
            and _same_path(got["icon"], ICON) and got["app_id"] == APP_ID)


def remove(lnk=None):   # True if none is left
    if not startup.can_manage():
        return not exists(lnk)
    try:
        lnk = lnk or path()
        os.remove(lnk)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    _notify(SHCNE_DELETE, lnk)
    return not exists(lnk)


def set_enabled(on):   # the setting, then the shortcut added (or rewritten) / removed; whether one exists now
    if not startup.can_manage():
        return exists()
    if on:
        try:
            target()
        except OSError:
            return exists()   # (no windowless Python: never turned on; one already there is left)
    settings.set("StartMenu", on)
    try:
        if on:
            return is_current() or create()
        remove()
    except Exception:
        pass
    return exists()


def ensure():   # at start while on: added if missing, rewritten if outdated; "added" / "updated" / ""; never raises
    try:
        if not startup.can_manage() or not settings.get("StartMenu"):
            return ""
        if not exists():
            return "added" if create() else ""
        if not is_current():
            return "updated" if create() else ""
    except Exception:
        pass
    return ""
