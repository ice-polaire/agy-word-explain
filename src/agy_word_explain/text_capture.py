"""Hybrid Windows text capture engine: UI Automation first, safe clipboard fallback."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import logging
import re
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

CF_TEXT = 1
CF_UNICODETEXT = 13
CF_OEMTEXT = 7
CF_HDROP = 15
CF_DIB = 8
CF_DIBV5 = 17

# Formats backed by HGLOBAL memory safe to snapshot/restore directly as bytes
_SAFE_STANDARD_FORMATS = {CF_TEXT, CF_UNICODETEXT, CF_OEMTEXT, CF_HDROP, CF_DIB, CF_DIBV5}
_MAX_FORMAT_BYTES = 10 * 1024 * 1024  # 10 MB per format cap

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]")


def normalize_and_validate_text(
    text: str | None,
    min_chars_cjk: int = 1,
    min_chars_ascii: int = 2,
    max_chars: int = 6000,
) -> str | None:
    """Clean captured text and filter empty/too-short selections."""
    if not text:
        return None
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        return None
    has_cjk = bool(_CJK_RE.search(cleaned))
    min_len = min_chars_cjk if has_cjk else min_chars_ascii
    if len(cleaned) < min_len:
        return None
    if max_chars > 0 and len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned


class UiaReader(Protocol):
    """Protocol for reading selected text via UI Automation."""

    def get_selected_text(self) -> str | None:
        ...


class ClipboardBackend(Protocol):
    """Protocol for sequence-checked clipboard copy + restore fallback."""

    def get_sequence_number(self) -> int:
        ...

    def wait_modifiers_released(self, timeout_s: float = 0.25) -> None:
        ...

    def snapshot_clipboard(self) -> dict[int, bytes] | None:
        ...

    def restore_clipboard(self, snapshot: dict[int, bytes] | None) -> None:
        ...

    def send_copy_shortcut(self) -> None:
        ...

    def read_unicode_text(self) -> str | None:
        ...


class Win32UiaReader:
    """Reads selected text from the focused Windows element using UIAutomationCore."""

    UIA_TEXT_PATTERN_ID = 10014

    def get_selected_text(self) -> str | None:
        try:
            import comtypes
            import comtypes.client as cc
        except ImportError:
            return None

        com_initialized = False
        try:
            comtypes.CoInitialize()
            com_initialized = True
            uia_mod = cc.GetModule("UIAutomationCore.dll")
            uia = cc.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia_mod.IUIAutomation,
            )
            focused = uia.GetFocusedElement()
            if not focused:
                return None
            pattern_unk = focused.GetCurrentPattern(self.UIA_TEXT_PATTERN_ID)
            if not pattern_unk:
                return None
            text_pattern = pattern_unk.QueryInterface(uia_mod.IUIAutomationTextPattern)
            ranges = text_pattern.GetSelection()
            if not ranges or ranges.Length == 0:
                return None
            parts: list[str] = []
            for idx in range(ranges.Length):
                rng = ranges.GetElement(idx)
                txt = rng.GetText(-1)
                if txt:
                    parts.append(txt)
            joined = "".join(parts)
            return joined if joined.strip() else None
        except Exception:
            return None
        finally:
            if com_initialized:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass


logger = logging.getLogger("agy_word_explain")


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _init_clipboard_user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetClipboardSequenceNumber.argtypes = []
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    return user32


_CLIP_USER32 = _init_clipboard_user32() if sys.platform == "win32" else None


def _key_input(vk: int, key_up: bool = False) -> _INPUT:
    flags = KEYEVENTF_KEYUP if key_up else 0
    scan = int(_CLIP_USER32.MapVirtualKeyW(vk, 0)) if _CLIP_USER32 is not None else 0
    return _INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
        ),
    )


class Win32ClipboardBackend:
    """Safe Win32 clipboard copy + multi-format snapshot restoration."""

    def get_sequence_number(self) -> int:
        if _CLIP_USER32 is None:
            return 0
        return int(_CLIP_USER32.GetClipboardSequenceNumber())

    def wait_modifiers_released(self, timeout_s: float = 0.25) -> None:
        if _CLIP_USER32 is None:
            return
        deadline = time.monotonic() + timeout_s
        watched = (VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN)
        while time.monotonic() < deadline:
            if not any(_CLIP_USER32.GetAsyncKeyState(vk) & 0x8000 for vk in watched):
                return
            time.sleep(0.015)

        # Ensure stray Alt/Shift/Win don't corrupt Ctrl+C
        releases = [
            _key_input(vk, key_up=True)
            for vk in watched
            if _CLIP_USER32.GetAsyncKeyState(vk) & 0x8000
        ]
        if releases:
            arr = (_INPUT * len(releases))(*releases)
            _CLIP_USER32.SendInput(len(releases), arr, ctypes.sizeof(_INPUT))

    def snapshot_clipboard(self) -> dict[int, bytes] | None:
        try:
            import win32clipboard
        except ImportError:
            return None

        snapshot: dict[int, bytes] = {}
        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    fmt = win32clipboard.EnumClipboardFormats(0)
                    while fmt:
                        # Custom registered formats are >= 0xC000 and are HGLOBAL-backed
                        if fmt in _SAFE_STANDARD_FORMATS or fmt >= 0xC000:
                            try:
                                data = win32clipboard.GetClipboardData(fmt)
                                if isinstance(data, str):
                                    raw = data.encode("utf-16-le") + b"\x00\x00"
                                elif isinstance(data, (bytes, bytearray)):
                                    raw = bytes(data)
                                else:
                                    raw = b""
                                if raw and len(raw) <= _MAX_FORMAT_BYTES:
                                    snapshot[fmt] = raw
                            except Exception:
                                pass
                        fmt = win32clipboard.EnumClipboardFormats(fmt)
                    return snapshot
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.015)
        return None

    def restore_clipboard(self, snapshot: dict[int, bytes] | None) -> None:
        if snapshot is None:
            return
        try:
            import win32clipboard
        except ImportError:
            return

        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    for fmt, raw in snapshot.items():
                        try:
                            if fmt == CF_UNICODETEXT:
                                text = raw.decode("utf-16-le", errors="ignore").rstrip("\x00")
                                win32clipboard.SetClipboardData(fmt, text)
                            else:
                                win32clipboard.SetClipboardData(fmt, raw)
                        except Exception:
                            pass
                    return
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.015)

    def send_copy_shortcut(self) -> None:
        if _CLIP_USER32 is None:
            return
        inputs = (
            _key_input(VK_CONTROL, key_up=False),
            _key_input(ord("C"), key_up=False),
            _key_input(ord("C"), key_up=True),
            _key_input(VK_CONTROL, key_up=True),
        )
        arr = (_INPUT * len(inputs))(*inputs)
        sent = _CLIP_USER32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
        if sent != len(inputs):
            logger.warning(
                "SendInput sent %d/%d events (winerror=%d)",
                sent,
                len(inputs),
                ctypes.get_last_error(),
            )

    def read_unicode_text(self) -> str | None:
        try:
            import win32clipboard
        except ImportError:
            return None

        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                try:
                    if win32clipboard.IsClipboardFormatAvailable(CF_UNICODETEXT):
                        data = win32clipboard.GetClipboardData(CF_UNICODETEXT)
                        return str(data) if data is not None else None
                    if win32clipboard.IsClipboardFormatAvailable(CF_TEXT):
                        data = win32clipboard.GetClipboardData(CF_TEXT)
                        if isinstance(data, bytes):
                            return data.decode("mbcs", errors="replace")
                        return str(data)
                    return None
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                time.sleep(0.015)
        return None


@dataclass
class CaptureResult:
    """Result returned by SelectionCaptureEngine."""

    text: str
    source: str  # "uia" | "clipboard"


class SelectionCaptureEngine:
    """Captures selected text across all Windows apps with UIA-first + safe clipboard fallback."""

    def __init__(
        self,
        uia_reader: UiaReader | None = None,
        clipboard: ClipboardBackend | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        time_fn: Callable[[], float] = time.monotonic,
        settle_delay_s: float = 0.055,
        clipboard_timeout_s: float = 0.30,
        poll_step_s: float = 0.015,
    ) -> None:
        self.uia_reader = uia_reader or Win32UiaReader()
        self.clipboard = clipboard or Win32ClipboardBackend()
        self.sleep_fn = sleep_fn
        self.time_fn = time_fn
        self.settle_delay_s = settle_delay_s
        self.clipboard_timeout_s = clipboard_timeout_s
        self.poll_step_s = poll_step_s

    def capture(
        self,
        min_chars_cjk: int = 1,
        min_chars_ascii: int = 2,
        max_chars: int = 6000,
    ) -> CaptureResult | None:
        """Capture currently selected text from the active application."""
        if self.settle_delay_s > 0:
            self.sleep_fn(self.settle_delay_s)

        # Layer 1: UI Automation (zero clipboard side-effects)
        uia_raw = self.uia_reader.get_selected_text()
        uia_clean = normalize_and_validate_text(
            uia_raw,
            min_chars_cjk=min_chars_cjk,
            min_chars_ascii=min_chars_ascii,
            max_chars=max_chars,
        )
        if uia_clean:
            return CaptureResult(text=uia_clean, source="uia")

        # Layer 2: Safe sequence-checked Ctrl+C fallback with clipboard restoration
        self.clipboard.wait_modifiers_released(timeout_s=0.25)
        snapshot = self.clipboard.snapshot_clipboard()
        seq_before = self.clipboard.get_sequence_number()
        self.clipboard.send_copy_shortcut()

        deadline = self.time_fn() + self.clipboard_timeout_s
        changed = False
        while self.time_fn() < deadline:
            if self.clipboard.get_sequence_number() != seq_before:
                changed = True
                break
            self.sleep_fn(self.poll_step_s)

        if not changed:
            return None

        copied_raw = self.clipboard.read_unicode_text()
        self.clipboard.restore_clipboard(snapshot)
        copied_clean = normalize_and_validate_text(
            copied_raw,
            min_chars_cjk=min_chars_cjk,
            min_chars_ascii=min_chars_ascii,
            max_chars=max_chars,
        )
        if not copied_clean:
            return None
        return CaptureResult(text=copied_clean, source="clipboard")
