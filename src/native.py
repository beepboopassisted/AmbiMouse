import ctypes
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_ENDSESSION = 0x0016
WM_NULL = 0x0000
WM_TIMER = 0x0113
WM_COMMAND = 0x0111
WM_INPUT_DEVICE_CHANGE = 0x00FE
WM_INPUT = 0x00FF
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x020B, 0x020C
WM_MOUSEHWHEEL = 0x020E
WM_APP = 0x8000

WH_MOUSE_LL = 14
WH_KEYBOARD_LL = 13
LLMHF_INJECTED = 0x1
LLMHF_LOWER_IL_INJECTED = 0x2
LLKHF_EXTENDED, LLKHF_LOWER_IL_INJECTED, LLKHF_INJECTED, LLKHF_UP = 0x1, 0x2, 0x10, 0x80

RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1
RI_KEY_BREAK = 0x1
RIDEV_REMOVE = 0x1
RIDEV_INPUTSINK = 0x100
RIDEV_DEVNOTIFY = 0x2000
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RI_MOUSE_LEFT_DOWN, RI_MOUSE_LEFT_UP = 0x1, 0x2
RI_MOUSE_RIGHT_DOWN, RI_MOUSE_RIGHT_UP = 0x4, 0x8
RI_MOUSE_BUTTON_4_DOWN, RI_MOUSE_BUTTON_4_UP = 0x40, 0x80     # Back (XBUTTON1)
RI_MOUSE_BUTTON_5_DOWN, RI_MOUSE_BUTTON_5_UP = 0x100, 0x200   # Forward (XBUTTON2)
RI_MOUSE_WHEEL, RI_MOUSE_HWHEEL = 0x400, 0x800   # (raw input of a wheel / tilt: a move to us)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x2, 0x4
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x8, 0x10
MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP = 0x80, 0x100
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x800, 0x1000
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4

MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
ERROR_ALREADY_EXISTS = 183
SM_REMOTESESSION = 0x1000


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _INPUTUNION)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD), ("hDevice", w.HANDLE), ("wParam", w.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    # usFlags, then the 4-aligned union {ulButtons; {usButtonFlags, usButtonData}} at offset 4
    _fields_ = [("usFlags", w.USHORT), ("_pad", w.USHORT), ("usButtonFlags", w.USHORT),
                ("usButtonData", w.USHORT), ("ulRawButtons", w.ULONG), ("lLastX", w.LONG),
                ("lLastY", w.LONG), ("ulExtraInformation", w.ULONG)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", w.USHORT), ("Flags", w.USHORT), ("Reserved", w.USHORT), ("VKey", w.USHORT),
                ("Message", w.UINT), ("ExtraInformation", w.ULONG)]


class _RAWDATA(ctypes.Union):
    _fields_ = [("mouse", RAWMOUSE), ("keyboard", RAWKEYBOARD)]


class RAWINPUT(ctypes.Structure):   # (48 bytes on x64: the FastInput stub reads into it)
    _anonymous_ = ("data",)
    _fields_ = [("header", RAWINPUTHEADER), ("data", _RAWDATA)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT), ("dwFlags", w.DWORD), ("hwndTarget", w.HWND)]


class RAWINPUTDEVICELIST(ctypes.Structure):
    _fields_ = [("hDevice", w.HANDLE), ("dwType", w.DWORD)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR),
                ("lpszClassName", w.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", w.BYTE * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
                ("uCallbackMessage", w.UINT), ("hIcon", w.HICON), ("szTip", w.WCHAR * 128),
                ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256),
                ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", w.HICON)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", w.BOOL), ("xHotspot", w.DWORD), ("yHotspot", w.DWORD),
                ("hbmMask", w.HBITMAP), ("hbmColor", w.HBITMAP)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", w.ULONG)]


def _sig(fn, res, *args):
    fn.restype = res
    fn.argtypes = list(args)


