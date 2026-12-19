"""Bảng "Đang khởi động… / Đang mở file…" hiện trong lúc chờ. Chỉ dùng Qt (không nạp PyMuPDF) để hiện được ngay
từ đầu lúc khởi động, trước khi nạp phần nặng của app."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

import os
import sys

W, H = 380, 132
START_TEXT = "Đang khởi động…"
OPEN_TEXT = "Đang mở tài liệu…"
CARD_BG = QColor(255, 255, 255, 185)        # nền thẻ trắng trong suốt một phần
CARD_BORDER = QColor(160, 166, 175, 60)         # viền rất nhạt


def _cache_file(kind: str, dpr: float) -> str:
    """Ảnh chụp sẵn của thẻ chờ (vẽ ở lần mở app trước). Lần mở đầu tiên sau khi bật máy, Qt phải đọc danh sách
    phông chữ của máy (máy nhiều phông mất vài giây) rồi mới vẽ được chữ: dùng ảnh có sẵn thì thẻ hiện ngay."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA") if sys.platform.startswith("win") else \
            os.path.join(os.path.expanduser("~"), "Library", "Application Support") if sys.platform == "darwin" else \
            os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        d = os.path.join(base or os.path.expanduser("~"), "PDF Editor Lite")
    else:
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    return os.path.join(d, f"loading_{kind}_{int(round(dpr * 100))}.png")


def _dpr() -> float:
    scr = QApplication.primaryScreen()
    return scr.devicePixelRatio() if scr is not None else 1.0


def save_cache() -> None:
    """Vẽ sẵn thẻ chờ ra ảnh (gọi khi app đã mở xong, phông chữ đã nạp) cho lần mở sau."""
    try:
        from PySide6.QtGui import QImage
        dpr = _dpr()
        for kind, text in (("start", START_TEXT), ("open", OPEN_TEXT)):
            card = LoadingCard("PDF Editor Lite", text, use_cache=False)
            img = QImage(int(W * dpr), int(H * dpr), QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(0)
            card.render(img)
            card.deleteLater()
            f = _cache_file(kind, dpr)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            img.save(f + ".tmp.png", "PNG")
            os.replace(f + ".tmp.png", f)
    except Exception:
        pass


class LoadingCard(QWidget):
    """Thẻ trắng bo góc: biểu tượng app, tiêu đề và một dòng mô tả việc đang làm.

    parent=None: cửa sổ riêng giữa màn hình (lúc khởi động). Có parent: phủ kín cửa sổ đó một lớp trong suốt (chặn
    bấm chuột), thẻ nằm giữa (lúc mở file); card=False thì chỉ có lớp chặn (thẻ đang hiện ở cửa sổ riêng).
    Nền thẻ trong suốt một phần.
    Việc đang chạy chặn luồng giao diện, nên thẻ được vẽ ngay khi hiện (paint_now) thay vì chờ vòng sự kiện."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None, card: bool = True,
                 use_cache: bool = True):
        super().__init__(parent)
        self._title, self._text, self._card = title, text, card
        self._shot = None              # ảnh chụp sẵn của thẻ (không cần phông chữ để vẽ)
        if parent is None and use_cache:
            try:
                from PySide6.QtGui import QPixmap
                f = _cache_file("start" if text == START_TEXT else "open", _dpr())
                if os.path.isfile(f):
                    pm = QPixmap(f)
                    if not pm.isNull():
                        pm.setDevicePixelRatio(_dpr())
                        self._shot = pm
            except Exception:
                self._shot = None
        if parent is None:
            self.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setFixedSize(W, H)
        self._pix = None
        try:
            from .icons import app_icon
            self._pix = app_icon().pixmap(64, 64)
        except Exception:
            pass

    # ------------------------------------------------------------------ hiện / ẩn
    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._shot = None          # chữ khác ảnh chụp sẵn: vẽ lại bằng phông chữ (lúc này đã nạp)
        self.paint_now()

    def show_now(self) -> None:
        p = self.parentWidget()
        if p is None:
            scr = QApplication.primaryScreen()
            if scr is not None:
                g = scr.availableGeometry()
                self.move(g.center().x() - W // 2, g.center().y() - H // 2)
        else:
            self.setGeometry(p.rect())      # phủ kín cửa sổ: nền tối mờ, chặn bấm chuột trong lúc chờ
        self.show()
        self.raise_()
        self.paint_now()

    def paint_now(self) -> None:
        if self.isVisible():
            self.repaint()
            QApplication.processEvents()

    def finish(self, _win=None) -> None:
        self.close()
        self.deleteLater()

    # ------------------------------------------------------------------ vẽ
    def paintEvent(self, _ev):
        if self._shot is not None and self.parentWidget() is None:
            p = QPainter(self)
            p.drawPixmap(0, 0, self._shot)
            p.end()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.parentWidget() is not None:     # lớp phủ cả cửa sổ trong suốt (chỉ để chặn bấm chuột lúc chờ)
            if not self._card:
                p.end()
                return
            p.translate((self.width() - W) // 2, max(0, (self.height() - H) // 2))
        r = QRectF(0, 0, W, H).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, CARD_BG)               # nền thẻ trong suốt một phần: nhìn xuyên thấy phía sau
        p.setPen(QPen(CARD_BORDER, 1))
        p.drawPath(path)
        x = 22
        if self._pix is not None and not self._pix.isNull():
            p.drawPixmap(x, (H - 64) // 2 - 6, self._pix)
            x += 64 + 18
        f = QFont(self.font())
        f.setPointSizeF(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#1a56c4"))
        p.drawText(QRectF(x, 26, W - x - 18, 26), Qt.AlignLeft | Qt.AlignVCenter, self._title)
        f.setPointSizeF(9.5)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#3c4043"))
        txt = QFontMetrics(f).elidedText(self._text, Qt.ElideMiddle, int(W - x - 18) * 2)
        p.drawText(QRectF(x, 56, W - x - 18, 40), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, txt)
        p.setPen(QColor("#80868b"))
        p.drawText(QRectF(x, H - 30, W - x - 18, 18), Qt.AlignLeft | Qt.AlignVCenter, "Vui lòng chờ trong giây lát…")
        p.end()
