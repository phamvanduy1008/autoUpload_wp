"""Shared Lexend typography, semantic colors, and persisted light/dark themes."""
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette, QPainter, QFontMetrics
from PySide6.QtWidgets import QApplication, QStyledItemDelegate, QStyleOptionViewItem, QStyle

PALETTES = {
    'light': {
        'bg':'#f3f5fb','surface':'#ffffff','inset':'#f7f9fd','border':'#e0e5f1',
        'text':'#16233e','muted':'#50607b','subtle':'#63728b','hover':'#eef2fb',
        'blue':'#3f5cdb','blueHover':'#304cce','blueFill':'#edf1ff','blueBorder':'#cdd7ff',
        'purple':'#8052cd','purpleFill':'#f3edff','purpleBorder':'#e0d1fa',
        'cyan':'#087d9d','cyanFill':'#e8f7fc','cyanBorder':'#bde8f3',
        'green':'#147a57','greenFill':'#e9f8f0','greenBorder':'#bde7d3',
        'amber':'#874700','amberFill':'#fff0d1','amberBorder':'#ebc888',
        'red':'#b84259','redFill':'#fff0f3','redBorder':'#f3c8d1',
        'disabled':'#edf0f6','disabledText':'#8d99af','selection':'#e9eeff',
    },
    'dark': {
        'bg':'#101522','surface':'#192131','inset':'#141c2b','border':'#2d3950',
        'text':'#e4eaf8','muted':'#a4b1ca','subtle':'#899bb9','hover':'#26324a',
        'blue':'#9aafff','blueHover':'#5674f1','blueFill':'#25345d','blueBorder':'#3b518c',
        'purple':'#c2a4ff','purpleFill':'#332849','purpleBorder':'#534073',
        'cyan':'#71d7f2','cyanFill':'#173747','cyanBorder':'#285569',
        'green':'#70ddaf','greenFill':'#1b3b36','greenBorder':'#2b6351',
        'amber':'#f2c375','amberFill':'#3d3324','amberBorder':'#695237',
        'red':'#ff9aaf','redFill':'#422a39','redBorder':'#704052',
        'disabled':'#222c40','disabledText':'#7c8da9','selection':'#2a3b64',
    },
}


def colors() -> dict[str, str]:
    app = QApplication.instance()
    return PALETTES.get(app.property('themeMode') if app else 'light', PALETTES['light'])


def role(widget,name):
    if widget.objectName()!=name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.updateGeometry()
        widget.update()


class StatusBadge(QStyledItemDelegate):
    """Paint visible states directly, without creating widgets for each SKU."""
    def paint(self,painter,option,index):
        text=index.data() or ""
        palette=colors()
        tone=index.data(Qt.UserRole) or {
            "Chờ duyệt":"purple","Cần kiểm tra":"amber","Trùng SKU":"red",
            "Lỗi":"red","Đã duyệt":"green","Đã đăng":"green","Đã hẹn":"blue","Hoàn tất":"green",
            "Đang viết…":"blue","Bản nháp":"cyan","Chưa viết":"neutral",
        }.get(text,"cyan")
        opt=QStyleOptionViewItem(option)
        self.initStyleOption(opt,index)
        opt.text=""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem,opt,painter,opt.widget)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        font=QFont(option.font)
        font.setPixelSize(12)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        metrics=QFontMetrics(font)
        width=min(option.rect.width()-4,metrics.horizontalAdvance(text)+20)
        rect=QRect(0,0,width,24)
        rect.moveCenter(option.rect.center())
        ink,fill,edge=("muted","inset","border") if tone=="neutral" else (tone,tone+"Fill",tone+"Border")
        painter.setPen(QColor(palette[edge]))
        painter.setBrush(QColor(palette[fill]))
        painter.drawRoundedRect(rect,8,8)
        painter.setPen(QColor(palette[ink]))
        painter.drawText(rect,Qt.AlignCenter,metrics.elidedText(text,Qt.ElideRight,width-10))
        painter.restore()


