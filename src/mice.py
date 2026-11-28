import ctypes
import re  # (only for is_generic)
from ctypes import wintypes as w

from . import native as n

cfgmgr32 = ctypes.WinDLL("cfgmgr32")
n._sig(cfgmgr32.CM_Locate_DevNodeW, w.ULONG, ctypes.POINTER(w.DWORD), w.LPCWSTR, w.ULONG)
n._sig(cfgmgr32.CM_Get_Parent, w.ULONG, ctypes.POINTER(w.DWORD), w.DWORD, w.ULONG)
n._sig(cfgmgr32.CM_Get_DevNode_PropertyW, w.ULONG, w.DWORD, ctypes.POINTER(n.DEVPROPKEY), ctypes.POINTER(w.ULONG),
       ctypes.c_void_p, ctypes.POINTER(w.ULONG), w.ULONG)

GENERIC = {"hid-compliant mouse", "usb input device", "hid-compliant device", "usb composite device",
           "bluetooth low energy gatt compliant hid device", "bluetooth le device", "bluetooth device"}
# Bluetooth placeholders: "Bluetooth LE Service {guid}", "Bluetooth LE Device c91a7a10004c".
_GENERIC_RE = re.compile(r"bluetooth (le )?(service|device) (\{[0-9a-f-]+\}|[0-9a-f]{12})", re.I)
_FMT_DEVICE = "a45c254e-df1c-4efd-8020-67d146a850e0"
_KEY_BUS_DESC = ("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4)
_KEY_FRIENDLY = (_FMT_DEVICE, 14)
_KEY_DESC = (_FMT_DEVICE, 2)


instance_id, device_path, mouse_handles = n.instance_id, n.device_path, n.mouse_handles


def is_generic(name):
    return name.lower() in GENERIC or bool(_GENERIC_RE.fullmatch(name))


def _prop(devinst, key):
    k = n.DEVPROPKEY(n.guid(key[0]), key[1])
    typ, size = w.ULONG(0), w.ULONG(1024)
    buf = ctypes.create_string_buffer(size.value)
    if cfgmgr32.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(k), ctypes.byref(typ), buf, ctypes.byref(size), 0):
        return ""
    return ctypes.wstring_at(buf).strip()


def describe(inst, flags=0):
    node = w.DWORD(0)
    if cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(node), inst, flags):
        return ""
    first = ""
    cur = node.value
    for _ in range(3):
        for key in (_KEY_BUS_DESC, _KEY_FRIENDLY, _KEY_DESC):
            name = _prop(cur, key)
            if name:
                first = first or name
                if not is_generic(name):
                    return name
        parent = w.DWORD(0)
        if cfgmgr32.CM_Get_Parent(ctypes.byref(parent), cur, 0):
            break
        cur = parent.value
    return first


def absent_labels(insts):   # swapped mice not connected: last known names (phantom devnode), numbered
    return [(dev, name + " (Not Connected)")
            for dev, name in label_all([(i, describe(i, 1)) for i in insts])]   # (1 = CM_LOCATE_DEVNODE_PHANTOM)


def label_all(pairs):
    seen = {}
    out = []
    for dev, name in pairs:
        name = name or "Mouse"
        seen[name] = seen.get(name, 0) + 1
        out.append((dev, name if seen[name] == 1 else f"{name} {seen[name]}"))
    return out


def list_mice():
    hs = mouse_handles()
    if hs is None:
        return None
    found = {}
    for h in hs:
        path = device_path(h)
        if path:
            inst = instance_id(path)
            found[inst] = describe(inst)
    return label_all(sorted(found.items()))
