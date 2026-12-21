"""Dark/light palettes and Qt stylesheets for the desktop shell."""

from __future__ import annotations

PALETTES = {
    "dark": {
        "bg": "rgba(12, 14, 20, 0.97)",
        "bg_soft": "rgba(255, 255, 255, 0.05)",
        "border": "rgba(255, 255, 255, 0.10)",
        "border_focus": "rgba(139, 124, 255, 0.55)",
        "text": "#F2F4F8",
        "muted": "#8B91A0",
        "faint": "#5C6272",
        "accent": "#8B7CFF",
        "ok": "#55D6BE",
        "warn": "#F2C14E",
        "err": "#FF7A85",
        "user_bubble": "rgba(139, 124, 255, 0.16)",
        "bot_bubble": "rgba(255, 255, 255, 0.04)",
    },
    "light": {
        "bg": "rgba(250, 250, 253, 0.98)",
        "bg_soft": "rgba(10, 12, 20, 0.04)",
        "border": "rgba(10, 12, 20, 0.12)",
        "border_focus": "rgba(98, 82, 220, 0.55)",
        "text": "#171A22",
        "muted": "#5A6070",
        "faint": "#8A90A0",
        "accent": "#6252DC",
        "ok": "#1F9E85",
        "warn": "#9A6B00",
        "err": "#C7364A",
        "user_bubble": "rgba(98, 82, 220, 0.12)",
        "bot_bubble": "rgba(10, 12, 20, 0.04)",
    },
}

STATUS_COLORS = {
    "idle": "faint",
    "listening": "accent",
    "thinking": "warn",
    "executing": "accent",
    "error": "err",
}


def palette(theme: str) -> dict[str, str]:
    return PALETTES.get(theme, PALETTES["dark"])


def bar_stylesheet(theme: str) -> str:
    p = palette(theme)
    return f"""
    QWidget#barRoot {{ background: transparent; }}
    QFrame#shell {{
        background: {p['bg']};
        border: 1px solid {p['border']};
        border-radius: 23px;
    }}
    QFrame#shell[focused="true"] {{ border: 1px solid {p['border_focus']}; }}
    QLineEdit#prompt {{
        background: transparent;
        border: none;
        color: {p['text']};
        font-size: 14px;
        selection-background-color: {p['accent']};
    }}
    QLineEdit#prompt::placeholder {{ color: {p['muted']}; }}
    QLabel#hint {{ color: {p['faint']}; font-size: 10px; }}
    QLabel#reply {{
        color: {p['text']};
        background: {p['bot_bubble']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 8px 10px;
        font-size: 12px;
    }}
    QLabel#error {{
        color: {p['err']};
        background: rgba(255, 122, 133, 0.08);
        border: 1px solid rgba(255, 122, 133, 0.3);
        border-radius: 10px;
        padding: 8px 10px;
        font-size: 12px;
    }}
    QFrame#bubble[role="user"] {{ background: {p['user_bubble']}; border-radius: 12px; }}
    QFrame#bubble[role="assistant"] {{ background: {p['bot_bubble']}; border: 1px solid {p['border']}; border-radius: 12px; }}
    QFrame#bubble[role="system"] {{ background: transparent; }}
    QFrame#bubble[error="true"] {{ border: 1px solid {p['err']}; }}
    QLabel#bubbleText {{ color: {p['text']}; font-size: 12px; }}
    QLabel#bubbleMeta {{ color: {p['faint']}; font-size: 10px; }}
    QScrollArea#conversation, QWidget#conversationInner {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 6px; }}
    QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 3px; min-height: 20px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QProgressBar#taskProgress {{ background: {p['bg_soft']}; border: none; border-radius: 2px; }}
    QProgressBar#taskProgress::chunk {{ background: {p['accent']}; border-radius: 2px; }}
    QFrame#taskPanel {{ background: {p['bg_soft']}; border: 1px solid {p['border']}; border-radius: 10px; }}
    QPushButton#mini {{
        background: transparent; border: 1px solid {p['border']}; border-radius: 6px;
        padding: 3px 8px; color: {p['muted']}; font-size: 10px;
    }}
    QPushButton#mini:hover {{ color: {p['text']}; border-color: {p['accent']}; }}
    QPushButton#dangerMini {{
        background: transparent; border: 1px solid {p['err']}; border-radius: 6px;
        padding: 3px 8px; color: {p['err']}; font-size: 10px;
    }}
    QListWidget#history {{
        background: {p['bg_soft']}; border: 1px solid {p['border']};
        border-radius: 8px; color: {p['text']}; font-size: 11px;
    }}
    QListWidget#history::item {{ padding: 4px 6px; }}
    QListWidget#history::item:hover {{ background: {p['user_bubble']}; }}
    QLabel#phase {{ color: {p['muted']}; font-size: 10px; }}
    QPushButton#quitButton {{
        background: transparent; border: none; color: {p['faint']};
        font-size: 14px; padding: 0; border-radius: 6px;
    }}
    QPushButton#quitButton:hover {{ color: {p['err']}; background: {p['bg_soft']}; }}
    """


def settings_stylesheet(theme: str) -> str:
    p = palette(theme)
    return f"""
    QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 12px; }}
    QTabWidget::pane {{ border: 1px solid {p['border']}; border-radius: 8px; top: -1px; }}
    QTabBar::tab {{
        background: transparent; color: {p['muted']};
        padding: 8px 14px; border: none;
    }}
    QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; }}
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QListWidget {{
        background: {p['bg_soft']}; border: 1px solid {p['border']};
        border-radius: 6px; padding: 5px 7px; color: {p['text']};
    }}
    QPushButton {{
        background: {p['bg_soft']}; border: 1px solid {p['border']};
        border-radius: 6px; padding: 6px 12px; color: {p['text']};
    }}
    QPushButton:hover {{ border-color: {p['accent']}; }}
    QPushButton#primary {{ background: {p['accent']}; color: #0B0D12; border: none; font-weight: 600; }}
    QPushButton#danger {{ background: transparent; color: {p['err']}; border: 1px solid {p['err']}; }}
    QLabel#muted {{ color: {p['muted']}; }}
    QLabel#ok {{ color: {p['ok']}; }}
    QLabel#err {{ color: {p['err']}; }}
    QGroupBox {{ border: 1px solid {p['border']}; border-radius: 8px; margin-top: 10px; padding-top: 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {p['muted']}; }}
    """