_TEMPLATE = Template('''
QWidget { font-family: "Lexend"; font-size: 13px; color: $text; background: transparent; }
QMainWindow, QDialog, QMessageBox { background: $bg; }
QLabel { background: transparent; }
QLabel#headerTitle { font-size: 23px; font-weight: 600; color: $text; }
QLabel#headerSub { color: $muted; font-size: 12px; padding-top: 4px; }
QLabel#brandMark { background: #4e66e8; color: white; border-radius: 12px; }
QFrame#appHeader { background: $surface; border-bottom: 1px solid $border; }
QLabel#sectionTitle { font-size: 18px; font-weight: 600; color: $text; }
QLabel#fieldLabel { font-size: 13px; font-weight: 600; color: $text; margin-top: 4px; }
QLineEdit, QTextEdit, QDateTimeEdit, QSpinBox, QComboBox { background: $inset; color: $text; border: 1px solid $border; border-radius: 7px; padding: 9px 10px; selection-background-color: $selection; selection-color: $text; }
QLineEdit, QDateTimeEdit, QSpinBox, QComboBox { min-height: 20px; }
QLineEdit:hover, QTextEdit:hover, QDateTimeEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: $blueBorder; }
QLineEdit:focus, QTextEdit:focus, QDateTimeEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $blue; background: $surface; }
QLineEdit[invalid="true"] { border-color: $red; }
QLineEdit:disabled, QSpinBox:disabled, QTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled { background: $disabled; color: $disabledText; }
QComboBox { padding-right: 26px; }
QComboBox::drop-down, QDateTimeEdit::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: $surface; color: $text; selection-background-color: $selection; selection-color: $text; border: 1px solid $border; padding: 4px; }
QPushButton { background: $surface; color: $muted; border: 1px solid $border; border-radius: 7px; padding: 8px 12px; font-weight: 400; }
QPushButton:hover { background: $hover; border-color: $blueBorder; }
QPushButton:pressed { background: $selection; }
QPushButton:focus { border-color: $blue; }
QPushButton:disabled, QPushButton#btnPrimary:disabled, QPushButton#btnOk:disabled, QPushButton#btnWarn:disabled, QPushButton#btnDanger:disabled, QPushButton[tone]:disabled, QPushButton#scanButton:disabled { background: $disabled; color: $disabledText; border-color: $border; }
QPushButton#themeToggle { background: $purpleFill; color: $purple; border-color: $purpleBorder; }
QPushButton#themeToggle:hover { border-color: $purple; }
QPushButton#workspaceTab { background: transparent; border: 1px solid transparent; color: $muted; font-size:14px;font-weight:500;padding:11px 14px;text-align:left }
QPushButton#workspaceTab:hover {background:$surface;color:$text}
QPushButton#workspaceTab:checked { background:$blueFill;color:$blue;border-color:$blueBorder;font-weight:600 }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 28px; }
QScrollBar:horizontal { background: transparent; height: 6px; margin: 0; }
QScrollBar::handle:horizontal { background: $border; border-radius: 3px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: $border; }
QToolTip { color: $text; background: $surface; border: 1px solid $border; padding: 8px; font-size: 11px; }
QCalendarWidget { background: $surface; }
QCalendarWidget QAbstractItemView { background: $surface; color: $text; selection-background-color: $selection; selection-color: $text; }
QSpinBox, QDateTimeEdit { padding-right: 24px; }
QSpinBox::up-button, QDateTimeEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none; margin-top: 4px; margin-right: 3px; }
QSpinBox::down-button, QDateTimeEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none; margin-bottom: 4px; margin-right: 3px; }
QSpinBox::up-arrow, QDateTimeEdit::up-arrow { image: url("$assets/chevron-up.svg"); width: 11px; height: 11px; }
QSpinBox::down-arrow, QDateTimeEdit::down-arrow, QComboBox::down-arrow { image: url("$assets/chevron-down.svg"); width: 11px; height: 11px; }

QWidget#panel,QListWidget,QTableWidget,QTextBrowser,QPlainTextEdit {background:$surface;border:1px solid $border;border-radius:12px;alternate-background-color:$inset}
QWidget#appHeader {background:$surface;border-bottom:1px solid $border}
QLabel#heading {color:$text;font-size:19px;font-weight:600}
QLabel#stats {color:$muted;font-weight:500;padding-left:10px}
QLabel#metric {color:$blue;font-size:29px;font-weight:600}
QLabel#summary {background:$blueFill;color:$blue;padding:10px;border-radius:8px;font-weight:500}
QLabel#total {color:$blue;font-weight:600;font-size:14px}
QLabel#status {color:$muted;font-size:12px}
QPushButton#primary {background:#364bdd;border-color:#3045cf;color:white;font-weight:600;font-size:14px;padding:10px 22px;border-radius:9px}
QPushButton#primary:hover {background:#2437bc}
QPushButton#primary:pressed {background:#17298e}
QPushButton#approve {color:$green;background:$greenFill;border-color:$greenBorder;font-weight:600}
QPushButton#approve:hover {border-color:$green}
QPushButton#stop {color:$red;background:$redFill;border-color:$redBorder;font-weight:600}
QLabel#warning {color:$amber;background:$amberFill;border:1px solid $amberBorder;padding:9px;border-radius:8px;font-weight:600}
QLabel#chosen {color:$blue;background:$blueFill;border:1px solid $blueBorder;font-weight:600;padding:7px 12px;border-radius:7px}
QLabel#sectionTitle,QLabel#logTitle {border-left:4px solid $blue;padding-left:9px;font-weight:600}
QLabel#logTitle {font-size:14px}
QWidget#panel QDateEdit,QWidget#panel QSpinBox {font-size:16px;font-weight:600;border-color:$blueBorder}
QPushButton#publish {background:#087855;border-color:#056746;color:white;font-weight:600;font-size:14px;padding:10px 22px;border-radius:9px}
QPushButton#publish:hover {background:#056344}
QPushButton#publish:pressed {background:#044832}
QPushButton#publish:disabled, QPushButton#primary:disabled {background:$disabled;color:$disabledText;border-color:$border}
QPushButton#group {border-radius:10px}
QPushButton#group:checked {background:#3045b7;border-color:#3045b7}
QPushButton#group QLabel {font-size:11px;font-weight:500;color:$muted}
QPushButton#group QLabel#total {font-size:15px;color:$text}
QPushButton#group QLabel[active="true"],QPushButton#group QLabel#total[active="true"] {color:white}
QTableWidget::item {padding:3px}
QTableWidget::item:selected,QListWidget::item:selected {background:$selection;color:$text}
QListWidget::item {padding:10px}
QHeaderView::section {background:$blueFill;color:$text;font-weight:600;padding:9px 5px;border:0;border-bottom:1px solid $blueBorder}
QCheckBox::indicator, QTableWidget::indicator {width:16px;height:16px;background:$surface;border:1px solid $subtle;border-radius:4px}
QCheckBox::indicator:checked, QTableWidget::indicator:checked {background:#4e66e8;image:url("$assets/check.svg")}
QProgressBar {background:$inset;border:1px solid $border;text-align:center;border-radius:6px}
QProgressBar::chunk {background:$blueFill}
QGraphicsView {background:$inset;border:1px solid $border;border-radius:10px}
QWidget#importCard {background:$surface;border:1px solid $border;border-radius:12px}
QPushButton#importTab {padding:10px 18px;font-weight:600}
QPushButton#importTab:checked {background:$blueFill;color:$blue;border:1px solid $blueBorder}
QLabel#emptyHint {color:$muted;background:$surface;border:1px dashed $blueBorder;border-radius:12px;font-size:16px}
QTextBrowser#article {border:0;background:white;color:#26324b}
QMenu {background:$surface;border:1px solid $border;padding:5px}
QMenu::item {padding:8px 16px}
QMenu::item:selected {background:$selection}
''')
def stylesheet(mode: str) -> str:
    return _TEMPLATE.substitute(**PALETTES[mode], assets=(Path(__file__).parent / 'assets').as_posix())


