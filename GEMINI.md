# AGY Word Explain (`agy-word-explain`) Project Rules

## 1. Platform & Win64 `ctypes` Invariants
- Every Win32 API bound via `ctypes` (`SetWindowsHookExW`, `CallNextHookEx`, `SendInput`, `WindowFromPoint`, `GetWindowRect`, `GetClipboardSequenceNumber`, etc.) **must** declare explicit 64-bit safe `argtypes` and `restype` (`LRESULT`, `WPARAM`, `LPARAM`, `HANDLE`, `HWND`, `ULONG_PTR`).
- `_INPUT` union struct for `SendInput` must measure **40 bytes** on 64-bit Windows (`ctypes.sizeof(_INPUT) == 40`); never drop the `MOUSEINPUT`/`HARDWAREINPUT` members from the union.
- Low-level hooks (`WH_MOUSE_LL`) must never perform blocking I/O, COM calls, or synchronous capture inside the hook proc; always enqueue minimal tuples and call `CallNextHookEx(None, ...)` in a `try/except` block.
- Keep cursor positioning DPI-aware using `QCursor.pos()` when placing Qt popups/toolbars rather than mixing raw Win32 physical pixels with Qt logical coordinates.

## 2. PySide6 UI & Qt6 `QTextDocument` Constraints
- Never use `QGraphicsDropShadowEffect` on frameless transparent popups or 60fps animated `QProgressBar` (use native `QPainter` soft shadows and lightweight timer text updates instead).
- Preserve popup/toolbar visibility across Settings opening (`⚙`), model dropdown interaction, and brief focus transitions using grace windows + `frameGeometry()` hit testing.
- In `math_render.py` / `markdown_render.py`:
  - Never wrap a `<table>` inside a styled `<div>` for `QTextDocument` (Qt injects an empty `<p><br /></p>` above the table); use `<table width="100%">` directly as the display math card.
  - Every inner layout `<table>` and `<td>` inside math HTML must carry explicit inline `border: none; margin: 0; width: auto;` so global Markdown table borders do not leak into stacked fractions or matrices.
  - Always extract LaTeX math **before** `markdown.markdown(...)` and protect code blocks, inline code spans, escaped `\$`, and currency numbers (`$100`, `$100-$200`).

## 3. Product, Packaging & Privacy Guardrails
- **Credentials & Branding**: Never log, print, or persist `ANTIGRAVITY_CSRF_TOKEN`. Never reintroduce deprecated third-party branding names in code, manifests, skills, or docs.
- **Defaults**: System tray icon stays hidden by default (`show_tray_icon: false`); temporary explanation conversations default to auto-deletion on card close (`conversation_cleanup: "delete"`) unless explicitly kept via `保留到 AGY`.
- **Dual Distribution Parity**: Keep `scripts/run_mcp_server.py`, `scripts/run_sidecar.py`, `src/agy_word_explain/mcp_server.py`, and `scripts/install.ps1` compatible with **both** Python source installs (`venv` / Conda) and PyInstaller frozen `.exe` bundles (`getattr(sys, "frozen", False)`), with zero machine-specific paths in tracked files.
- **Verification**: Run the full test suite (`pytest -v`) and verify plugin packaging syntax/tests before committing.
