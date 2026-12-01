"""User-bound Windows DPAPI storage. The database contains no OAuth credentials."""

import base64
import ctypes
import hashlib
import json
import os
import threading
from ctypes import wintypes
from pathlib import Path

from .core import DATA, quietly_unlink, uid


class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def protect(data, decrypt=False):
    if os.name != "nt":
        raise ValueError("Secure account storage requires the Windows user credential store.")
    arr = ctypes.create_string_buffer(data)
    inp = Blob(len(data), ctypes.cast(arr, ctypes.POINTER(ctypes.c_byte)))
    out = Blob()
    if decrypt:
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(inp), None, None, None, None, 1, ctypes.byref(out)
        )
    else:
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(inp), "ClipEngine AI", None, None, None, 1, ctypes.byref(out)
        )
    if not ok:
        raise ValueError("Windows could not unlock local credentials for this user.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def path_for(key):
    return DATA / "configuration" / ("vault-" + hashlib.sha256(key.encode()).hexdigest() + ".bin")


lock = threading.RLock()


def save(key, obj):
    with lock:
        dest = path_for(key)
        tmp = dest.with_suffix("." + uid() + ".tmp")
        try:
            tmp.write_bytes(protect(json.dumps(obj).encode()))
            tmp.replace(dest)
        finally:
            quietly_unlink(tmp)


def get(key):
    with lock:
        path = path_for(key)
        return json.loads(protect(path.read_bytes(), True)) if path.is_file() else None


def clear(key):
    with lock:
        quietly_unlink(path_for(key))
