"""Neutral professional editor chrome; no color transformation of image data."""
import sys
def studio_style(theme):
    if theme=="dark":
        bg,panel,field,fg,muted,border,hover,selected,accent,disabled=("#20242a","#262b32","#191e24","#e3e7ec","#aeb9c4","#414a55","#353e48","#344b48","#216d55","#8c96a2")
    elif theme=="light":
        bg,panel,field,fg,muted,border,hover,selected,accent,disabled=("#e8ecef","#f8fafb","#ffffff","#20303b","#52616e","#c6cfd6","#e0e9ed","#cce6dc","#176c58","#687781")
    else:
        raise ValueError("Unknown editor theme")
    family="Segoe UI" if sys.platform=="win32" else "Arial" if sys.platform=="darwin" else "DejaVu Sans"
    return f"""
QMainWindow, QWidget {{ background: {bg}; color: {fg}; font-family: "{family}"; font-size: 13px; }}
#panel {{ background: {panel}; border: 1px solid {border}; border-radius: 4px; }}
#panel QLabel {{ background: transparent; }}
#title {{ font-size: 15px; font-weight: 600; }}
#section_title {{ font-size: 14px; font-weight: 600; padding: 3px 0; }}
#badge {{ background: {selected}; color: {fg}; border-radius: 3px; padding: 3px 6px; }}
#muted {{ color: {muted}; font-size: 12px; }}
#status {{ color: {fg}; padding: 3px; }}
QPushButton, QToolButton {{ background: {panel}; color: {fg}; border: 1px solid {border}; border-radius: 4px; padding: 4px; }}
QPushButton:hover, QToolButton:hover {{ background: {hover}; }}
QPushButton:checked, QToolButton:checked {{ background: {selected}; border: 1px solid #489d83; font-weight: 600; }}
QPushButton:disabled, QToolButton:disabled {{ color: {disabled}; background: {bg}; border: 1px solid {border}; }}
QPushButton[iconOnly="true"], QToolButton[iconOnly="true"] {{ padding: 2px; }}
QPushButton[iconOnly="true"]:checked, QToolButton[iconOnly="true"]:checked {{ background: {selected}; border: 2px solid #489d83; }}
QPushButton[iconOnly="true"]:disabled, QToolButton[iconOnly="true"]:disabled {{ background: {bg}; border: 1px solid {border}; }}
#import_button, #save_button, #ai_accept_button {{ background: {accent}; color: white; }}
#import_button:disabled, #save_button:disabled, #ai_accept_button:disabled {{ background: {bg}; color: {disabled}; }}
QListWidget, QTreeWidget, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{ background: {field}; color: {fg}; border: 1px solid {border}; border-radius: 3px; padding: 4px; }}
QListWidget::item {{ padding: 5px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QComboBox QAbstractItemView::item:selected {{ background: {selected}; color: {fg}; }}
QComboBox QAbstractItemView {{ background: {field}; color: {fg}; }}
QTabWidget::pane {{ border: 1px solid {border}; }}
QTabBar::tab {{ background: {bg}; color: {muted}; padding: 5px 7px; }}
QTabBar::tab:selected {{ background: {panel}; color: {fg}; border-bottom: 2px solid #489d83; }}
QScrollArea {{ border: none; }}
QSplitter::handle {{ background: {border}; width: 3px; }}
QToolTip {{ color: {fg}; background: {field}; border: 1px solid {border}; }}
QWidget[compactFocus="true"] QPushButton, QWidget[compactFocus="true"] QToolButton, QWidget[compactFocus="true"] QComboBox {{ padding: 2px; }}
QWidget[compactFocus="true"] #status {{ padding: 0px; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QLineEdit:focus {{ border: 1px solid #489d83; }}
"""
