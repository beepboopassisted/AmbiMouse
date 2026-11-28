# Check For Updates (Settings): the version of the latest GitHub release against this one. Only when the
# user clicks the button: one HTTPS request to the GitHub API, never in the background or at start. HTTPS is
# Windows' own (WinHTTP): certificates are checked like the browser does (Windows fetches a missing root
# itself; Python's ssl doesn't, and failed now and then on this request). Nothing loads before the click.
from collections import namedtuple

REPO = "beepboopassisted/AmbiMouse"
API_HOST, API_PATH = "api.github.com", f"/repos/{REPO}/releases/latest"
TIMEOUT_S = 15
NEWER, SAME, OLDER = "newer", "same", "older"   # the latest release against this version

# the latest release's version, its zip's download link (else its page), and the zip's size (0: unknown)
Latest = namedtuple("Latest", "version url size", defaults=(0,))


def parse(v):   # "1.0.5" (a "v" in front allowed) -> (1, 0, 5); None for anything else
    if not isinstance(v, str):
        return None
    parts = v.strip().lstrip("vV").split(".")
    if not parts or not all(p.isdigit() and p.isascii() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def compare(current, latest):   # NEWER: a newer release exists; SAME; OLDER: the release is older than this
    a, b = parse(current), parse(latest)
    if a is None or b is None:
        raise ValueError(f"not a version: {current if a is None else latest!r}")
    m = max(len(a), len(b))
    a, b = a + (0,) * (m - len(a)), b + (0,) * (m - len(b))
    return NEWER if b > a else SAME if b == a else OLDER


def from_release(data):   # the API's release object -> Latest (its zip, else its page); ValueError if not one
    if not isinstance(data, dict):
        raise ValueError("not a release")
    tag = data.get("tag_name")
    if parse(tag) is None:
        raise ValueError(f"not a version: {tag!r}")
    tag = tag.strip()
    want = f"AmbiMouse-{tag}.zip"
    url, size = "", 0
    for a in data.get("assets") or ():
        if isinstance(a, dict) and a.get("name") == want and isinstance(a.get("browser_download_url"), str):
            url = a["browser_download_url"]
            size = a["size"] if type(a.get("size")) is int and a["size"] > 0 else 0
            break
    if not url.startswith("https://github.com/"):
        page = data.get("html_url")
        url, size = (page if isinstance(page, str) and page.startswith("https://github.com/") else
                     f"https://github.com/{REPO}/releases/latest"), 0
    return Latest(tag, url, size)


def zip_url(version):   # the only download Update Now accepts: this project's release zip for that version
    return f"https://github.com/{REPO}/releases/download/{version}/AmbiMouse-{version}.zip"


def fetch(timeout=TIMEOUT_S):   # blocks (off the UI thread); OSError (network, HTTP, timeout) or ValueError
    import json
    from . import __version__
    status, body = https_get(API_HOST, API_PATH, f"AmbiMouse/{__version__}",
                             "Accept: application/vnd.github+json", timeout)
    if status != 200:
        raise OSError(f"GitHub answered HTTP {status}")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise ValueError("the answer is not a release") from exc
    return from_release(data)


def download(url, timeout=60, limit=32 << 20):   # an https:// URL's body (redirects followed); OSError
    from . import __version__
    if not url.startswith("https://"):
        raise OSError("not an https link")
    host, _, path = url[8:].partition("/")
    status, body = https_get(host, "/" + path, f"AmbiMouse/{__version__}", "", timeout, limit + 1)
    if status != 200:
        raise OSError(f"GitHub answered HTTP {status}")
    if len(body) > limit:
        raise OSError("the download is too large")
    return body


WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, WINHTTP_FLAG_SECURE = 4, 0x00800000
WINHTTP_QUERY_STATUS_CODE, WINHTTP_QUERY_FLAG_NUMBER = 19, 0x20000000
WINHTTP_ERRORS = {12002: "no answer in time", 12007: "the server name can't be resolved (offline?)",
                  12029: "can't connect", 12030: "the connection was cut", 12175: "a security (certificate) error",
                  12157: "a security (encryption) error"}
_winhttp = None


def _api():
    global _winhttp
    if _winhttp is None:
        import ctypes
        from ctypes import wintypes as w
        dll = ctypes.WinDLL("winhttp", use_last_error=True)
        h, dw, s = ctypes.c_void_p, w.DWORD, w.LPCWSTR
        pdw = ctypes.POINTER(dw)
        for name, res, args in (
                ("WinHttpOpen", h, (s, dw, s, s, dw)),
                ("WinHttpSetTimeouts", w.BOOL, (h, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)),
                ("WinHttpConnect", h, (h, s, w.WORD, dw)),
                ("WinHttpOpenRequest", h, (h, s, s, s, s, ctypes.c_void_p, dw)),
                ("WinHttpSendRequest", w.BOOL, (h, s, dw, ctypes.c_void_p, dw, dw, ctypes.c_size_t)),
                ("WinHttpReceiveResponse", w.BOOL, (h, ctypes.c_void_p)),
                ("WinHttpQueryHeaders", w.BOOL, (h, dw, s, ctypes.c_void_p, pdw, pdw)),
                ("WinHttpQueryDataAvailable", w.BOOL, (h, pdw)),
                ("WinHttpReadData", w.BOOL, (h, ctypes.c_void_p, dw, pdw)),
                ("WinHttpCloseHandle", w.BOOL, (h,))):
            fn = getattr(dll, name)
            fn.restype, fn.argtypes = res, list(args)
        _winhttp = dll
    return _winhttp


def _failed(what):
    import ctypes
    code = ctypes.get_last_error()
    return OSError(code, f"{WINHTTP_ERRORS.get(code) or f'network error {code}'} ({what})")


def https_get(host, path, agent, headers, timeout, limit=1 << 20):   # -> (HTTP status, body); OSError
    import ctypes
    from ctypes import wintypes as w
    api = _api()
    ms = int(timeout * 1000)
    handles = []
    try:
        session = api.WinHttpOpen(agent, WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, None, None, 0)
        if not session:
            raise _failed("open")
        handles.append(session)
        api.WinHttpSetTimeouts(session, ms, ms, ms, ms)
        conn = api.WinHttpConnect(session, host, 443, 0)
        if not conn:
            raise _failed("connect")
        handles.append(conn)
        req = api.WinHttpOpenRequest(conn, "GET", path, None, None, None, WINHTTP_FLAG_SECURE)
        if not req:
            raise _failed("request")
        handles.append(req)
        if not api.WinHttpSendRequest(req, headers or None, 0xFFFFFFFF if headers else 0, None, 0, 0, 0) \
                or not api.WinHttpReceiveResponse(req, None):
            raise _failed("send")
        status, size = w.DWORD(), w.DWORD(4)
        if not api.WinHttpQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, None,
                                       ctypes.byref(status), ctypes.byref(size), None):
            raise _failed("status")
        body = bytearray()
        avail, got = w.DWORD(), w.DWORD()
        while len(body) < limit:
            if not api.WinHttpQueryDataAvailable(req, ctypes.byref(avail)):
                raise _failed("read")
            if not avail.value:
                break
            buf = ctypes.create_string_buffer(min(avail.value, limit - len(body)))
            if not api.WinHttpReadData(req, buf, len(buf), ctypes.byref(got)):
                raise _failed("read")
            if not got.value:
                break
            body += buf.raw[:got.value]
        return status.value, bytes(body)
    finally:
        for hnd in reversed(handles):
            api.WinHttpCloseHandle(hnd)
