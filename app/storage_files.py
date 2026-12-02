"""Metadata and same-handle deletion for THC-owned Windows artifacts."""
import ctypes
import os
import stat
from pathlib import Path


def local(info):
    return not getattr(info, "st_file_attributes", 0) & 0x400 and not stat.S_ISLNK(info.st_mode)


def bounded(root, relative):
    path = Path(relative)
    if (path.is_absolute() or path.drive or not path.parts or
            any(part == ".." or ":" in part or part.rstrip(" .") != part for part in path.parts)):
        raise ValueError("Path leaves managed storage.")
    target = root
    device = root.lstat().st_dev
    for part in path.parts:
        target = target / part
        info = target.lstat()
        if not local(info) or info.st_dev != device:
            raise ValueError("Link, junction or different filesystem.")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular file.")
    return target


def fs_identity(path):
    info = path.lstat()
    if not local(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular local file.")
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink]


class WindowsFile:
    """Open the original object without sharing access; never delete by a validated name."""

    def __init__(self, path, *, exclusive=False):
        if os.name != "nt":
            raise ValueError("Same-handle cleanup requires Windows.")
        from ctypes import wintypes
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.path = path
        self.exclusive = exclusive
        self.handle = None
        self.api.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        self.api.CreateFileW.restype = wintypes.HANDLE
        self.api.CloseHandle.argtypes = [wintypes.HANDLE]
        self.api.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
        self.api.GetFinalPathNameByHandleW.argtypes = [
            wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
        ]
        self.api.GetFileInformationByHandleEx.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ]
        self.api.SetFileInformationByHandle.argtypes = self.api.GetFileInformationByHandleEx.argtypes

    def __enter__(self):
        name = "\\\\?\\" + str(self.path)
        rights = 0x80 | (0x10000 if self.exclusive else 0)
        self.handle = self.api.CreateFileW(name, rights, 0 if self.exclusive else 7, None, 3, 0x00200000, None)
        if self.handle == ctypes.c_void_p(-1).value:
            self.handle = None
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            buf = ctypes.create_unicode_buffer(32768)
            length = self.api.GetFinalPathNameByHandleW(self.handle, buf, len(buf), 0)
            if length == 0:
                raise ctypes.WinError(ctypes.get_last_error())
            if not 0 < length < len(buf) or os.path.normcase(buf.value) != os.path.normcase(name):
                raise ValueError("The opened object resolves to a different path.")
            words = (ctypes.c_uint32 * 13)()
            if not self.api.GetFileInformationByHandle(self.handle, ctypes.byref(words)):
                raise ctypes.WinError(ctypes.get_last_error())
            if words[0] & (0x400 | 0x10):
                raise ValueError("Reparse point or directory.")
            self.identity = list(words)
            # Access time changes on reads and is irrelevant to identity.
            self.identity[3:5] = [0, 0]
            size = ctypes.c_longlong * 3
            info = size()
            self.allocated = (int(info[0]) if self.api.GetFileInformationByHandleEx(
                self.handle, 1, ctypes.byref(info), ctypes.sizeof(info)) else None)
            return self
        except BaseException:
            self.__exit__()
            raise

    def delete(self, identity):
        if not self.exclusive or self.identity != identity or self.identity[10] != 1:
            raise ValueError("Identity or hard-link count has changed.")
        delete_pending = ctypes.c_int(1)
        if not self.api.SetFileInformationByHandle(self.handle, 4, ctypes.byref(delete_pending), 4):
            raise ctypes.WinError(ctypes.get_last_error())

    def __exit__(self, *args):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None
