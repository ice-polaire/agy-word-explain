"""Unit tests for selection gesture state machine and hotkey parser."""

import pytest

from agy_word_explain.win32_hook import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    SelectionGestureDetector,
    parse_hotkey,
)


def test_parse_hotkey_variants():
    assert parse_hotkey("Alt+E") == (MOD_ALT, ord("E"))
    assert parse_hotkey("Ctrl+Shift+Q") == (MOD_CONTROL | MOD_SHIFT, ord("Q"))
    assert parse_hotkey("Ctrl+F8") == (MOD_CONTROL, 0x6F + 8)

    with pytest.raises(ValueError):
        parse_hotkey("E")
    with pytest.raises(ValueError):
        parse_hotkey("")


def test_drag_selection_succeeds_and_window_move_is_rejected():
    det = SelectionGestureDetector()
    rect = (100, 100, 800, 600)

    # Normal drag selection inside static window
    det.on_left_down(200, 200, 1.0, window_rect=rect, hwnd=1)
    res = det.on_left_up(280, 205, 1.25, window_rect=rect, hwnd=1)
    assert res is not None
    assert res.kind == "drag"

    # Window moved during drag -> rejected!
    det.on_left_down(200, 110, 2.0, window_rect=(100, 100, 800, 600), hwnd=1)
    moved_res = det.on_left_up(250, 150, 2.3, window_rect=(150, 140, 850, 640), hwnd=1)
    assert moved_res is None


def test_double_and_triple_click_detection():
    det = SelectionGestureDetector(double_click_s=0.5)
    rect = (0, 0, 1000, 800)

    det.on_left_down(300, 300, 1.0, window_rect=rect, hwnd=2)
    assert det.on_left_up(300, 300, 1.05, window_rect=rect, hwnd=2) is None

    det.on_left_down(301, 301, 1.18, window_rect=rect, hwnd=2)
    dbl = det.on_left_up(301, 301, 1.22, window_rect=rect, hwnd=2)
    assert dbl is not None and dbl.kind == "double_click"

    det.on_left_down(302, 300, 1.35, window_rect=rect, hwnd=2)
    tri = det.on_left_up(302, 300, 1.40, window_rect=rect, hwnd=2)
    assert tri is not None and tri.kind == "triple_click"


def test_shift_click_range_selection_triggers_with_zero_distance():
    det = SelectionGestureDetector()
    rect = (0, 0, 1000, 800)
    det.on_left_down(420, 350, 3.0, window_rect=rect, hwnd=5)
    res = det.on_left_up(420, 350, 3.05, window_rect=rect, hwnd=5, shift_held=True)
    assert res is not None
    assert res.kind == "shift_click"


def test_single_click_or_micro_jitter_does_not_trigger():
    det = SelectionGestureDetector()
    rect = (0, 0, 1000, 800)
    det.on_left_down(100, 100, 1.0, window_rect=rect, hwnd=3)
    assert det.on_left_up(104, 102, 1.05, window_rect=rect, hwnd=3) is None


def test_win32_64bit_hook_signatures_accept_64bit_lparam():
    import os
    from agy_word_explain import win32_hook

    if os.name != "nt":
        return

    u32 = win32_hook._USER32
    assert u32 is not None
    for fn_name in (
        "SetWindowsHookExW",
        "CallNextHookEx",
        "UnhookWindowsHookEx",
        "WindowFromPoint",
        "GetMessageW",
        "PeekMessageW",
    ):
        fn = getattr(u32, fn_name)
        assert fn.argtypes is not None, f"{fn_name} missing argtypes"
        assert fn.restype is not None, f"{fn_name} missing restype"

    # Must not raise OverflowError for 64-bit LPARAM values (> 32-bit int max)
    res = u32.CallNextHookEx(None, 0, 0x0200, 0x00007FF123456789)
    assert isinstance(res, int)


def test_quick_short_word_drag_triggers():
    det = SelectionGestureDetector()
    rect = (0, 0, 1000, 800)
    det.on_left_down(100, 100, 1.0, window_rect=rect, hwnd=7)
    res = det.on_left_up(108, 100, 1.05, window_rect=rect, hwnd=7)
    assert res is not None
    assert res.kind == "drag"