def apply_theme(app: QApplication, mode: str | None = None) -> None:
    """Switch colors in place without changing queue state or worker execution."""
    mode = mode or 'light'
    if mode not in PALETTES:
        mode = 'light'
    if not app.property('lexendLoaded'):
        font_path = Path(__file__).parent / 'assets' / 'fonts' / 'Lexend.ttf'
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id < 0 or 'Lexend' not in QFontDatabase.applicationFontFamilies(font_id):
            app.setFont(QFont('Segoe UI'))
        else:
            app.setProperty('lexendLoaded', True)
    app.setProperty('themeMode', mode)
    app.setStyle('Fusion')
    font = QFont('Lexend' if app.property('lexendLoaded') else 'Segoe UI')
    font.setPixelSize(13)
    app.setFont(font)
    c = PALETTES[mode]
    palette = QPalette()
    for role, token in {
        'Window':'bg', 'WindowText':'text', 'Base':'surface', 'AlternateBase':'inset',
        'Text':'text', 'Button':'surface', 'ButtonText':'text', 'Highlight':'selection',
        'HighlightedText':'text', 'ToolTipBase':'surface', 'ToolTipText':'text',
        'PlaceholderText':'subtle', 'Light':'hover', 'Mid':'border', 'Dark':'border',
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(c[token]))
    for role in ('Text', 'WindowText', 'ButtonText'):
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(c['disabledText']))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet(mode))
