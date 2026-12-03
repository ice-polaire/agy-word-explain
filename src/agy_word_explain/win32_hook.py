"""Windows global low-level mouse hook, hotkey listener, and gesture detector."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import math
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

Rect = tuple[int, int, int, int]

# Win32 constants
WH_MOUSE_LL = 14
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_APP_REBIND_HOTKEY = 0x8001

LLMHF_INJECTED = 0x00000001
LLMHF_LOWER_IL_INJECTED = 0x00000002

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_SHIFT = 0x10
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_SPECIAL_VKS: dict[str, int] = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "INSERT": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Parse a human-readable hotkey like 'Alt+E' or 'Ctrl+Shift+Q' into (mods, vk)."""
    tokens = [tok.strip() for tok in (hotkey_str or "").split("+") if tok.strip()]
    if not tokens:
        raise ValueError("快捷键不能为空")

    mods = 0
    key_token: str | None = None
    for tok in tokens:
        upper = tok.upper()
        if upper in ("ALT", "MENU"):
            mods |= MOD_ALT
        elif upper in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif upper == "SHIFT":
            mods |= MOD_SHIFT
        elif upper in ("WIN", "SUPER", "META"):
            mods |= MOD_WIN
        else:
            if key_token is not None:
                raise ValueError(f"不支持的多主键快捷键: {hotkey_str}")
            key_token = upper

    if key_token is None or mods == 0:
        raise ValueError(f"快捷键必须包含修饰键与主键，例如 Alt+E: {hotkey_str}")

    if key_token in _SPECIAL_VKS:
        vk = _SPECIAL_VKS[key_token]
    elif len(key_token) == 1 and ("A" <= key_token <= "Z" or "0" <= key_token <= "9"):
        vk = ord(key_token)
    else:
        raise ValueError(f"不支持的按键名称: {key_token}")

    return mods, vk


@dataclass
class GestureResult:
    """Detected selection gesture emitted on mouse release."""

    kind: str  # "drag" | "double_click" | "triple_click" | "shift_click"
    x: int
    y: int


class SelectionGestureDetector:
    """Pure state machine detecting drag, double-click, triple-click, and Shift+Click selections."""

    def __init__(
        self,
        drag_min_px: float = 6.0,
        drag_min_s: float = 0.03,
        drag_max_s: float = 10.0,
        double_click_s: float = 0.5,
        click_max_dist_px: float = 6.0,
    ) -> None:
        self.drag_min_px = drag_min_px
        self.drag_min_s = drag_min_s
        self.drag_max_s = drag_max_s
        self.double_click_s = double_click_s
        self.click_max_dist_px = click_max_dist_px

        self._down_pos: tuple[int, int] | None = None
        self._down_ts: float = 0.0
        self._down_rect: Rect | None = None
        self._down_hwnd: int | None = None

        self._click_count: int = 0
        self._last_click_up_pos: tuple[int, int] | None = None
        self._last_click_up_ts: float = 0.0

    def reset(self) -> None:
        """Reset transient pointer state."""
        self._down_pos = None
        self._click_count = 0
        self._last_click_up_pos = None

    def on_left_down(
        self,
        x: int,
        y: int,
        timestamp: float,
        window_rect: Rect | None = None,
        hwnd: int | None = None,
    ) -> None:
        """Record mouse-down coordinates and foreground window geometry."""
        self._down_pos = (x, y)
        self._down_ts = timestamp
        self._down_rect = window_rect
        self._down_hwnd = hwnd

    def on_left_up(
        self,
        x: int,
        y: int,
        timestamp: float,
        window_rect: Rect | None = None,
        hwnd: int | None = None,
        shift_held: bool = False,
    ) -> GestureResult | None:
        """Evaluate mouse-up event and return GestureResult if a selection gesture occurred."""
        if self._down_pos is None:
            return None

        dx = x - self._down_pos[0]
        dy = y - self._down_pos[1]
        dist = math.hypot(dx, dy)
        duration = max(0.0, timestamp - self._down_ts)

        down_rect = self._down_rect
        down_hwnd = self._down_hwnd
        self._down_pos = None

        # Reject window drag or resize (same hwnd moved/resized during drag)
        if (
            down_rect is not None
            and window_rect is not None
            and (down_hwnd is None or hwnd is None or down_hwnd == hwnd)
            and down_rect != window_rect
        ):
            self._click_count = 0
            return None

        # 1. Drag selection
        if dist >= self.drag_min_px and self.drag_min_s <= duration <= self.drag_max_s:
            self._click_count = 0
            return GestureResult(kind="drag", x=x, y=y)

        # 2. Shift+Click range extension selection
        if shift_held and duration <= 2.0:
            self._click_count = 0
            return GestureResult(kind="shift_click", x=x, y=y)

        # 3. Multi-click (double-click / triple-click) word or paragraph selection
        if dist <= self.click_max_dist_px and duration <= 0.35:
            if (
                self._last_click_up_pos is not None
                and (timestamp - self._last_click_up_ts) <= self.double_click_s
                and math.hypot(
                    x - self._last_click_up_pos[0],
                    y - self._last_click_up_pos[1],
                )
                <= self.click_max_dist_px
            ):
                self._click_count += 1
            else:
                self._click_count = 1

            self._last_click_up_pos = (x, y)
            self._last_click_up_ts = timestamp

            if self._click_count == 2:
                return GestureResult(kind="double_click", x=x, y=y)
            if self._click_count >= 3:
                self._click_count = 0
                return GestureResult(kind="triple_click", x=x, y=y)
            return None

        self._click_count = 0
        return None


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", _POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", _POINT),
    ]


