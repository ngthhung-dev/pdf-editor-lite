"""Bảng "Đang khởi động… / Đang mở file…" hiện trong lúc chờ. Chỉ dùng Qt (không nạp PyMuPDF) để hiện được ngay
từ đầu lúc khởi động, trước khi nạp phần nặng của app."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

W, H = 380, 132
DIM = QColor(32, 33, 36, 150)       # lớp phủ tối mờ trên cửa sổ trong lúc chờ


class LoadingCard(QWidget):
    """Thẻ trắng bo góc: biểu tượng app, tiêu đề và một dòng mô tả việc đang làm.

    parent=None: cửa sổ riêng giữa màn hình (lúc khởi động). Có parent: phủ kín cửa sổ đó một lớp tối mờ, thẻ nằm
    giữa (lúc mở file); card=False thì chỉ phủ lớp mờ (thẻ đang hiện ở cửa sổ riêng).
    Việc đang chạy chặn luồng giao diện, nên thẻ được vẽ ngay khi hiện (paint_now) thay vì chờ vòng sự kiện."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None, card: bool = True):
        super().__init__(parent)
        self._title, self._text, self._card = title, text, card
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
        self._text = text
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
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.parentWidget() is not None:
            p.fillRect(self.rect(), DIM)
            if not self._card:
                p.end()
                return
            p.translate((self.width() - W) // 2, max(0, (self.height() - H) // 2))
        r = QRectF(0, 0, W, H).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor("#ffffff"))
        p.setPen(QPen(QColor("#d0d4da"), 1))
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