P = ctypes.POINTER
_sig(user32.DefWindowProcW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_sig(user32.CallNextHookEx, LRESULT, w.HANDLE, ctypes.c_int, w.WPARAM, w.LPARAM)
_sig(user32.SetWindowsHookExW, w.HANDLE, ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD)
_sig(user32.UnhookWindowsHookEx, w.BOOL, w.HANDLE)
_sig(user32.RegisterClassW, w.ATOM, P(WNDCLASSW))
_sig(user32.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_sig(user32.DestroyWindow, w.BOOL, w.HWND)
_sig(user32.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)
_sig(user32.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_sig(user32.GetMessageW, w.BOOL, P(w.MSG), w.HWND, w.UINT, w.UINT)
_sig(user32.TranslateMessage, w.BOOL, P(w.MSG))
_sig(user32.DispatchMessageW, LRESULT, P(w.MSG))
_sig(user32.PostQuitMessage, None, ctypes.c_int)
_sig(user32.SendMessageW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_sig(user32.RegisterWindowMessageW, w.UINT, w.LPCWSTR)
_sig(user32.SetTimer, ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
_sig(user32.KillTimer, w.BOOL, w.HWND, ctypes.c_size_t)
_sig(user32.SendInput, w.UINT, w.UINT, P(INPUT), ctypes.c_int)
_sig(user32.RegisterRawInputDevices, w.BOOL, P(RAWINPUTDEVICE), w.UINT, w.UINT)
_sig(user32.GetRawInputData, w.UINT, w.HANDLE, w.UINT, ctypes.c_void_p, P(w.UINT), w.UINT)
_sig(user32.GetRawInputDeviceList, w.UINT, P(RAWINPUTDEVICELIST), P(w.UINT), w.UINT)
_sig(user32.GetRawInputDeviceInfoW, w.UINT, w.HANDLE, w.UINT, ctypes.c_void_p, P(w.UINT))
_sig(user32.CreatePopupMenu, w.HMENU)
_sig(user32.AppendMenuW, w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
_sig(user32.SetMenuDefaultItem, w.BOOL, w.HMENU, w.UINT, w.UINT)
_sig(user32.TrackPopupMenu, ctypes.c_int, w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, ctypes.c_void_p)
_sig(user32.DestroyMenu, w.BOOL, w.HMENU)
_sig(user32.SetForegroundWindow, w.BOOL, w.HWND)
_sig(user32.GetCursorPos, w.BOOL, P(w.POINT))
_sig(user32.CreateIconIndirect, w.HICON, P(ICONINFO))
_sig(user32.DestroyIcon, w.BOOL, w.HICON)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(user32.MessageBoxW, ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT)
_sig(shell32.Shell_NotifyIconW, w.BOOL, w.DWORD, P(NOTIFYICONDATAW))
_sig(shell32.SHGetFolderPathW, ctypes.c_long, w.HWND, ctypes.c_int, w.HANDLE, w.DWORD, w.LPWSTR)
_sig(gdi32.CreateDIBSection, w.HBITMAP, w.HDC, P(BITMAPINFOHEADER), w.UINT, P(ctypes.c_void_p), w.HANDLE, w.DWORD)
_sig(gdi32.CreateBitmap, w.HBITMAP, ctypes.c_int, ctypes.c_int, w.UINT, w.UINT, ctypes.c_void_p)
_sig(gdi32.DeleteObject, w.BOOL, w.HANDLE)
_sig(kernel32.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
_sig(kernel32.CreateMutexW, w.HANDLE, ctypes.c_void_p, w.BOOL, w.LPCWSTR)
_sig(user32.InvalidateRect, w.BOOL, w.HWND, ctypes.c_void_p, w.BOOL)
_sig(user32.SetProcessDpiAwarenessContext, w.BOOL, ctypes.c_void_p)

WM_DEVICECHANGE, DBT_DEVNODES_CHANGED = 0x0219, 0x0007

# Every mouse event (moves too) waits for our WH_MOUSE_LL hook while one runs: a throttled thread stalls the
# cursor. Windows 11 power-throttles (EcoQoS, "Efficiency mode") a background process with no visible window
# after a long idle; the opt-out keeps the hook answering at full speed (it only runs when input arrives).
ProcessPowerThrottling, PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 4, 0x1
THREAD_PRIORITY_HIGHEST = 2


class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
    _fields_ = [("Version", w.ULONG), ("ControlMask", w.ULONG), ("StateMask", w.ULONG)]


_sig(kernel32.SetProcessInformation, w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
_sig(kernel32.SetThreadPriority, w.BOOL, w.HANDLE, ctypes.c_int)
_sig(kernel32.GetCurrentThread, w.HANDLE)
_sig(kernel32.GetCurrentThreadId, w.DWORD)


def keep_responsive():   # never throttled (control: execution speed, state: off), this thread at high priority
    s = PROCESS_POWER_THROTTLING_STATE(1, PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)
    try:
        throttle_off = bool(kernel32.SetProcessInformation(-1, ProcessPowerThrottling, ctypes.byref(s),
                                                           ctypes.sizeof(s)))
        high = bool(kernel32.SetThreadPriority(kernel32.GetCurrentThread(), THREAD_PRIORITY_HIGHEST))
    except (OSError, AttributeError):   # (never fatal: the app runs as before)
        return False, False
    return throttle_off, high


def shell_folder(csidl):   # a user shell folder (wherever it is redirected); OSError if unknown
    buf = ctypes.create_unicode_buffer(520)
    if shell32.SHGetFolderPathW(None, csidl, None, 0, buf) != 0 or not buf.value:
        raise OSError("shell folder not found")
    return buf.value


def instance_id(path):
    p = path[4:] if path.startswith("\\\\?\\") else path
    i = p.rfind("#{")
    if i >= 0 and p.endswith("}"):
        p = p[:i]
    return p.replace("#", "\\").upper()


def device_path(handle):
    size = w.UINT(0)
    user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, None, ctypes.byref(size))
    if not size.value:
        return ""
    buf = ctypes.create_unicode_buffer(size.value + 1)
    if user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, buf, ctypes.byref(size)) in (0, 0xFFFFFFFF):
        return ""
    return buf.value


def mouse_handles():   # None = the list couldn't be read (never "no mice" by mistake)
    count = w.UINT(0)
    item = ctypes.sizeof(RAWINPUTDEVICELIST)
    for _ in range(5):   # (a device arriving between the two calls: ERROR_INSUFFICIENT_BUFFER, retry)
        if user32.GetRawInputDeviceList(None, ctypes.byref(count), item) == 0xFFFFFFFF:
            return None
        arr = (RAWINPUTDEVICELIST * (count.value + 4))()
        count.value += 4
        got = user32.GetRawInputDeviceList(arr, ctypes.byref(count), item)
        if got != 0xFFFFFFFF:
            return [d.hDevice for d in arr[:got] if d.dwType == RIM_TYPEMOUSE]
    return None


def attached_ids():   # instance ids of the mice attached now (no names: cheap, no cfgmgr32); None = unknown
    hs = mouse_handles()
    return None if hs is None else {instance_id(p) for p in map(device_path, hs) if p}


def _q(f):
    return ctypes.cast(f, ctypes.c_void_p).value.to_bytes(8, "little").hex()


GWLP_WNDPROC = -4
WNDPROC_AT = 80    # the WndProc stub, in the stub region
FUNC_TABLE = 324   # RUNTIME_FUNCTION of the WndProc stub's frame
KHOOK_AT = 336     # the keyboard hook stub (Swipe Up / Down)


def _x64():
    import sys
    return sys.maxsize > 2 ** 32 and "AMD64" in sys.version


_exec_declared = []


def _exec_apis():   # (made on first use: not exported by 32-bit kernel32)
    if not _exec_declared:
        k = kernel32
        _sig(k.VirtualAlloc, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD)
        _sig(k.VirtualProtect, w.BOOL, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, P(w.DWORD))
        _sig(k.VirtualFree, w.BOOL, ctypes.c_void_p, ctypes.c_size_t, w.DWORD)
        _sig(k.FlushInstructionCache, w.BOOL, w.HANDLE, ctypes.c_void_p, ctypes.c_size_t)
        _sig(k.RtlAddFunctionTable, w.BOOLEAN, ctypes.c_void_p, w.DWORD, ctypes.c_uint64)
        _sig(k.RtlDeleteFunctionTable, w.BOOLEAN, ctypes.c_void_p)
        _exec_declared.append(True)


def _executable(code, table):
    # code in its own page: written, then PAGE_EXECUTE_READ (never writable and executable at once), its unwind
    # data (RUNTIME_FUNCTION at `table`) registered. Returns the address; None = failed (nothing left behind)
    k = kernel32
    mem = k.VirtualAlloc(None, len(code), 0x3000, 0x04)   # (MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
    if not mem:
        return None
    ctypes.memmove(mem, code, len(code))
    old = w.DWORD()
    if not k.VirtualProtect(mem, len(code), 0x20, ctypes.byref(old)) or not k.RtlAddFunctionTable(
            mem + table, 1, mem):   # (PAGE_EXECUTE_READ)
        k.VirtualFree(mem, 0, 0x8000)   # (MEM_RELEASE)
        return None
    k.FlushInstructionCache(-1, mem, len(code))
    return mem


LOOP_TABLE = 84   # message_loop: its RUNTIME_FUNCTION (UNWIND_INFO at 76)
LOOPFUNC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)


def message_loop(switch, get=None, dispatch=None):
    # Machine-code Input: the input thread's message loop in x64 (74 bytes), so a mouse move's WM_INPUT reaches
    # the WndProc stub without entering Python: loop(&MSG) = GetMessageW(&MSG, NULL, 0, 0) <= 0 → returns it
    # (WM_QUIT 0 / error -1); message `switch` → returns 1 without dispatching it (the loop is being changed);
    # else DispatchMessageW(&MSG) and again. Frame: push rbx; sub rsp,0x20 (unwind data at 76, RUNTIME_FUNCTION
    # at 84). Returns (callable, region for free_loop); None = not x64 / failed
    if not _x64():
        return None
    _exec_apis()
    code = bytes.fromhex(
        "53 4883ec20 4889cb 4889d9 31d2 4531c0 4531c9 48b8{0} ffd0 85c0 7e21 817b08{1} 7507 b801000000 eb11 "
        "4889d9 48b8{2} ffd0 ebc4 4883c420 5b c3 cccc 0105020005320130 00000000 4a000000 4c000000".format(
            _q(get or user32.GetMessageW), switch.to_bytes(4, "little").hex(),_q(dispatch or user32.DispatchMessageW)))
    mem = _executable(code, LOOP_TABLE)
    return (LOOPFUNC(mem), mem) if mem else None


def free_loop(mem):   # only once the loop has returned
    kernel32.RtlDeleteFunctionTable(mem + LOOP_TABLE)
    kernel32.VirtualFree(mem, 0, 0x8000)


def stub_bit(msg):   # the hook stub's mask bit of a mouse message (WM_LBUTTONDOWN .. WM_LBUTTONDOWN + 31)
    return 1 << (msg - WM_LBUTTONDOWN)


STUB_ALL = 0x2E1B   # left/right buttons, the wheel, Back / Forward, the tilt: every message the Python hook can take


_NO_KEYS_WAITING = ctypes.c_int(0)


def thunks(hook, proc, raw, size, last, nxt=None, get=None, dwp=None, mask=STUB_ALL, khook=None, kpend=None):
    # FastInput, x64 stubs so mouse moves, our own resent input and most keys never enter Python:
    # HOOKPROC at 0 (68 bytes): a message whose bit (stub_bit) is set in `mask`, with nCode 0 and not injected
    # (MSLLHOOKSTRUCT.flags & 3), jumps to hook; any other goes straight to CallNextHookEx(NULL, ...) (stub_mask
    # changes the mask). WNDPROC at WNDPROC_AT (233 bytes): WM_INPUT read into raw/size; a mouse move (no
    # left/right/Back/Forward button flag: the wheel is a move to us) whose hDevice is 0 or == *last, and a
    # keyboard's input other than a Win down (RAWKEYBOARD.Flags & RI_KEY_BREAK, or VKey not 0x5B / 0x5C) go
    # straight to DefWindowProcW; everything else jumps to proc. Then the unwind data of the WndProc frame (sub
    # rsp,0x48 at 100 .. its final jmp at 311), registered with RtlAddFunctionTable. Keyboard HOOKPROC at KHOOK_AT
    # (84 bytes): nCode 0, not injected (KBDLLHOOKSTRUCT.flags & 0x12) and vkCode Win / Tab / D, or *kpend != 0
    # (keys waiting for their Win's keyboard: every key, in order), jumps to khook; any other (every key without a
    # khook) straight to CallNextHookEx. Returns (HOOKPROC, WNDPROC, region for free_thunks, keyboard HOOKPROC);
    # None = not x64 / failed
    if not _x64():
        return None
    _exec_apis()
    _sig(user32.SetWindowLongPtrW, LRESULT, w.HWND, ctypes.c_int, WNDPROC)
    _sig(user32.GetWindowLongPtrW, ctypes.c_void_p, w.HWND, ctypes.c_int)
    nxt = nxt or user32.CallNextHookEx
    code = bytes.fromhex(
        "8d82fffdffff 83f81f 7717 41ba{8} 410fa3c2 730b 85c9 7507 41f6400c03 7416 4d89c1 4989d0 89ca 31c9 48b8{1} "
        "ffe0 48b8{0} ffe0 cccccccccccccccccccccccc "
        "81faff000000 740c 48b8{2} ffe0 4883ec48 48894c2428 4889542430 4c89442438 4c894c2440 4c89c9 ba03000010 "
        "49b8{3} 49b9{4} 41c70130000000 48c744242018000000 48b8{5} ffd0 49ba{3} 85c0 7453 83f8ff 744e 418b02 85c0 "
        "741a ffc8 7543 41f6421a01 7530 410fb7421e 83e85b 83f801 762f eb21 6641f7421ccf03 7524 498b4208 4885c0 "
        "740f 49bb{6} 493b03 750c 48b8{7} eb0a 48b8{2} 488b4c2428 488b542430 4c8b442438 4c8b4c2440 4883c448 ffe0 "
        "cccccc 0104010004820000 64000000 37010000 3c010000 "
        "85c9 752e 41f6400812 7527 418b00 83f85b 7435 83f85c 7430 83f809 742b 83f844 7426 49ba{9} 41833a00 7516 "
        "4d89c1 4989d0 89ca 31c9 48b8{1} ffe0 {10}".format(
            *map(_q, (hook, nxt, proc, ctypes.pointer(raw), ctypes.pointer(size), get or user32.GetRawInputData,
                      ctypes.pointer(last), dwp or user32.DefWindowProcW)),
            (mask & 0xFFFFFFFF).to_bytes(4, "little").hex(),
            _q(ctypes.pointer(kpend if kpend is not None else _NO_KEYS_WAITING)),
            "48b8" + _q(khook) + "ffe0" if khook else "ebe8" + "cc" * 10))   # (no khook: jmp back to its pass-on)
    mem = _executable(code, FUNC_TABLE)
    return (HOOKPROC(mem), WNDPROC(mem + WNDPROC_AT), mem, HOOKPROC(mem + KHOOK_AT)) if mem else None


STUB_MASK_AT = 13   # the hook stub's `mov r10d, mask` immediate (4 bytes)


def stub_mask(mem, mask):
    # the messages the hook stub sends to Python (the others go straight on): its mask rewritten, the page made
    # writable only for that moment (never writable and executable at once). False = couldn't change it
    old = w.DWORD()
    if not kernel32.VirtualProtect(mem, 64, 0x04, ctypes.byref(old)):   # (PAGE_READWRITE)
        return False
    ctypes.c_uint32.from_address(mem + STUB_MASK_AT).value = mask
    ok = kernel32.VirtualProtect(mem, 64, 0x20, ctypes.byref(old))      # (PAGE_EXECUTE_READ)
    kernel32.FlushInstructionCache(-1, mem, 64)
    return bool(ok)


def free_thunks(mem):   # only once nothing can call the stubs (hook removed, window proc restored)
    kernel32.RtlDeleteFunctionTable(mem + FUNC_TABLE)
    kernel32.VirtualFree(mem, 0, 0x8000)


def guid(text):
    h = text.replace("-", "")
    g = GUID(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16))
    ctypes.memmove(ctypes.addressof(g) + 8, bytes.fromhex(h[16:]), 8)
    return g

