"""Modern Windows 11 Explorer-style Folder & Multi-File Picker via native COM IFileOpenDialog.

Runs as a standalone STA child process (`python -m app.win_dialogs folder|videos`) so it is:
- 100% thread-safe alongside pystray + FastAPI worker threads
- Razor-sharp HiDPI (`SetProcessDpiAwarenessContext(-4)`)
- Modern Windows 11 File Explorer UI with address bar, Quick Access, search & dark/light theme
- Always opens directly on top of the active browser window
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

COINIT_APARTMENTTHREADED = 0x2
COINIT_DISABLE_OLE1DDE = 0x4
CLSCTX_INPROC_SERVER = 0x1

FOS_PICKFOLDERS = 0x00000020
FOS_FORCEFILESYSTEM = 0x00000040
FOS_ALLOWMULTISELECT = 0x00000200
FOS_PATHMUSTEXIST = 0x00000800
FOS_FILEMUSTEXIST = 0x00001000
SIGDN_FILESYSPATH = 0x80058000
HRESULT_CANCELLED = 0x800704C7


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "GUID":
        g = cls()
        hr = ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
        if hr != 0:
            raise OSError(f"CLSIDFromString failed: {hr:#x}")
        return g


class COMDLG_FILTERSPEC(ctypes.Structure):
    _fields_ = [("pszName", wt.LPCWSTR), ("pszSpec", wt.LPCWSTR)]


def _vtable_fn(obj_ptr: ctypes.c_void_p, idx: int, restype, *argtypes):
    vtbl = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return proto(vtbl[idx])


def _release(obj_ptr: ctypes.c_void_p) -> None:
    if obj_ptr and obj_ptr.value:
        try:
            _vtable_fn(obj_ptr, 2, wt.ULONG)(obj_ptr)
        except Exception:
            pass


def _shell_item_to_path(psi: ctypes.c_void_p) -> str:
    ole32 = ctypes.windll.ole32
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    psz = ctypes.c_wchar_p()
    get_name = _vtable_fn(psi, 5, ctypes.c_long, wt.DWORD, ctypes.POINTER(ctypes.c_wchar_p))
    hr = get_name(psi, SIGDN_FILESYSPATH, ctypes.byref(psz))
    if hr == 0 and psz.value:
        val = str(psz.value)
        ole32.CoTaskMemFree(psz)
        return val
    return ""


def _create_file_open_dialog() -> ctypes.c_void_p:
    ole32 = ctypes.windll.ole32
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(GUID),
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long
    clsid = GUID.from_str("{DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7}")  # CLSID_FileOpenDialog
    iid = GUID.from_str("{D57C7288-D4AD-4768-BE02-9D969532D960}")    # IID_IFileOpenDialog
    dlg = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, CLSCTX_INPROC_SERVER, ctypes.byref(iid), ctypes.byref(dlg))
    if hr != 0 or not dlg.value:
        raise OSError(f"CoCreateInstance(IFileOpenDialog) failed: {hr:#x}")
    return dlg


def _set_initial_folder(dlg: ctypes.c_void_p, folder_path: str) -> None:
    if not folder_path or not Path(folder_path).is_dir():
        return
    try:
        shell32 = ctypes.windll.shell32
        shell32.SHCreateItemFromParsingName.argtypes = [
            wt.LPCWSTR,
            ctypes.c_void_p,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
        iid_item = GUID.from_str("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")  # IID_IShellItem
        psi = ctypes.c_void_p()
        hr = shell32.SHCreateItemFromParsingName(str(Path(folder_path)), None, ctypes.byref(iid_item), ctypes.byref(psi))
        if hr == 0 and psi.value:
            set_folder = _vtable_fn(dlg, 12, ctypes.c_long, ctypes.c_void_p)
            set_folder(dlg, psi)
            _release(psi)
    except Exception:
        pass


def _run_dialog_in_process(mode: str, title: str = "", initial_dir: str = "", dry_run: bool = False) -> list[str]:
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass

    ole32 = ctypes.windll.ole32
    hr_init = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE)
    dlg = ctypes.c_void_p()
    try:
        dlg = _create_file_open_dialog()

        get_opts = _vtable_fn(dlg, 10, ctypes.c_long, ctypes.POINTER(wt.DWORD))
        set_opts = _vtable_fn(dlg, 9, ctypes.c_long, wt.DWORD)
        set_title = _vtable_fn(dlg, 17, ctypes.c_long, wt.LPCWSTR)

        opts = wt.DWORD(0)
        get_opts(dlg, ctypes.byref(opts))

        if mode == "folder":
            new_opts = opts.value | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST
            set_opts(dlg, new_opts)
            set_title(dlg, title or "选择游戏历史截图 / 录像目录")
            set_ok = _vtable_fn(dlg, 18, ctypes.c_long, wt.LPCWSTR)
            set_ok(dlg, "选择此文件夹")
        elif mode == "rofl":
            new_opts = opts.value | FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM | FOS_FILEMUSTEXIST
            set_opts(dlg, new_opts)
            set_title(dlg, title or "选择《英雄联盟》本地回放文件 (.rofl，支持多选)")
            specs = (COMDLG_FILTERSPEC * 2)(
                COMDLG_FILTERSPEC("英雄联盟回放文件 (*.rofl)", "*.rofl"),
                COMDLG_FILTERSPEC("所有文件 (*.*)", "*.*"),
            )
            set_types = _vtable_fn(dlg, 4, ctypes.c_long, wt.UINT, ctypes.POINTER(COMDLG_FILTERSPEC))
            set_types(dlg, 2, specs)
        else:
            new_opts = opts.value | FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM | FOS_FILEMUSTEXIST
            set_opts(dlg, new_opts)
            set_title(dlg, title or "选择已保存的游戏录像（支持多选）")
            specs = (COMDLG_FILTERSPEC * 2)(
                COMDLG_FILTERSPEC("游戏录像文件 (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.flv;*.ts)", "*.mp4;*.mkv;*.mov;*.webm;*.avi;*.flv;*.ts;*.m4v"),
                COMDLG_FILTERSPEC("所有文件 (*.*)", "*.*"),
            )
            set_types = _vtable_fn(dlg, 4, ctypes.c_long, wt.UINT, ctypes.POINTER(COMDLG_FILTERSPEC))
            set_types(dlg, 2, specs)

        if initial_dir:
            _set_initial_folder(dlg, initial_dir)

        if dry_run:
            return ["DRY_RUN_OK"]

        # Anchor to active foreground window (the user's browser) so it pops directly on top!
        owner = ctypes.windll.user32.GetForegroundWindow()
        show_fn = _vtable_fn(dlg, 3, ctypes.c_long, wt.HWND)
        hr = show_fn(dlg, owner)
        if hr != 0:
            return []

        paths: list[str] = []
        if mode == "folder":
            psi = ctypes.c_void_p()
            get_res = _vtable_fn(dlg, 20, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
            if get_res(dlg, ctypes.byref(psi)) == 0 and psi.value:
                p = _shell_item_to_path(psi)
                if p:
                    paths.append(p)
                _release(psi)
        else:
            psia = ctypes.c_void_p()
            get_results = _vtable_fn(dlg, 27, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
            if get_results(dlg, ctypes.byref(psia)) == 0 and psia.value:
                cnt = wt.DWORD(0)
                get_cnt = _vtable_fn(psia, 7, ctypes.c_long, ctypes.POINTER(wt.DWORD))
                get_at = _vtable_fn(psia, 8, ctypes.c_long, wt.DWORD, ctypes.POINTER(ctypes.c_void_p))
                if get_cnt(psia, ctypes.byref(cnt)) == 0:
                    for i in range(cnt.value):
                        psi = ctypes.c_void_p()
                        if get_at(psia, i, ctypes.byref(psi)) == 0 and psi.value:
                            p = _shell_item_to_path(psi)
                            if p:
                                paths.append(p)
                            _release(psi)
                _release(psia)
        return paths
    finally:
        _release(dlg)
        if hr_init in (0, 1):
            ole32.CoUninitialize()


def _invoke_subprocess(mode: str, title: str = "", initial_dir: str = "") -> list[str]:
    """Launch dialog in a clean STA Python subprocess (safe from FastAPI worker threads)."""
    py_exe = sys.executable
    # If running under pythonw.exe, use sibling python.exe with CREATE_NO_WINDOW so stdout capture works cleanly
    if py_exe.lower().endswith("pythonw.exe"):
        cand = Path(py_exe).with_name("python.exe")
        if cand.exists():
            py_exe = str(cand)
    root_dir = str(Path(__file__).resolve().parent.parent)
    cmd = [py_exe, "-m", "app.win_dialogs", mode, title, initial_dir]
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        res = subprocess.run(
            cmd,
            cwd=root_dir,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=180,
        )
        raw = (res.stdout or "").strip()
        if raw:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(x) for x in data if x]
    except Exception:
        pass
    return []


def pick_modern_folder(title: str = "选择游戏历史截图 / 录像目录", initial_dir: str = "") -> str:
    paths = _invoke_subprocess("folder", title=title, initial_dir=initial_dir)
    return paths[0] if paths else ""


def pick_modern_videos(title: str = "选择已保存的游戏录像（支持多选）", initial_dir: str = "") -> list[str]:
    return _invoke_subprocess("videos", title=title, initial_dir=initial_dir)


def pick_modern_rofl_files(title: str = "选择《英雄联盟》本地回放文件 (.rofl，支持多选)", initial_dir: str = "") -> list[str]:
    return _invoke_subprocess("rofl", title=title, initial_dir=initial_dir)


if __name__ == "__main__":
    _mode = sys.argv[1] if len(sys.argv) > 1 else "folder"
    _title = sys.argv[2] if len(sys.argv) > 2 else ""
    _init = sys.argv[3] if len(sys.argv) > 3 else ""
    _dry = "--dry-run" in sys.argv
    out = _run_dialog_in_process(_mode, title=_title, initial_dir=_init, dry_run=_dry)
    # Use pure ASCII JSON (\uXXXX) so Windows GBK/CP936 stdout can never corrupt Chinese paths
    print(json.dumps(out, ensure_ascii=True))