def _init_win32_dlls():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # 64-bit safe Win32 signatures (prevents LPARAM/HHOOK/HWND OverflowError)
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.HINSTANCE,
        wintypes.DWORD,
    ]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK

    user32.CallNextHookEx.argtypes = [
        wintypes.HHOOK,
        ctypes.c_int,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t

    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL

    user32.GetMessageW.argtypes = [
        ctypes.POINTER(_MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.GetMessageW.restype = ctypes.c_int

    user32.PeekMessageW.argtypes = [
        ctypes.POINTER(_MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.PeekMessageW.restype = wintypes.BOOL

    user32.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL

    user32.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t

    user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostThreadMessageW.restype = wintypes.BOOL

    user32.RegisterHotKey.argtypes = [
        wintypes.HWND,
        ctypes.c_int,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.RegisterHotKey.restype = wintypes.BOOL

    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL

    user32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    user32.WindowFromPoint.argtypes = [_POINT]
    user32.WindowFromPoint.restype = wintypes.HWND

    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    user32.GetDoubleClickTime.argtypes = []
    user32.GetDoubleClickTime.restype = wintypes.UINT

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE

    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    return user32, kernel32


_USER32, _KERNEL32 = _init_win32_dlls() if os.name == "nt" else (None, None)


def _get_window_rect(hwnd: int) -> Rect | None:
    if not hwnd or _USER32 is None:
        return None
    rect = wintypes.RECT()
    if _USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return None


def _get_window_pid(hwnd: int) -> int:
    if not hwnd or _USER32 is None:
        return 0
    pid = wintypes.DWORD(0)
    _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def get_process_name_by_hwnd(hwnd: int) -> str:
    """Return executable basename (e.g. 'chrome.exe') for a window handle."""
    if _KERNEL32 is None:
        return ""
    pid = _get_window_pid(hwnd)
    if pid <= 0:
        return ""
    handle = _KERNEL32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if _KERNEL32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return Path(buf.value).name.lower()
        return ""
    finally:
        _KERNEL32.CloseHandle(handle)


def _is_shift_held() -> bool:
    if _USER32 is None:
        return False
    return bool(_USER32.GetAsyncKeyState(VK_SHIFT) & 0x8000)


class Win32GlobalInputMonitor:
    """Manages WH_MOUSE_LL hook and RegisterHotKey in a dedicated Win32 message thread."""

    HOTKEY_ID = 1

    def __init__(
        self,
        hotkey: str = "Alt+E",
        on_selection_gesture: Callable[[int, int, str, str], None] | None = None,
        on_hotkey: Callable[[int, int, str], None] | None = None,
        on_outside_click: Callable[[int, int], None] | None = None,
        is_blacklisted: Callable[[str], bool] | None = None,
    ) -> None:
        self.hotkey = hotkey
        self.on_selection_gesture = on_selection_gesture
        self.on_hotkey = on_hotkey
        self.on_outside_click = on_outside_click
        self.is_blacklisted = is_blacklisted

        double_click_ms = (_USER32.GetDoubleClickTime() if _USER32 else 500) or 500
        self._detector = SelectionGestureDetector(
            double_click_s=max(0.25, min(1.0, double_click_ms / 1000.0))
        )
        self._own_pid = os.getpid()
        self._queue: queue.Queue[tuple[int, int, int, float, bool]] = queue.Queue(maxsize=256)
        self._stop_event = threading.Event()
        self._hook_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._hook_thread_id: int = 0
        self._hook_handle: int = 0
        self._hook_proc_ref = None  # prevent garbage collection
        self._hotkey_lock = threading.Lock()
        self._hotkey_registered = False

    def start(self) -> None:
        """Start the Win32 message-loop thread and event worker thread."""
        if _USER32 is None or _KERNEL32 is None:
            return
        if self._hook_thread and self._hook_thread.is_alive():
            return
        self._stop_event.clear()
        self._worker_thread = threading.Thread(
            target=self._worker_loop, name="AgyHookWorker", daemon=True
        )
        self._worker_thread.start()

        ready = threading.Event()
        self._hook_thread = threading.Thread(
            target=self._message_loop,
            args=(ready,),
            name="AgyWin32MessageLoop",
            daemon=True,
        )
        self._hook_thread.start()
        ready.wait(timeout=2.0)

    def stop(self) -> None:
        """Unhook, unregister hotkey, and stop threads cleanly."""
        self._stop_event.set()
        if self._hook_thread_id and _USER32 is not None:
            _USER32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
        if self._hook_thread and self._hook_thread.is_alive():
            self._hook_thread.join(timeout=2.0)
        try:
            self._queue.put_nowait((0, 0, 0, 0.0, False))
        except queue.Full:
            pass
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)

    def update_hotkey(self, new_hotkey: str) -> None:
        """Update global hotkey live on the Win32 message-loop thread."""
        with self._hotkey_lock:
            self.hotkey = new_hotkey
        if self._hook_thread_id and _USER32 is not None:
            _USER32.PostThreadMessageW(
                self._hook_thread_id, WM_APP_REBIND_HOTKEY, 0, 0
            )

    def _register_current_hotkey(self) -> None:
        if _USER32 is None:
            return
        if self._hotkey_registered:
            _USER32.UnregisterHotKey(None, self.HOTKEY_ID)
            self._hotkey_registered = False
        with self._hotkey_lock:
            hk = self.hotkey
        try:
            mods, vk = parse_hotkey(hk)
        except ValueError:
            return
        if _USER32.RegisterHotKey(None, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            self._hotkey_registered = True

    def _message_loop(self, ready: threading.Event) -> None:
        assert _USER32 is not None and _KERNEL32 is not None
        self._hook_thread_id = int(_KERNEL32.GetCurrentThreadId())

        # Ensure message queue exists
        msg = _MSG()
        _USER32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        hook_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
        )

        def _low_level_mouse_proc(n_code: int, w_param: int, l_param: int) -> int:
            try:
                if n_code >= 0 and w_param in (
                    WM_LBUTTONDOWN,
                    WM_LBUTTONUP,
                    WM_RBUTTONDOWN,
                ):
                    info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                    if not (info.flags & (LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED)):
                        try:
                            self._queue.put_nowait(
                                (
                                    int(w_param),
                                    int(info.pt.x),
                                    int(info.pt.y),
                                    time.monotonic(),
                                    _is_shift_held(),
                                )
                            )
                        except queue.Full:
                            pass
            except Exception:
                pass
            return int(_USER32.CallNextHookEx(None, n_code, w_param, l_param))

        self._hook_proc_ref = hook_type(_low_level_mouse_proc)
        hook_ptr = _USER32.SetWindowsHookExW(
            WH_MOUSE_LL,
            ctypes.cast(self._hook_proc_ref, ctypes.c_void_p),
            None,
            0,
        )
        self._hook_handle = int(hook_ptr or 0)
        self._register_current_hotkey()
        ready.set()

        while not self._stop_event.is_set():
            ret = _USER32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                pt = _POINT()
                _USER32.GetCursorPos(ctypes.byref(pt))
                fg_hwnd = int(_USER32.GetForegroundWindow() or 0)
                proc_name = get_process_name_by_hwnd(fg_hwnd)
                if self.on_hotkey:
                    self.on_hotkey(int(pt.x), int(pt.y), proc_name)
            elif msg.message == WM_APP_REBIND_HOTKEY:
                self._register_current_hotkey()
            else:
                _USER32.TranslateMessage(ctypes.byref(msg))
                _USER32.DispatchMessageW(ctypes.byref(msg))

        if self._hotkey_registered:
            _USER32.UnregisterHotKey(None, self.HOTKEY_ID)
            self._hotkey_registered = False
        if self._hook_handle:
            _USER32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = 0

    def _worker_loop(self) -> None:
        assert _USER32 is not None
        while not self._stop_event.is_set():
            try:
                msg_id, x, y, ts, shift_held = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if self._stop_event.is_set() or msg_id == 0:
                break

            pt = _POINT(x, y)
            hwnd_at_pt = int(_USER32.WindowFromPoint(pt) or 0)
            root_hwnd = (
                int(_USER32.GetAncestor(hwnd_at_pt, 2) or hwnd_at_pt)
                if hwnd_at_pt
                else 0
            )
            clicked_own_window = _get_window_pid(root_hwnd) == self._own_pid

            if msg_id in (WM_LBUTTONDOWN, WM_RBUTTONDOWN):
                if clicked_own_window:
                    self._detector.reset()
                    continue
                if self.on_outside_click:
                    self.on_outside_click(x, y)
                if msg_id == WM_LBUTTONDOWN:
                    fg_hwnd = int(_USER32.GetForegroundWindow() or root_hwnd)
                    self._detector.on_left_down(
                        x,
                        y,
                        ts,
                        window_rect=_get_window_rect(fg_hwnd),
                        hwnd=fg_hwnd,
                    )
            elif msg_id == WM_LBUTTONUP:
                if clicked_own_window:
                    self._detector.reset()
                    continue
                fg_hwnd = int(_USER32.GetForegroundWindow() or root_hwnd)
                gesture = self._detector.on_left_up(
                    x,
                    y,
                    ts,
                    window_rect=_get_window_rect(fg_hwnd),
                    hwnd=fg_hwnd,
                    shift_held=shift_held,
                )
                if gesture is None:
                    continue
                proc_name = get_process_name_by_hwnd(fg_hwnd)
                if self.is_blacklisted and self.is_blacklisted(proc_name):
                    continue
                if self.on_selection_gesture:
                    self.on_selection_gesture(
                        gesture.x, gesture.y, proc_name, gesture.kind
                    )
