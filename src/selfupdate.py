# Update Now (Check For Updates): replaces this copy with the latest release by itself.
# 1. why_not(): a copy that can't update itself gets the manual download instead (a git clone: its files are
#    the developer's; a folder it can't write).
# 2. prepare(latest), in the app (off the UI thread): downloads the release zip (only this project's zip for
#    that version, update.zip_url; its size as GitHub lists it), checks it (an intact zip, every file inside an
#    AmbiMouse/ folder, safe paths, the launcher there, its version the one wanted), unpacks it into
#    <app>/.update/new/ and writes the plan (files to put in; files the release no longer has in the folders
#    it owns, to remove). Nothing in the app folder changes yet.
# 3. start(): runs update_apply.py (copied into .update/) in a process of its own, then the app quits through
#    its normal exit (held buttons released). That process waits for it to end, swaps the files (all or
#    nothing) and starts the app again with the same launch command.
# Settings live in the data folder, outside the app folder: never touched.
import os
import sys

from . import update

PRODUCT = "AmbiMouse"
STAGE = ".update"   # in the app folder: the zip, new/ (unpacked), plan.json, update_apply.py, old/ while applying
OWN_DIRS = ("src", "README.images")   # folders the release owns whole: a file it no longer has there is removed
MAX_FILES, MAX_UNPACKED = 2000, 64 << 20


def app_folder():
    from . import startup
    return os.path.dirname(startup.LAUNCHER)


def app_command():   # how the app is started again: this Python's pythonw.exe, the launch flags, the .pyw
    from . import startup
    exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "pythonw.exe")
    return [exe if os.path.isfile(exe) else sys.executable, *startup.FLAGS.split(), startup.LAUNCHER]


def why_not(folder=None):   # why this copy can't update itself (None: it can)
    folder = folder or app_folder()
    if os.path.exists(os.path.join(folder, ".git")):
        return "this copy is a git clone"
    if not os.path.isfile(os.path.join(folder, f"{PRODUCT}.pyw")):
        return "its files are not where they should be"
    probe = os.path.join(folder, ".update-write-test")
    try:
        with open(probe, "wb"):
            pass
        os.remove(probe)
    except OSError:
        return "its folder can't be written"
    return None


def _clear(stage):
    import shutil
    shutil.rmtree(stage, ignore_errors=True)
    if os.path.exists(stage):
        raise OSError(f"the old update folder can't be removed: {stage}")


def check_zip(path, version):   # the release zip's files ("/" paths inside AmbiMouse/); ValueError if not it
    import zipfile
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"the download is not a zip ({exc})") from exc
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if not infos or len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise ValueError("the zip's size is wrong")
        rels = []
        for i in infos:
            name = i.filename
            rel = name[len(PRODUCT) + 1:] if name.startswith(PRODUCT + "/") else ""
            parts = rel.split("/")
            if not rel or any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts):
                raise ValueError(f"unexpected file in the zip: {name!r}")
            rels.append(rel)
        if f"{PRODUCT}.pyw" not in rels or "src/__init__.py" not in rels:
            raise ValueError("the zip is not an AmbiMouse release")
        bad = z.testzip()
        if bad is not None:
            raise ValueError(f"the zip is damaged ({bad})")
        init = z.read(f"{PRODUCT}/src/__init__.py").decode("utf-8", "replace")
    found = None
    for line in init.splitlines():
        if line.startswith("__version__ = "):
            found = line.split("=", 1)[1].split("#", 1)[0].strip().strip("\"'")
            break
    if update.parse(found) is None or update.parse(found) != update.parse(version):
        raise ValueError(f"the zip holds version {found}, not {version}")
    return rels


def plan(folder, rels):   # every file of the release in; files of OWN_DIRS it no longer has out; others stay
    have = set(rels)
    remove = []
    for top in OWN_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(folder, top)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for f in filenames:
                rel = os.path.relpath(os.path.join(dirpath, f), folder).replace(os.sep, "/")
                if rel not in have:
                    remove.append(rel)
    return {"files": sorted(rels), "remove": sorted(remove)}


def prepare(latest, folder=None, fetch_zip=None):   # -> the update folder; nothing in the app folder changes
    import json
    import shutil
    import zipfile
    folder = folder or app_folder()
    reason = why_not(folder)
    if reason:
        raise OSError(f"this copy can't update itself: {reason}")
    if latest.url != update.zip_url(latest.version):
        raise OSError("the release has no zip to update from")
    stage = os.path.join(folder, STAGE)
    _clear(stage)
    try:
        body = (fetch_zip or update.download)(latest.url)
        if latest.size and len(body) != latest.size:
            raise OSError(f"the download is incomplete ({len(body)} of {latest.size} bytes)")
        os.makedirs(os.path.join(stage, "new"))
        zpath = os.path.join(stage, f"{PRODUCT}-{latest.version}.zip")
        with open(zpath, "wb") as fh:
            fh.write(body)
        rels = check_zip(zpath, latest.version)
        new = os.path.join(stage, "new")
        with zipfile.ZipFile(zpath) as z:
            for rel in rels:
                dest = os.path.join(new, *rel.split("/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with z.open(f"{PRODUCT}/{rel}") as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
        with open(os.path.join(stage, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(plan(folder, rels), fh)
        shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "update_apply.py"),
                        os.path.join(stage, "update_apply.py"))
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return stage


def helper_command(stage, pid=None):   # update_apply.py from the update folder (never the app's own copy)
    return [app_command()[0], "-I", "-S", "-B", os.path.join(stage, "update_apply.py"),
            str(os.getpid() if pid is None else pid), app_folder(), stage, *app_command()]


def start(stage):   # the helper, then the app quits (its normal exit; the helper waits for it)
    import subprocess
    from . import tray
    subprocess.Popen(helper_command(stage), cwd=app_folder(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    tray.quit_running()
