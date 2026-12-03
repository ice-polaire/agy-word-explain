"""Unit tests for hybrid UIA + safe clipboard fallback text capture."""

from __future__ import annotations

from agy_word_explain.text_capture import (
    CF_UNICODETEXT,
    SelectionCaptureEngine,
    normalize_and_validate_text,
)


class FakeUia:
    def __init__(self, text: str | None) -> None:
        self.text = text
        self.calls = 0

    def get_selected_text(self) -> str | None:
        self.calls += 1
        return self.text


class FakeClipboard:
    def __init__(self, initial_snapshot: dict[int, bytes], copy_result: str | None) -> None:
        self.seq = 10
        self.snapshot = dict(initial_snapshot)
        self.copy_result = copy_result
        self.restored: dict[int, bytes] | None = None
        self.copy_sent = False
        self.mods_waited = False

    def get_sequence_number(self) -> int:
        return self.seq

    def wait_modifiers_released(self, timeout_s: float = 0.25) -> None:
        self.mods_waited = True

    def snapshot_clipboard(self) -> dict[int, bytes] | None:
        return dict(self.snapshot)

    def restore_clipboard(self, snapshot: dict[int, bytes] | None) -> None:
        self.restored = dict(snapshot) if snapshot is not None else None

    def send_copy_shortcut(self) -> None:
        self.copy_sent = True
        if self.copy_result is not None:
            self.seq += 1

    def read_unicode_text(self) -> str | None:
        return self.copy_result


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


def test_normalize_respects_cjk_vs_ascii_thresholds():
    assert normalize_and_validate_text("词") == "词"
    assert normalize_and_validate_text("a") is None
    assert normalize_and_validate_text("go") == "go"
    assert normalize_and_validate_text("   \x00  ") is None


def test_uia_success_skips_clipboard_completely():
    clock = FakeClock()
    uia = FakeUia("  UI Automation Text  ")
    cb = FakeClipboard({CF_UNICODETEXT: b"keep"}, "should not copy")
    engine = SelectionCaptureEngine(
        uia_reader=uia,
        clipboard=cb,
        sleep_fn=clock.sleep,
        time_fn=clock.time,
    )
    res = engine.capture()
    assert res is not None
    assert res.source == "uia"
    assert res.text == "UI Automation Text"
    assert cb.copy_sent is False


def test_clipboard_fallback_copies_and_restores_original_snapshot():
    clock = FakeClock()
    uia = FakeUia(None)
    orig = {CF_UNICODETEXT: "原始剪贴板".encode("utf-16-le") + b"\x00\x00"}
    cb = FakeClipboard(orig, "PDF Selected Text")
    engine = SelectionCaptureEngine(
        uia_reader=uia,
        clipboard=cb,
        sleep_fn=clock.sleep,
        time_fn=clock.time,
    )
    res = engine.capture()
    assert res is not None
    assert res.source == "clipboard"
    assert res.text == "PDF Selected Text"
    assert cb.mods_waited is True
    assert cb.restored == orig


def test_unchanged_clipboard_sequence_returns_none_without_touching_clipboard():
    clock = FakeClock()
    uia = FakeUia(None)
    orig = {CF_UNICODETEXT: b"old"}
    cb = FakeClipboard(orig, None)
    engine = SelectionCaptureEngine(
        uia_reader=uia,
        clipboard=cb,
        sleep_fn=clock.sleep,
        time_fn=clock.time,
    )
    res = engine.capture()
    assert res is None
    assert cb.copy_sent is True
    assert cb.restored is None


def test_win32_input_struct_size_matches_platform():
    import ctypes
    from agy_word_explain.text_capture import _INPUT

    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(_INPUT) == expected
