"""Light and dark QSS themes for desktop floating UI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePalette:
    bg: str
    card_bg: str
    surface: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    btn_hover: str
    danger: str


LIGHT_PALETTE = ThemePalette(
    bg="#FFFFFF",
    card_bg="#FFFFFF",
    surface="#F5F7FA",
    border="#E4E7ED",
    text="#1F2328",
    muted="#646A73",
    accent="#1677FF",
    accent_hover="#4096FF",
    accent_soft="#E6F4FF",
    btn_hover="#F0F3F8",
    danger="#E5484D",
)

DARK_PALETTE = ThemePalette(
    bg="#1E2025",
    card_bg="#23262D",
    surface="#2B2F38",
    border="#383D47",
    text="#E6EDF3",
    muted="#AEB7C4",
    accent="#4E9BFF",
    accent_hover="#6EB0FF",
    accent_soft="#1E3352",
    btn_hover="#313641",
    danger="#F26368",
)


def get_palette(theme: str) -> ThemePalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE


def build_toolbar_qss(theme: str = "light") -> str:
    p = get_palette(theme)
    return f"""
    QFrame#ToolbarCard {{
        background-color: {p.card_bg};
        border: 1px solid {p.border};
        border-radius: 18px;
    }}
    QPushButton#ActionBtn {{
        background-color: transparent;
        color: {p.text};
        border: none;
        border-radius: 12px;
        padding: 5px 10px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QPushButton#ActionBtn:hover {{
        background-color: {p.accent_soft};
        color: {p.accent};
    }}
    QPushButton#IconBtn {{
        background-color: transparent;
        color: {p.muted};
        border: none;
        border-radius: 11px;
        padding: 4px 7px;
        font-size: 12.5px;
    }}
    QPushButton#IconBtn:hover {{
        background-color: {p.btn_hover};
        color: {p.text};
    }}
    QFrame#Divider {{
        background-color: {p.border};
        max-width: 1px;
        min-width: 1px;
        margin: 4px 2px;
    }}
    """


def build_popup_qss(theme: str = "light") -> str:
    p = get_palette(theme)
    return f"""
    QWidget {{
        color: {p.text};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    }}
    QFrame#PopupCard {{
        background-color: {p.card_bg};
        border: 1px solid {p.border};
        border-radius: 14px;
    }}
    QProgressBar {{
        background-color: {p.surface};
        border: none;
        border-radius: 2px;
    }}
    QProgressBar::chunk {{
        background-color: {p.accent};
        border-radius: 2px;
    }}
    QWidget#HeaderBar {{
        background-color: {p.surface};
        border-top-left-radius: 13px;
        border-top-right-radius: 13px;
        border-bottom: 1px solid {p.border};
    }}
    QLabel#TitleBadge {{
        color: {p.text};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#ModelPill {{
        background-color: transparent;
        color: {p.muted};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 2px 6px;
        font-size: 11px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    }}
    QPushButton#ModelPill:hover {{
        background-color: {p.btn_hover};
        color: {p.text};
    }}
    QPushButton#ModelPill:checked {{
        background-color: {p.accent_soft};
        color: {p.accent};
        border: 1px solid {p.accent};
        font-weight: 600;
    }}
    QComboBox#ModelCombo {{
        background-color: {p.bg};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 11.5px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    }}
    QComboBox#ModelCombo:hover {{
        border: 1px solid {p.accent};
    }}
    QComboBox#ModelCombo::drop-down {{
        border: none;
        width: 16px;
    }}
    QComboBox#ModelCombo QAbstractItemView {{
        background-color: {p.card_bg};
        color: {p.text};
        border: 1px solid {p.border};
        selection-background-color: {p.accent_soft};
        selection-color: {p.text};
    }}
    QPushButton#HeaderToolBtn {{
        background-color: transparent;
        color: {p.muted};
        border: none;
        border-radius: 8px;
        padding: 3px 7px;
        font-size: 12px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    }}
    QPushButton#HeaderToolBtn:hover {{
        background-color: {p.btn_hover};
        color: {p.text};
    }}
    QPushButton#HeaderToolBtn:checked {{
        background-color: {p.accent_soft};
        color: {p.accent};
    }}
    QFrame#QuoteBox {{
        background-color: {p.surface};
        border-bottom: 1px solid {p.border};
    }}
    QLabel#QuoteLabel {{
        color: {p.muted};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QTextBrowser#ContentView {{
        background-color: {p.card_bg};
        color: {p.text};
        border: none;
        padding: 10px 14px;
        selection-background-color: {p.accent_soft};
    }}
    QLabel#StatusLabel {{
        color: {p.muted};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QFrame#FooterBar {{
        background-color: {p.surface};
        border-bottom-left-radius: 13px;
        border-bottom-right-radius: 13px;
        border-top: 1px solid {p.border};
    }}
    QLineEdit#FollowupInput {{
        background-color: {p.bg};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 10px;
        padding: 5px 10px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12.5px;
    }}
    QLineEdit#FollowupInput:focus {{
        border: 1px solid {p.accent};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {p.accent};
        color: #FFFFFF;
        border: none;
        border-radius: 10px;
        padding: 5px 12px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#PrimaryBtn:disabled {{
        background-color: {p.border};
        color: {p.muted};
    }}
    QPushButton#SecondaryBtn {{
        background-color: {p.bg};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 9px;
        padding: 4px 9px;
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QPushButton#SecondaryBtn:hover {{
        background-color: {p.btn_hover};
    }}
    QPushButton#CancelBtn {{
        background-color: transparent;
        color: {p.danger};
        border: 1px solid {p.danger};
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 11.5px;
    }}
    """


def build_dialog_qss(theme: str = "light") -> str:
    p = get_palette(theme)
    return f"""
    QDialog, QMessageBox {{
        background-color: {p.bg};
        color: {p.text};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 12.5px;
    }}
    QWidget {{
        color: {p.text};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    }}
    QLabel {{
        color: {p.text};
        background-color: transparent;
    }}
    QCheckBox {{
        color: {p.text};
        background-color: transparent;
        spacing: 6px;
    }}
    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border: 1px solid {p.muted};
        border-radius: 4px;
        background-color: {p.bg};
    }}
    QCheckBox::indicator:checked {{
        border: 1px solid {p.accent};
        background-color: {p.accent};
    }}
    QTabWidget::pane {{
        border: 1px solid {p.border};
        border-radius: 8px;
        background-color: {p.card_bg};
    }}
    QTabWidget > QWidget, QStackedWidget > QWidget {{
        background-color: {p.card_bg};
        color: {p.text};
    }}
    QTabBar::tab {{
        background-color: {p.surface};
        color: {p.muted};
        padding: 7px 14px;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        margin-right: 2px;
    }}
    QTabBar::tab:selected {{
        background-color: {p.card_bg};
        color: {p.accent};
        font-weight: 600;
    }}
    QLineEdit, QPlainTextEdit, QComboBox, QListWidget {{
        background-color: {p.bg};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 5px;
        selection-background-color: {p.accent_soft};
        selection-color: {p.text};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.card_bg};
        color: {p.text};
        border: 1px solid {p.border};
        selection-background-color: {p.accent_soft};
        selection-color: {p.text};
    }}
    QListWidget::item {{
        color: {p.text};
        padding: 4px 6px;
    }}
    QListWidget::item:selected {{
        background-color: {p.accent_soft};
        color: {p.text};
    }}
    QPushButton {{
        background-color: {p.surface};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 5px 12px;
    }}
    QPushButton:hover {{
        background-color: {p.btn_hover};
    }}
    QPushButton#SaveBtn {{
        background-color: {p.accent};
        color: #FFFFFF;
        border: none;
        font-weight: 600;
    }}
    QPushButton#SaveBtn:hover {{
        background-color: {p.accent_hover};
    }}
    """
