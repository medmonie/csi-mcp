"""Coordination between CSI MCP processes in one Windows session (non-blocking unless wait_ms is given)."""
import contextlib
import ctypes
import os
from ctypes import wintypes

_KERNEL32 = None


def _api():
    global _KERNEL32
    if _KERNEL32 is None:
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        api.CreateMutexW.restype = wintypes.HANDLE
        api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        api.WaitForSingleObject.restype = wintypes.DWORD
        api.ReleaseMutex.argtypes = api.CloseHandle.argtypes = (wintypes.HANDLE,)
        _KERNEL32 = api
    return _KERNEL32


@contextlib.contextmanager
def exclusive(name: str, wait_ms: int = 0, abandoned_ok: bool = False):
    """Hold the named mutex. wait_ms = 0 (default) refuses at once when another process holds it; a positive value
    waits that long first. abandoned_ok: a holder that exited while holding it does not stop this one - only for
    work that leaves nothing half-done behind (one log line), never for edits of a model or a settings file."""
    if os.name != "nt":
        yield
        return
    api = _api()
    handle = api.CreateMutexW(None, False, "Local\\CsiMcp-" + name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        status = api.WaitForSingleObject(handle, max(0, int(wait_ms)))
        if status == 258:
            raise ValueError("Another CSI MCP process is busy. This request did not start.")
        if status not in (0, 128):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if status == 128 and not abandoned_ok:
                raise ValueError("Previous CSI worker exited during an operation. Inspect CSI before retrying.")
            yield
        finally:
            api.ReleaseMutex(handle)
    finally:
        api.CloseHandle(handle)
