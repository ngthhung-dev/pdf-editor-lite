"""Cửa sổ chính của PDF Editor Lite."""
from __future__ import annotations

import inspect
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QEvent, QEventLoop, QMimeData, QObject, QPoint, QPointF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QDesktopServices, QDrag, QIcon, QImage, QKeySequence,
                           QMouseEvent, QPainter, QPalette, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QColorDialog, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout,
                               QFileDialog, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QProgressDialog, QSizePolicy, QSpinBox,
                               QSplitter, QSplitterHandle, QStackedWidget, QTabBar, QTabWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget)

from . import tools
from .dialogs import (Config, ImagesToPdfDialog, MergeDialog, ReportDialog, SplitDialog, SignatureLibrary, SignDialog, form_dialog, trust_dir)
from .bookmarks import BookmarkPanel
from .icons import apply_menu_icons, icon
from .viewer import DocModel, Viewer

APP_NAME = "PDF Editor Lite"
VERSION = "1.0.0"
try:                                    # số build do máy build ghi vào (bản chạy từ mã nguồn thì không có)
    from ._build import BUILD
except Exception:
    BUILD = ""
try:                                    # phiên bản phát hành do máy build ghi vào (1.0.1, 1.0.2…)
    from ._build import VERSION
except Exception:
    pass
VERSION_TEXT = VERSION + (f" (build {BUILD})" if BUILD else "")
AUTHOR = "ngthhung"
CONTACT_EMAIL = "ngthhung.dev@gmail.com"
CONTACT_PHONE = "0968 799 365"
COPYRIGHT = "Copyright © 2026 ngthhung"
DEFAULT_SIZE = (1100, 720)  # kích thước cửa sổ khi mở app
LOADING_MIN_BYTES = 1_500_000      # PDF lớn hơn cỡ này mới hiện bảng "Đang mở…" (file nhỏ mở gần như tức thì)
OPEN_FILTER = ("Tất cả file hỗ trợ (*.pdf *.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.doc *.docx *.xls "
               "*.xlsx *.ppt *.pptx *.odt *.ods *.odp *.rtf *.txt *.html *.htm *.epub *.xps *.svg *.vsdx *.vsdm *.vsd *.vdx);;"
               "PDF (*.pdf);;Ảnh (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp);;"
               "Office (*.doc *.docx *.xls *.xlsx *.ppt *.pptx *.odt *.ods *.odp *.rtf);;"
               "Visio (*.vsdx *.vsdm *.vsd *.vdx);;Tất cả (*)")
IMG_FILTER = "Ảnh (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"
TOPDF_FILTER = ("Ảnh và file văn phòng (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.doc *.docx *.xls *.xlsx "
                "*.ppt *.pptx *.odt *.ods *.odp *.rtf *.txt *.html *.htm *.epub *.xps *.svg *.vsdx *.vsdm *.vsd *.vdx);;"
                "Ảnh (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp);;"
                "Word (*.doc *.docx *.odt *.rtf);;Excel (*.xls *.xlsx *.ods);;PowerPoint (*.ppt *.pptx *.odp);;"
                "Visio (*.vsdx *.vsdm *.vsd *.vdx);;Tất cả (*)")
VISIO_FILTER = "Visio (*.vsdx *.vsdm *.vsd *.vdx);;Tất cả (*)"

# Bảng phím tắt (tên mục menu -> phím). Quy ước để dễ nhớ, mỗi nhóm một kiểu:
#   Ctrl + chữ          thao tác cơ bản quen thuộc (mở, lưu, in, hoàn tác, tìm, bookmark)
#   Ctrl + Shift + chữ  làm việc với trang và với cả tài liệu (xoay, xoá, chèn, gộp, tách, ký, mật khẩu)
#   Ctrl + Alt + chữ    chuyển đổi / xuất ra (dịch, OCR, nén, PDF → Word, Excel, ảnh...)
#   Phím F              xem và so sánh; F1 trợ giúp
#   Một chữ cái         chọn công cụ sửa, vẽ
# Mục ít dùng hoặc dễ gây hậu quả (xoá tất cả bookmark, gỡ mật khẩu...) không đặt phím tắt.
SHORTCUTS = {
    # Tệp
    "Mở…": "Ctrl+O", "PDF trắng mới": "Ctrl+N", "Ảnh / Word / Excel / PowerPoint → PDF…": "Ctrl+Shift+O",
    "Ghép nhiều ảnh thành một PDF…": "Ctrl+Shift+I", "Visio (.vsdx) → PDF / Ảnh chất lượng cao…": "Ctrl+Alt+V", "Gộp nhiều file thành một PDF…": "Ctrl+Shift+M",
    "Lưu": "Ctrl+S", "Lưu thành…": "Ctrl+Shift+S", "In…": "Ctrl+P", "Thông tin tài liệu": "Ctrl+D",
    "Đóng tab": "Ctrl+W", "Thoát": "Ctrl+Q",
    # Sửa
    "Hoàn tác": "Ctrl+Z", "Làm lại": "Ctrl+Y", "Sao chép chữ / hình ảnh đang chọn": "Ctrl+C",
    "Chọn toàn bộ chữ": "Ctrl+A",
    "Lưu hình ảnh đang chọn thành file…": "Ctrl+Alt+S", "Xoá hình ảnh đang chọn khỏi trang": "Del",
    "Tìm…": "Ctrl+F", "Tìm tiếp": "F3", "Tìm ngược lại": "Shift+F3", "Xoá ghi chú/ảnh đang chọn": "Del",
    "Làm phẳng ghi chú (gắn chết vào trang)": "Ctrl+Shift+F",
    # Xem
    "Phóng to": "Ctrl++", "Thu nhỏ": "Ctrl+-", "Kích thước thật (100%)": "Ctrl+0", "Vừa chiều rộng": "Ctrl+1",
    "Vừa cả trang": "Ctrl+2", "Hiện thanh bên (trang, bookmark)": "F4", "Ẩn thanh bên (trang, bookmark)": "F4",
    "So sánh song song hai tài liệu (gốc – dịch)": "F6", "Bật/tắt cuộn đồng bộ khi so sánh": "F7",
    "Tô sáng chỗ khác nhau giữa hai tài liệu": "F8",
    "Tới chỗ khác nhau tiếp theo": "F9", "Tới chỗ khác nhau trước đó": "Shift+F9", "Toàn màn hình": "F11",
    # Trang
    "Xoay trái 90°": "Ctrl+Shift+L", "Xoay phải 90°": "Ctrl+Shift+R", "Xoá trang đang chọn": "Ctrl+Shift+Del",
    "Nhân đôi trang": "Ctrl+Shift+D",
    "Chuyển trang lên trước": "Ctrl+Shift+Up", "Chuyển trang xuống sau": "Ctrl+Shift+Down",
    "Chèn trang trắng sau trang này": "Ctrl+Shift+N", "Chèn file khác vào sau trang này…": "Ctrl+Shift+A",
    "Đánh số trang…": "Ctrl+Shift+G", "Đóng dấu chìm (watermark)…": "Ctrl+Shift+W",
    # Công cụ (một phím, không cần giữ Ctrl)
    "Bàn tay (di chuyển, chọn ghi chú)": "H", "Chọn chữ / hình ảnh": "V", "Sửa chữ gốc": "E", "Thêm chữ": "T",
    "Chèn ảnh": "I", "Xoá trắng một vùng": "X", "Tô sáng": "M", "Gạch chân": "U", "Gạch ngang": "K",
    "Ghi chú dán": "N", "Hình chữ nhật": "R", "Hình elip": "O", "Đường thẳng": "L", "Mũi tên": "A", "Vẽ tự do": "P",
    # Bookmark (đều là phím B)
    "Thêm bookmark tại vị trí đang xem": "Ctrl+B", "Thêm bookmark con của mục đang chọn": "Ctrl+Shift+B",
    "Tự tạo bookmark từ các tiêu đề…": "Ctrl+Alt+B",
    # Chuyển đổi (Ctrl+Alt + chữ đầu của thứ cần ra: Dịch, Word, Excel, Image, Text, HTML, OCR, Nén)
    "Dịch tài liệu sang ngôn ngữ khác…": "Ctrl+Alt+D", "Rà soát / sửa câu dịch của trang này…": "Ctrl+Alt+R",
    "PDF → Word (.docx)…": "Ctrl+Alt+W", "PDF → Excel (.xlsx)…": "Ctrl+Alt+E", "PDF → Ảnh (PNG/JPG)…": "Ctrl+Alt+I",
    "PDF → Văn bản (.txt)…": "Ctrl+Alt+T", "PDF → HTML…": "Ctrl+Alt+H",
    "Xuất mọi hình ảnh trong PDF ra thư mục…": "Ctrl+Alt+X", "Tách file PDF…": "Ctrl+Shift+T", "Nhận dạng chữ (OCR) cho bản scan…": "Ctrl+Alt+O",
    "Nén giảm dung lượng…": "Ctrl+Alt+N",
    # Ký & Bảo mật
    "Ký số (chọn vị trí hiện chữ ký)…": "Ctrl+Shift+K", "Kiểm tra chữ ký số": "Ctrl+Shift+V",
    "Chèn ảnh chữ ký tay / con dấu…": "Ctrl+Shift+H", "Đặt mật khẩu cho file…": "Ctrl+Shift+P",
    # Trợ giúp
    "Hướng dẫn sử dụng": "F1", "Danh sách phím tắt": "Ctrl+F1", "Giới thiệu": "Shift+F1",
}
SHOW_ONLY = {"Xoá hình ảnh đang chọn khỏi trang", "Xoá ghi chú/ảnh đang chọn"}


# -------------------------------------------------------------------- thanh bên
class ThumbList(QListWidget):
    reordered = Signal(list)

    def __init__(self):
        super().__init__()
        self.setIconSize(QSize(112, 150))
        self.setSpacing(4)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setUniformItemSizes(False)
        self.setStyleSheet("QListWidget{background:#f1f3f4;border:none;} QListWidget::item{color:#3c4043;}"
                           "QListWidget::item:selected{background:#c8dcfb;color:#000;}")

    def dropEvent(self, e):
        super().dropEvent(e)
        order = [self.item(i).data(Qt.UserRole) for i in range(self.count())]
        if order != sorted(order):
            QTimer.singleShot(0, self, lambda: self.reordered.emit(order))


class _ResetHandle(QSplitterHandle):
    def mouseDoubleClickEvent(self, e):
        self.splitter().reset_sizes()


class ResetSplitter(QSplitter):
    """Thanh chia kéo được; nhấp đúp vào thanh chia thì trả về độ rộng mặc định."""

    def __init__(self, orientation, default):
        super().__init__(orientation)
        self.default = default          # hàm trả về danh sách độ rộng mặc định
        self.setHandleWidth(6)

    def createHandle(self):
        h = _ResetHandle(self.orientation(), self)
        h.setToolTip("Kéo để chỉnh độ rộng · nhấp đúp để về mặc định")
        return h

    def reset_sizes(self):
        self.setSizes(self.default())


SIDE_WIDTH = 210
PANE_MIN = 260      # độ rộng nhỏ nhất của mỗi bên khi so sánh song song (hai bên bằng nhau)


class DocTab(QWidget):
    def __init__(self, model: DocModel, main: "MainWindow"):
        super().__init__()
        self.own_model = model
        self.main = main
        self.own_viewer = Viewer(model)
        self.thumbs = ThumbList()
        self.bookmarks = BookmarkPanel(model, self.own_viewer, main.cfg)
        self.bookmarks.host = (main, self)
        # tab có thể được kéo sang cửa sổ khác: luôn gọi tới cửa sổ đang chứa tab (self.main), không giữ cửa sổ cũ
        self.bookmarks.hide_side = lambda: (self.side.setVisible(False), self.main._side_label())
        self.side = QTabWidget()
        self.side.setDocumentMode(True)
        self.side.addTab(self.thumbs, "Trang")
        self.side.addTab(self.bookmarks, "Bookmark")
        self.side.currentChanged.connect(lambda *_: self.bookmarks.resync())
        self.side.setMinimumWidth(190)
        self.partner: Viewer | None = None      # khung xem tài liệu thứ hai khi so sánh song song
        self.partner_tab: DocTab | None = None
        self.source_tab: DocTab | None = None   # tab bản gốc (nếu tab này là bản dịch)
        self.tr_state: dict | None = None       # bản gốc + các cặp câu của lần dịch tạo ra tab này (để rà soát)
        self.active = self.own_viewer
        self.sync = True
        self._syncing = False
        # tô sáng chỗ khác nhau giữa hai tài liệu đang so sánh
        self.diff_on = False
        self.diff_hunks: list[dict] = []
        self.diff_idx = -1
        self.diff_busy = False
        self._diff_gen = 0
        self._diff_words: dict = {"a": {}, "b": {}}      # bên -> {trang: các từ} (nhớ lại, trang nào sửa mới đọc lại)
        self._diff_todo: list = []
        self._diff_timer = QTimer(self, interval=0, timeout=self._diff_tick)
        self._diff_delay = QTimer(self, singleShot=True, interval=450, timeout=self._diff_begin)
        self._diff_worker = None
        self.own_head = QLabel()
        self.own_head.hide()
        self.own_head.setMinimumWidth(0)
        self.own_head.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        own_box = QWidget()
        own_box.setMinimumWidth(PANE_MIN)
        bl = QVBoxLayout(own_box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.own_head)
        bl.addWidget(self.own_viewer)
        self.pair = ResetSplitter(Qt.Horizontal, lambda: [max(200, self.pair.width() // 2)] * self.pair.count())
        self.pair.setChildrenCollapsible(False)
        self.pair.addWidget(own_box)
        self.own_viewer.installEventFilter(self)
        self.own_viewer.viewport().installEventFilter(self)
        sp = ResetSplitter(Qt.Horizontal, lambda: [SIDE_WIDTH, max(200, sp.width() - SIDE_WIDTH)])
        self.split = sp
        sp.addWidget(self.side)
        sp.addWidget(self.pair)
        sp.setStretchFactor(1, 1)
        sp.setSizes([SIDE_WIDTH, 900])
        sp.setChildrenCollapsible(False)        # kéo thanh chia không làm mất hẳn thanh bên hay khung xem trang
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sp)
        self._pending: list[int] = []
        self._timer = QTimer(self, interval=0, timeout=self._fill_thumbs)
        self.blank = QPixmap(112, 150)
        self.blank.fill(Qt.white)
        self.thumbs.itemClicked.connect(lambda it: self.goto_both(self.thumbs.row(it)))
        self.thumbs.reordered.connect(self._reorder)
        self.thumbs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.thumbs.customContextMenuRequested.connect(lambda pos: self.main.page_menu.exec(self.thumbs.mapToGlobal(pos)))
        self.own_viewer.pageChanged.connect(self._sync_thumb)
        model.changed.connect(self._on_changed)
        self.rebuild()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.side.setMaximumWidth(max(self.side.minimumWidth(), self.width() // 2))   # thanh bên tối đa nửa cửa sổ

    def rebuild(self):
        self._timer.stop()
        self.thumbs.clear()
        n = self.own_model.page_count
        for i in range(n):
            it = QListWidgetItem(QIcon(self.blank), str(i + 1))
            it.setData(Qt.UserRole, i)
            it.setTextAlignment(Qt.AlignCenter)
            self.thumbs.addItem(it)
        self._pending = list(range(n))
        self._timer.start()
        self._sync_thumb(self.own_viewer.current_page())
        self.bookmarks.load()

    def shutdown(self):
        """Tab sắp đóng: dừng các hẹn giờ còn chờ (dựng ảnh thu nhỏ, dựng lại trang, dò bookmark) để chúng không chạy
        trên tài liệu đã đóng."""
        self._timer.stop()
        self._pending = []
        self._diff_timer.stop()
        self._diff_delay.stop()
        self._diff_gen += 1
        for v in (self.own_viewer, self.partner):
            if v is not None:
                v._rerender.stop()
                v._lazy.stop()
                v._search_timer.stop()
        try:
            self.bookmarks._follow.stop()
        except Exception:
            pass

    def _thumb(self, i: int) -> QIcon:
        page = self.own_model.doc[i]
        r = page.rect
        s = min(112 / max(1, r.width), 150 / max(1, r.height)) * self.devicePixelRatioF()
        pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        p = QPainter(img)
        p.setPen(QColor("#b0b6be"))
        p.drawRect(0, 0, img.width() - 1, img.height() - 1)
        p.end()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        return QIcon(pm)

    def _fill_thumbs(self):
        """Dựng dần ảnh thu nhỏ mà không làm đơ cửa sổ: mỗi nhịp chỉ dựng một trang rồi nhường cho giao diện;
        trang gần chỗ đang xem được dựng trước; bảng Trang đang ẩn (đang so sánh, đang ở tab Bookmark) thì tạm nghỉ."""
        import bisect
        import time
        if not self._pending:
            self._timer.stop()
            return
        if not self.thumbs.isVisible():
            self._timer.setInterval(500)
            return
        self._timer.setInterval(15)
        if time.perf_counter() - self.own_viewer.last_scroll < 0.25:
            return                              # người dùng đang cuộn: nhường hết máy cho việc vẽ trang
        cur = self.own_viewer.current_page()
        k = bisect.bisect_left(self._pending, cur)          # _pending luôn xếp tăng dần
        if k >= len(self._pending) or (k > 0 and cur - self._pending[k - 1] <= self._pending[k] - cur):
            k = max(0, k - 1)
        i = self._pending.pop(k)
        if i < self.thumbs.count():
            try:
                self.thumbs.item(i).setIcon(self._thumb(i))
            except Exception:
                pass

    def _on_changed(self, page, structure):
        if page == "toc":
            if not self.bookmarks.committing:
                self.bookmarks.load()
            return
        if structure or page is None or self.thumbs.count() != self.own_model.page_count:
            self.rebuild()
        elif page not in self._pending:
            import bisect
            bisect.insort(self._pending, page)
            self._timer.start()

    def _sync_thumb(self, i: int):
        if self.thumbs.currentRow() == i:
            return
        if len(self.thumbs.selectedItems()) <= 1 and 0 <= i < self.thumbs.count():
            self.thumbs.clearSelection()         # không để sót trang được chọn từ trước
            self.thumbs.setCurrentRow(i)

    def _reorder(self, order: list):
        try:
            with self.own_model.edit(structure=True):
                self.own_model.doc.select(order)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Không sắp xếp lại được trang:\n{e}")
            self.rebuild()

    def selected_pages(self) -> list[int]:
        if self.active is not self.own_viewer:
            return [self.active.current_page()]
        rows = sorted(self.thumbs.row(it) for it in self.thumbs.selectedItems())
        return rows if rows else [self.own_viewer.current_page()]

    # ------------------------------------------------------------ so sánh song song
    @property
    def viewer(self) -> Viewer:
        """Khung xem đang được thao tác (bên vừa bấm chuột vào khi so sánh song song)."""
        return self.active

    @property
    def model(self) -> DocModel:
        return self.active.model

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.MouseButtonPress, QEvent.FocusIn, QEvent.Wheel) and self.partner is not None:
            for v in (self.own_viewer, self.partner):
                if obj is v or obj is v.viewport():
                    self.set_active(v)
        return False

    def goto_both(self, i: int):
        """Tới trang i; đang so sánh song song (và bật cuộn đồng bộ) thì cả hai bên cùng tới trang đó."""
        if self.partner is None or not self.sync:
            return self.own_viewer.goto_page(i)
        self._syncing = True
        try:
            for v in (self.own_viewer, self.partner):
                v.goto_page(i)
        finally:
            self._syncing = False

    def set_active(self, v: Viewer):
        if v is self.active or v not in (self.own_viewer, self.partner):
            return
        self.active = v
        self._paint_heads()
        self.main._update_ui()

    def _paint_heads(self):
        if self.partner is None:
            return
        for head, v, kind in ((self.partner_head, self.partner, self.kinds[0]), (self.own_head, self.own_viewer, self.kinds[1])):
            on = v is self.active
            m = v.model
            note = ""
            if self.diff_on:
                note = "   ·  đang dò chỗ khác nhau…" if self.diff_busy else \
                    f"   ·  {len(self.diff_hunks)} chỗ khác nhau" if self.diff_hunks else "   ·  nội dung chữ giống nhau"
            head.setText(f" {kind}: {'● ' if m.dirty else ''}{m.title}" + ("   —  đang thao tác bên này" if on else "") + note)
            head.setStyleSheet("QLabel{padding:4px 6px;font-weight:%s;color:%s;background:%s;border-bottom:2px solid %s;}"
                               % (("600", "#ffffff", "#1a73e8", "#1a73e8") if on else ("400", "#3c4043", "#e8eaed", "#c4c7cc")))

    def start_compare(self, other: "DocTab", kinds=("Bản gốc", "Bản dịch")):
        """Hiện tài liệu của tab `other` ở bên trái, tài liệu của tab này ở bên phải. Cả hai bên đều sửa được."""
        self.stop_compare()
        self.kinds = kinds
        v = Viewer(other.own_model)
        self.main.wire_viewer(self, v)
        self.partner_head = QLabel()
        self.partner_head.setMinimumWidth(0)
        self.partner_head.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        box = QWidget()
        box.setMinimumWidth(PANE_MIN)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.partner_head)
        bl.addWidget(v)
        self.pair.insertWidget(0, box)
        self.partner_box, self.partner, self.partner_tab = box, v, other
        v.installEventFilter(self)
        v.viewport().installEventFilter(self)
        self.own_head.show()
        self._side_was = self.side.isVisible()
        self.side.hide()                         # nhường chỗ cho hai trang đứng cạnh nhau
        w = max(200, self.pair.width() // 2)
        self.pair.setSizes([w, w])
        for a, b in ((v, self.own_viewer), (self.own_viewer, v)):
            a.verticalScrollBar().valueChanged.connect(lambda *_, a=a, b=b: self._follow(a, b))
            a.horizontalScrollBar().valueChanged.connect(lambda *_, a=a, b=b: self._follow(a, b))
            a.zoomChanged.connect(lambda *_, a=a, b=b: self._follow_zoom(a, b))
        other.own_model.stateChanged.connect(self._paint_heads)
        self.own_model.stateChanged.connect(self._paint_heads)
        other.own_model.changed.connect(self._diff_changed_a)
        self.own_model.changed.connect(self._diff_changed_b)
        v.diff_rgb, self.own_viewer.diff_rgb = (234, 67, 53), (30, 160, 70)
        self._paint_heads()
        QTimer.singleShot(0, self, self._fit_both)

    # ---- tô sáng chỗ khác nhau
    def _diff_changed_a(self, page, structure):
        self._diff_invalidate("a", page, structure)

    def _diff_changed_b(self, page, structure):
        self._diff_invalidate("b", page, structure)

    def _diff_invalidate(self, side: str, page, structure):
        if page == "toc":
            return
        if isinstance(page, int) and not structure:
            self._diff_words[side].pop(page, None)
        else:
            self._diff_words[side] = {}
        if self.diff_on:
            self._diff_delay.start()             # sửa xong một nhịp mới dò lại, không dò sau từng nét vẽ

    def _diff_clear(self):
        for v in (self.own_viewer, self.partner):
            if v is not None:
                v.diff_marks, v.diff_pages, v.diff_gaps, v.diff_focus = {}, set(), {}, None
                v.viewport().update()
        self.diff_hunks, self.diff_idx = [], -1

    def set_diff(self, on: bool):
        self.diff_on = bool(on) and self.partner is not None
        self._diff_timer.stop()
        self._diff_delay.stop()
        self._diff_gen += 1
        self.diff_busy = False
        if not self.diff_on:
            self._diff_clear()
            self._paint_heads()
            return
        self._diff_begin()

    def _diff_begin(self):
        if not self.diff_on or self.partner is None:
            return
        self._diff_gen += 1
        na, nb = self.partner.model.page_count, self.own_model.page_count
        self._diff_todo = [("a", i) for i in range(na) if i not in self._diff_words["a"]] + \
                          [("b", i) for i in range(nb) if i not in self._diff_words["b"]]
        self.diff_busy = True
        self._paint_heads()
        self._diff_timer.start()

    def _diff_tick(self):
        """Đọc dần chữ của các trang (mỗi nhịp khoảng 25 ms), xong thì giao cho luồng phụ so."""
        import time
        from . import diffing
        if not self.diff_on or self.partner is None:
            return self._diff_timer.stop()
        docs = {"a": self.partner.model.doc, "b": self.own_model.doc}
        end = time.perf_counter() + 0.025
        while self._diff_todo and time.perf_counter() < end:
            side, i = self._diff_todo.pop()
            try:
                self._diff_words[side][i] = diffing.page_words(docs[side][i])
            except Exception:
                self._diff_words[side][i] = []
        if self._diff_todo:
            return
        self._diff_timer.stop()
        a = [self._diff_words["a"].get(i, []) for i in range(docs["a"].page_count)]
        b = [self._diff_words["b"].get(i, []) for i in range(docs["b"].page_count)]
        w = DiffWorker(self._diff_gen, a, b, self)
        w.done.connect(self._diff_done)
        w.finished.connect(w.deleteLater)
        self._diff_worker = w
        w.start()

    def _diff_done(self, gen: int, hunks):
        if gen != self._diff_gen or not self.diff_on or self.partner is None:
            return                               # kết quả của lần dò cũ (tài liệu đã đổi tiếp): bỏ
        self.diff_busy = False
        keep = self.diff_idx
        self._diff_clear()
        self.diff_hunks = hunks or []
        for v, key in ((self.partner, "a"), (self.own_viewer, "b")):
            marks: dict = {}
            pages: set = set()
            gaps: dict = {}
            for h in self.diff_hunks:
                pages.update(h[key + "_pages"])
                for pg, r in h[key]:
                    if pg not in h[key + "_pages"]:
                        marks.setdefault(pg, []).append(pymupdf.Rect(r))
                if not h[key] and not h[key + "_pages"] and h.get(key + "_at"):
                    gaps.setdefault(h[key + "_at"][0], []).append(pymupdf.Rect(h[key + "_at"][1]))
            v.diff_marks, v.diff_pages, v.diff_gaps = marks, pages, gaps
            v.viewport().update()
        self.diff_idx = min(keep, len(self.diff_hunks) - 1) if keep >= 0 else -1
        self._paint_heads()
        self.main._update_ui()
        n = len(self.diff_hunks)
        self.main.msg(f"Tìm thấy {n} chỗ khác nhau về chữ. F9: tới chỗ tiếp theo, Shift+F9: chỗ trước. Bên trái tô đỏ, bên phải tô xanh."
                      if n else "Nội dung chữ của hai tài liệu giống nhau (app so theo chữ; bản scan cần OCR trước).", 15000)

    def goto_diff(self, step: int):
        n = len(self.diff_hunks)
        if not n or self.partner is None:
            return
        if self.diff_idx < 0:                    # lần đầu: bắt đầu từ chỗ khác nhau gần trang đang xem
            cur = self.own_viewer.current_page()
            def page_of(h):
                return h["b"][0][0] if h["b"] else h["b_at"][0] if h.get("b_at") else (h["b_pages"] or [0])[0]
            first = next((k for k, h in enumerate(self.diff_hunks) if page_of(h) >= cur), 0)
            self.diff_idx = first - (1 if step > 0 else 0)
        self.diff_idx = (self.diff_idx + step) % n
        h = self.diff_hunks[self.diff_idx]
        self._syncing = True                     # mỗi bên tự tới đúng chỗ của mình, không kéo nhau theo tỉ lệ cuộn
        try:
            for v, key in ((self.partner, "a"), (self.own_viewer, "b")):
                items, at, pages = h[key], h.get(key + "_at"), h[key + "_pages"]
                if items:
                    pg = items[0][0]
                    rects = [pymupdf.Rect(r) for p_, r in items if p_ == pg]
                    v.diff_focus = (pg, rects)
                    v.centerOn(v.to_scene(pg, rects[0]).center())      # hai bên cùng đưa chỗ khác nhau vào giữa khung
                elif pages:
                    v.diff_focus = None
                    v.goto_page(pages[0])
                elif at:                         # bên này không có gì: tới vị trí tương ứng để thấy chỗ bị thiếu
                    v.diff_focus = None
                    v.centerOn(v.to_scene(at[0], pymupdf.Rect(at[1])).center())
                else:
                    v.diff_focus = None
                v.viewport().update()
        finally:
            self._syncing = False
        self.main.msg(f"Chỗ khác nhau {self.diff_idx + 1}/{n}")

    def _fit_both(self):
        if self.partner is None:
            return
        page = self.own_viewer.current_page()
        self._syncing = True
        try:
            for v in (self.partner, self.own_viewer):
                v.set_fit("width")
                v.goto_page(page)
        finally:
            self._syncing = False

    def _follow(self, a: Viewer, b: Viewer):
        """Cuộn bên này thì bên kia cuộn theo đúng vị trí tương ứng."""
        if not self.sync or self._syncing or self.partner is None:
            return
        self._syncing = True
        try:
            for bar_a, bar_b in ((a.verticalScrollBar(), b.verticalScrollBar()),
                                 (a.horizontalScrollBar(), b.horizontalScrollBar())):
                if bar_a.maximum() == bar_b.maximum():
                    bar_b.setValue(bar_a.value())
                elif bar_a.maximum() > 0:
                    bar_b.setValue(round(bar_a.value() / bar_a.maximum() * bar_b.maximum()))
        finally:
            self._syncing = False

    def _follow_zoom(self, a: Viewer, b: Viewer):
        if not self.sync or self._syncing or self.partner is None:
            return
        self._syncing = True
        try:
            if a.fit:
                b.set_fit(a.fit)
            elif abs(b.zoom - a.zoom) > 1e-6:
                b.set_zoom(a.zoom)
        finally:
            self._syncing = False
        self._follow(a, b)

    def stop_compare(self):
        if self.partner is None:
            return
        self.set_diff(False)
        v, box, other = self.partner, self.partner_box, self.partner_tab
        for m_, fn in ((other.own_model, self._diff_changed_a), (self.own_model, self._diff_changed_b)):
            try:
                m_.changed.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        self.partner = self.partner_tab = None
        self.active = self.own_viewer
        for m in (other.own_model, self.own_model):
            try:
                m.stateChanged.disconnect(self._paint_heads)
            except (RuntimeError, TypeError):
                pass
        try:
            v.model.changed.disconnect(v._on_changed)
        except (RuntimeError, TypeError):
            pass
        box.setParent(None)
        box.deleteLater()
        self.own_head.hide()
        self.side.setVisible(getattr(self, "_side_was", True))
        self.main._update_ui()


class TranslateWorker(QThread):
    """Gọi bộ máy dịch ở luồng riêng để cửa sổ không bị đơ trong lúc chờ mạng."""
    progress = Signal(int, int, str)

    def __init__(self, engine, texts, opts):
        super().__init__()
        self.engine, self.texts, self.opts = engine, texts, opts
        self.result: list | None = None
        self.error = ""
        self.cancelled = False

    def run(self):
        from . import translate as T
        try:
            self.result = self.engine.translate_many(
                self.texts, self.opts["target"], self.opts["source"],
                progress=lambda a, b, note: self.progress.emit(a, b, note),
                domain=self.opts["domain"], glossary=self.opts["glossary"], context=self.opts.get("context", ""))
        except T.Cancelled:
            self.cancelled = True
        except T.TranslateError as e:
            self.error = str(e)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"


class DiffWorker(QThread):
    """So hai danh sách từ ở luồng phụ (tài liệu dài có thể mất vài giây) để cửa sổ không đứng."""
    done = Signal(int, object)

    def __init__(self, gen: int, a: list, b: list, parent=None):
        super().__init__(parent)
        self.gen, self.a, self.b = gen, a, b

    def run(self):
        from . import diffing
        try:
            self.done.emit(self.gen, diffing.compare(self.a, self.b))
        except Exception:
            self.done.emit(self.gen, None)


class HoverMenus(QObject):
    """Mở menu ngay khi rê chuột vào tên menu trên thanh menu (không cần bấm);
    rê chuột ra khỏi cả thanh menu lẫn menu đang mở một lúc thì menu tự đóng."""

    def __init__(self, menubar, close_delay_ms: int = 450):
        super().__init__(menubar)
        self.mb = menubar
        self.mb.setMouseTracking(True)
        self.mb.installEventFilter(self)
        self.timer = QTimer(self, interval=150, timeout=self._check_leave)
        self.away_ms = 0
        self.close_delay = close_delay_ms

    def eventFilter(self, obj, e):
        if obj is self.mb and e.type() == QEvent.MouseMove and not e.buttons():
            act = self.mb.actionAt(e.position().toPoint())
            if act is not None and act.menu() is not None and act.isEnabled() and not act.menu().isVisible():
                if QApplication.activeModalWidget() is None:
                    self.mb.setActiveAction(act)   # thanh menu tự bật menu của mục đang kích hoạt
                    self.away_ms = 0
                    self.timer.start()
        return False

    def _open_menus(self):
        out = []   # chỉ tính menu của thanh menu và menu con của chúng, không đụng tới menu chuột phải

        def walk(menu):
            if menu.isVisible():
                out.append(menu)
            for a in menu.actions():
                if a.menu() is not None:
                    walk(a.menu())
        for act in self.mb.actions():
            if act.menu() is not None:
                walk(act.menu())
        return out

    def _check_leave(self):
        menus = self._open_menus()
        if not menus:
            self.timer.stop()
            return
        pos = QCursor.pos()
        inside = self.mb.rect().contains(self.mb.mapFromGlobal(pos)) or any(
            m.geometry().adjusted(-12, -12, 12, 12).contains(pos) for m in menus)
        self.away_ms = 0 if inside else self.away_ms + self.timer.interval()
        if self.away_ms >= self.close_delay:
            self.timer.stop()
            for m in menus:
                m.close()
            self.mb.setActiveAction(None)


# ------------------------------------------------------------------ cửa sổ chính
class FindBar(QFrame):
    """Khung tìm nổi trên vùng tài liệu: Ctrl+F mở, Esc đóng. Mặc định ở giữa phía trên; kéo (nắm vào chấm ở đầu khung
    hoặc phần nền của khung) để dời đi chỗ khác, vị trí được nhớ cho các lần sau; nhấp đúp vào chấm để về giữa."""

    def __init__(self, main: "MainWindow", host: QWidget):
        super().__init__(host)
        self.main = main
        self.host = host
        self.setObjectName("findbar")
        self.setStyleSheet(
            "#findbar{background:#ffffff;border:1px solid #d0d4d9;border-radius:8px;}"
            "#findbar QLineEdit{border:none;background:transparent;padding:2px 0;font-size:10pt;}"
            "#findbar QToolButton{border:none;border-radius:4px;padding:3px;}"
            "#findbar QToolButton:hover{background:#eceff3;}"
            "#findbar QToolButton:disabled{color:#c4c7c5;}"
            "#findbar #fbsep{background:#e1e4e8;}")
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        sh = QGraphicsDropShadowEffect(self)
        sh.setBlurRadius(18)
        sh.setOffset(0, 3)
        sh.setColor(QColor(0, 0, 0, 55))
        self.setGraphicsEffect(sh)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        grip = QLabel()
        grip.setPixmap(self._grip_pixmap())
        grip.setCursor(Qt.SizeAllCursor)
        grip.setToolTip("Kéo để dời khung tìm; nhấp đúp để đưa về giữa")
        self.grip = grip
        mag = QLabel()
        mag.setPixmap(icon("search").pixmap(18, 18))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Tìm trong tài liệu")
        self.edit.setClearButtonEnabled(True)
        self.edit.setFixedWidth(230)
        self.status = QLabel("")
        self.status.setFixedWidth(104)
        self.status.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.status.setStyleSheet("color:#5f6368;")
        sep = QFrame()
        sep.setObjectName("fbsep")
        sep.setFixedSize(1, 20)
        lay.addWidget(grip)
        lay.addWidget(mag)
        lay.addWidget(self.edit)
        lay.addWidget(self.status)
        lay.addSpacing(4)
        lay.addWidget(sep)
        self.btns = []
        for arrow, fwd, tip in ((Qt.UpArrow, False, "Kết quả trước (Shift+F3, Shift+Enter)"),
                                (Qt.DownArrow, True, "Kết quả tiếp theo (F3, Enter)")):
            b = QToolButton()
            b.setArrowType(arrow)
            b.setToolTip(tip)
            b.setFixedSize(26, 26)
            b.clicked.connect(lambda _=False, f=fwd: self.main.do_search(f))
            lay.addWidget(b)
            self.btns.append(b)
        close = QToolButton()
        close.setText("×")
        f = close.font()
        f.setPointSize(13)
        close.setFont(f)
        close.setFixedSize(26, 26)
        close.setToolTip("Đóng (Esc)")
        close.clicked.connect(self.close_bar)
        lay.addWidget(close)
        self.edit.returnPressed.connect(
            lambda: self.main.do_search(not (QApplication.keyboardModifiers() & Qt.ShiftModifier)))
        self.edit.textChanged.connect(self._sync)
        host.installEventFilter(self)
        self._drag = None
        self._sync()
        self.hide()

    @staticmethod
    def _grip_pixmap():
        from PySide6.QtGui import QPixmap
        pm = QPixmap(10, 18)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#9aa0a6"))
        for x in (2.5, 7.5):
            for y in (4, 9, 14):
                p.drawEllipse(QPointF(x, y), 1.4, 1.4)
        p.end()
        return pm

    # -- kéo thả
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._move_to(e.globalPosition().toPoint() - self._drag)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.unsetCursor()
            h = self.host
            room_x, room_y = max(1, h.width() - self.width()), max(1, h.height() - self.height())
            self.main.cfg["find_pos"] = [round(self.x() / room_x, 4), round(self.y() / room_y, 4)]
            self.main.cfg.save()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.childAt(e.position().toPoint()) is self.grip:
            self.main.cfg.pop("find_pos", None)
            self.main.cfg.save()
            self.place()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def _top(self) -> int:
        h = self.host
        return 8 + (h.tabBar().height() if isinstance(h, QTabWidget) else 0)

    def _move_to(self, pt):
        h = self.host
        x = min(max(4, pt.x()), max(4, h.width() - self.width() - 4))
        y = min(max(self._top() - 4, pt.y()), max(self._top(), h.height() - self.height() - 4))
        self.move(x, y)

    def _sync(self, *_):
        has = bool(self.edit.text().strip())
        for b in self.btns:
            b.setEnabled(has)
        if not has:
            self.status.setText("")

    def open(self):
        self.place()
        self.show()
        self.raise_()
        self.edit.setFocus()
        self.edit.selectAll()

    def close_bar(self):
        self.hide()
        t = self.main.tab()
        if t:
            t.viewer.search("")          # bỏ tô sáng kết quả; chữ vẫn giữ trong ô, Ctrl+F mở lại là có
            t.viewer.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_bar()
            return
        super().keyPressEvent(e)

    def place(self):
        """Mặc định: giữa phía trên vùng tài liệu, ngay dưới hàng tab. Người dùng đã kéo đi đâu thì đặt lại đúng chỗ đó
        (tính theo tỉ lệ, nên cửa sổ đổi cỡ khung vẫn ở vị trí tương ứng và không bị khuất)."""
        self.adjustSize()
        h = self.host
        pos = self.main.cfg.get("find_pos")
        if isinstance(pos, list) and len(pos) == 2:
            self._move_to(QPoint(int(pos[0] * max(1, h.width() - self.width())),
                                 int(pos[1] * max(1, h.height() - self.height()))))
        else:
            self._move_to(QPoint((h.width() - self.width()) // 2, self._top()))

    def eventFilter(self, obj, ev):
        if obj is self.host and ev.type() == QEvent.Resize and self.isVisible():
            self.place()
        return False


TAB_MIME = "application/x-litepdf-tab"
_WINDOWS: list["MainWindow"] = []       # các cửa sổ đang có, cửa sổ vừa dùng gần nhất nằm cuối
_DRAG: dict = {}                        # tab đang được kéo ra khỏi thanh tab và nơi nó được thả


def active_window() -> "MainWindow | None":
    """Cửa sổ nên nhận file mới mở (nhấp đúp file, kéo vào biểu tượng app): cửa sổ đang dùng hoặc vừa dùng gần nhất."""
    w = QApplication.activeWindow()
    if isinstance(w, MainWindow):
        return w
    for w in reversed(_WINDOWS):
        if w.isVisible():
            return w
    return next((w for w in _WINDOWS if w._primary), None)


class DragTabBar(QTabBar):
    """Thanh tab như trình duyệt: kéo trong thanh để đổi thứ tự; kéo ra khỏi thanh rồi thả ra chỗ trống thì tách thành
    cửa sổ mới, thả vào cửa sổ PDF Editor Lite khác thì thành tab của cửa sổ đó."""

    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.main = main
        self._tab = None                # tab vừa được nhấn chuột (có thể sắp bị kéo ra ngoài)

    def mousePressEvent(self, e):
        self._tab = None
        if e.button() == Qt.LeftButton:
            i = self.tabAt(e.position().toPoint())
            if i >= 0:
                self._tab = self.main.tabs.widget(i)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._tab is not None and e.buttons() & Qt.LeftButton:
            if not self.rect().adjusted(-40, -30, 40, 30).contains(e.position().toPoint()):
                t, self._tab = self._tab, None
                # kết thúc việc kéo đổi chỗ đang dở trong thanh tab rồi mới kéo tab sang nơi khác
                super().mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, e.position(), e.globalPosition(),
                                                      Qt.LeftButton, Qt.NoButton, e.modifiers()))
                self.main.drag_tab(t)
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._tab = None
        super().mouseReleaseEvent(e)


class MainWindow(QMainWindow):
    def __init__(self, cfg: Config | None = None):
        super().__init__()
        self.cfg = cfg if cfg is not None else Config()     # các cửa sổ tách ra dùng chung thiết lập với cửa sổ chính
        self._primary = False           # cửa sổ đầu tiên (giữ kênh nhận file, biểu tượng khay); cửa sổ tách ra thì không
        _WINDOWS.append(self)
        from . import viewer as _v0
        _v0.AUTO_OCR["on"] = bool(self.cfg.get("auto_ocr", True))
        _ocr = self.cfg.get("ocr", {}) or {}
        if _ocr.get("engine") == "tesseract" and _ocr.get("lang"):
            from . import viewer as _v
            _v.AUTO_OCR["lang"] = _ocr["lang"]
        self.setWindowTitle(APP_NAME)
        self.resize(DEFAULT_SIZE[0], DEFAULT_SIZE[1])
        self.setAcceptDrops(True)
        self.tabs = QTabWidget()
        self.tabs.setTabBar(DragTabBar(self))
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_menu)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        welcome = QLabel(
            f"<div style='text-align:center'><p style='font-size:26px;color:#3c4043'><b>{APP_NAME}</b></p>"
            f"<p style='font-size:12px;color:#80868b'>{APP_NAME} by {AUTHOR} · phiên bản {VERSION_TEXT}</p>"
            "<p style='font-size:14px;color:#5f6368'>Kéo thả file PDF, ảnh hoặc Word/Excel vào đây<br>"
            "hoặc bấm <b>Ctrl+O</b> để mở file.</p></div>")
        welcome.setAlignment(Qt.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(welcome)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)
        self.doc_actions: list[QAction] = []
        self.acts: dict[str, list[QAction]] = {}
        self.tool_actions: dict[str, QAction] = {}
        self._build_actions()
        self._apply_icons()
        self.hover_menus = HoverMenus(self.menuBar())
        self._build_toolbars()
        self.statusBar().showMessage("Sẵn sàng")
        self._update_ui()

    def place_centered(self):
        """Đặt cửa sổ về kích thước mặc định (không vượt quá màn hình) và canh giữa màn hình."""
        from PySide6.QtGui import QCursor, QGuiApplication
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()  # vùng trống, đã trừ thanh tác vụ
        w = min(DEFAULT_SIZE[0], area.width() - 40)
        h = min(DEFAULT_SIZE[1], area.height() - 60)
        self.resize(w, h)
        frame_h = 32  # ước lượng thanh tiêu đề để cả khung cửa sổ nằm giữa
        self.move(area.x() + (area.width() - w) // 2, area.y() + max(0, (area.height() - h - frame_h) // 2))

    # ---------------------------------------------------------------- tiện ích
    def tab(self) -> DocTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocTab) else None

    def msg(self, text: str, ms: int = 8000):
        if text:
            self.statusBar().showMessage(text, ms)

    def error(self, text: str):
        QMessageBox.warning(self, APP_NAME, text)

    def info(self, text: str):
        QMessageBox.information(self, APP_NAME, text)

    def guard(self, fn):
        """Bọc một thao tác: bắt lỗi và báo bằng hộp thoại thay vì làm treo ứng dụng."""
        try:
            params = list(inspect.signature(fn).parameters)
        except (TypeError, ValueError):
            params = []

        def run(*_a):
            if params and params[0] == "t":
                t = self.tab()
                if not t:
                    return
                args = (t,)
            else:
                args = ()
            try:
                fn(*args)
            except (tools.PdfError, PermissionError) as e:
                QApplication.restoreOverrideCursor()
                self.error(str(e))
            except Exception as e:
                while QApplication.overrideCursor():
                    QApplication.restoreOverrideCursor()
                self.error(tools.exe_removed_message(e) or f"Có lỗi xảy ra:\n{type(e).__name__}: {e}")
        return run

    def busy(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()

    def done(self):
        while QApplication.overrideCursor():
            QApplication.restoreOverrideCursor()
        self.loading_end()

    def loading(self, text: str):
        """Hiện bảng "Đang mở…" giữa cửa sổ trong lúc làm việc lâu (đóng bằng loading_end hoặc done)."""
        ext = getattr(self, "_ext_card", None)          # bảng chờ lúc khởi động còn đang hiện: dùng luôn bảng đó
        from .loading import LoadingCard
        card = getattr(self, "_card", None)
        if card is None:            # lớp tối mờ phủ cửa sổ (có thẻ ở giữa, trừ khi đang dùng bảng khởi động)
            card = self._card = LoadingCard(APP_NAME, text, self, card=ext is None)
            card.show_now()
        elif ext is None:
            card.set_text(text)
        if ext is not None:
            ext.set_text(text)
            if not ext.isVisible():
                ext.show_now()
            ext.raise_()
            ext.paint_now()

    def loading_end(self):
        ext = getattr(self, "_ext_card", None)
        if ext is not None:             # ẩn bảng chờ khởi động để hộp hỏi mật khẩu / báo lỗi không bị che
            ext.hide()
        card = getattr(self, "_card", None)
        if card is not None:
            self._card = None
            card.finish()

    def progress(self, title: str):
        dlg = QProgressDialog(title, None, 0, 100, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)

        def cb(i, n):
            dlg.setMaximum(n)
            dlg.setValue(i)
            QApplication.processEvents()
        return dlg, cb

    def _act(self, text, fn, shortcut=None, ic=None, doc=True, tip=None, menu=None, guard=True):
        a = QAction(text, self)
        self.acts.setdefault(text, []).append(a)
        if ic:
            a.setIcon(icon(ic))
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setToolTip((tip or text.replace("…", "").replace("&", "")) + (f"  ({shortcut})" if shortcut else ""))
        a.triggered.connect(self.guard(fn) if guard else (lambda *_: fn()))
        if doc:
            self.doc_actions.append(a)
        if menu is not None:
            menu.addAction(a)
        return a

    def _out_path(self, t: DocTab, suffix: str, ext: str, filt: str) -> str | None:
        base = Path(t.model.path) if t.model.path else Path(self.cfg.get("last_dir", str(Path.home()))) / t.model.title
        default = str(base.with_name(base.stem + suffix + ext))
        p, _ = QFileDialog.getSaveFileName(self, "Lưu thành", default, filt)
        if p and not p.lower().endswith(ext):
            p += ext
        return p or None

    def _temp_pdf(self, t: DocTab) -> str:
        fd, tmp = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        Path(tmp).write_bytes(t.model.export_bytes())
        return tmp

    # ---------------------------------------------------------------- hành động
    def _build_actions(self):
        mb = self.menuBar()
        A = self._act
        # --- Tệp
        m = mb.addMenu("&Tệp")
        self.a_open = A("Mở…", self.open_dialog, "Ctrl+O", "open", doc=False, menu=m, tip="Mở PDF hoặc tạo PDF từ ảnh/Word/Excel")
        A("PDF trắng mới", self.new_blank, "Ctrl+N", doc=False, menu=m)
        self.recent_menu = m.addMenu("Mở gần đây")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        A("Ảnh / Word / Excel / PowerPoint → PDF…", self.convert_dialog, doc=False, menu=m,
          tip="Chọn ảnh hoặc file Word, Excel, PowerPoint để tạo thành PDF")
        A("Visio (.vsdx) → PDF / Ảnh chất lượng cao…", self.visio_convert, doc=False, menu=m,
          tip="Chuyển một hoặc nhiều bản vẽ Visio sang PDF vector hoặc ảnh PNG / JPG / SVG độ phân giải cao")
        A("Ghép nhiều ảnh thành một PDF…", self.images_to_pdf, doc=False, menu=m)
        self.a_merge = A("Gộp nhiều file thành một PDF…", self.merge, None, "merge", doc=False, menu=m)
        m.addSeparator()
        self.a_save = A("Lưu", self.save, "Ctrl+S", "save", menu=m)
        A("Lưu thành…", self.save_as, "Ctrl+Shift+S", menu=m)
        self.a_print = A("In…", self.print_doc, "Ctrl+P", "print", menu=m)
        A("Thông tin tài liệu", self.doc_info, "Ctrl+D", menu=m)
        m.addSeparator()
        A("Đóng tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W", menu=m, guard=False)
        self.a_fast = A("Khởi động nhanh (chạy sẵn khi bật máy)", lambda: self.set_fast_start(self.a_fast.isChecked()),
                        doc=False, menu=m, guard=False,
                        tip="Chạy sẵn PDF Editor Lite (ẩn, biểu tượng ở khay hệ thống) khi đăng nhập máy: mở file PDF là hiện ngay. "
                            "Đóng cửa sổ thì app vẫn chạy nền; muốn tắt hẳn dùng Tệp → Thoát")
        self.a_fast.setCheckable(True)
        A("Thoát", self.quit_app, "Ctrl+Q", doc=False, menu=m, guard=False)
        # --- Sửa
        m = mb.addMenu("&Sửa")
        self.a_undo = A("Hoàn tác", self.undo, "Ctrl+Z", "undo", menu=m)
        self.a_redo = A("Làm lại", self.redo, "Ctrl+Y", "redo", menu=m)
        m.addSeparator()
        A("Sao chép chữ / hình ảnh đang chọn", lambda t: t.viewer.copy_selection(), "Ctrl+C", menu=m)
        A("Chọn toàn bộ chữ", lambda t: t.viewer.select_all_text(), "Ctrl+A", menu=m,
          tip="Chọn hết chữ của tài liệu (cả chữ đã nhận dạng OCR) để sao chép")
        A("Lưu hình ảnh đang chọn thành file…", lambda t: t.viewer.save_image(), menu=m)
        A("Xoá hình ảnh đang chọn khỏi trang", lambda t: t.viewer.delete_image(), menu=m)
        self.a_find = A("Tìm…", self.show_find, "Ctrl+F", "search", menu=m, guard=False,
                        tip="Tìm chữ trong tài liệu (không phân biệt hoa thường; gõ không dấu thì tìm cả chữ có dấu)")
        A("Tìm tiếp", lambda: self.do_search(True), "F3", menu=m, guard=False)
        A("Tìm ngược lại", lambda: self.do_search(False), "Shift+F3", menu=m, guard=False)
        m.addSeparator()
        A("Xoá ghi chú/ảnh đang chọn", lambda t: t.viewer.delete_selected_annot(), menu=m)
        A("Làm phẳng ghi chú (gắn chết vào trang)", self.flatten, menu=m)
        # --- Xem
        m = mb.addMenu("&Xem")
        self.a_zin = A("Phóng to", lambda t: t.viewer.set_zoom(t.viewer.zoom * 1.2), "Ctrl++", "zoomin", menu=m)
        self.a_zout = A("Thu nhỏ", lambda t: t.viewer.set_zoom(t.viewer.zoom / 1.2), "Ctrl+-", "zoomout", menu=m)
        A("Kích thước thật (100%)", lambda t: t.viewer.set_zoom(1.0), "Ctrl+0", menu=m)
        self.a_fitw = A("Vừa chiều rộng", lambda t: t.viewer.set_fit("width"), "Ctrl+1", "fitw", menu=m)
        self.a_fitp = A("Vừa cả trang", lambda t: t.viewer.set_fit("page"), "Ctrl+2", "fitp", menu=m)
        m.addSeparator()
        self.a_side = A("Hiện thanh bên (trang, bookmark)", self.side_toggle, "F4", "sidebar", menu=m)
        m.addSeparator()
        self.a_cmp = A("So sánh song song hai tài liệu (gốc – dịch)", self.compare, "F6", "compare", menu=m,
                       tip="Đặt hai tài liệu (hai phiên bản, hoặc bản gốc và bản dịch) cạnh nhau; sửa được trực tiếp ở cả hai bên")
        self.a_sync = A("Bật/tắt cuộn đồng bộ khi so sánh", self.toggle_sync, "F7", "syncscroll", menu=m,
                        tip="Hai bên cuộn và thu phóng cùng nhau; tắt để canh lại vị trí từng bên")
        self.a_diff = A("Tô sáng chỗ khác nhau giữa hai tài liệu", self.toggle_diff, "F8", "diff", menu=m,
                        tip="Đánh dấu những chữ khác nhau giữa hai tài liệu đang so sánh (trái: đỏ, phải: xanh)")
        self.a_dnext = A("Tới chỗ khác nhau tiếp theo", lambda t: t.goto_diff(1), "F9", "diffnext", menu=m)
        self.a_dprev = A("Tới chỗ khác nhau trước đó", lambda t: t.goto_diff(-1), "Shift+F9", "diffprev", menu=m)
        self.a_cmp.setCheckable(True)
        self.a_sync.setCheckable(True)
        self.a_diff.setCheckable(True)
        m.addSeparator()
        A("Toàn màn hình", lambda: self.showNormal() if self.isFullScreen() else self.showFullScreen(), "F11",
          doc=False, menu=m, guard=False)
        # --- Trang
        m = mb.addMenu("T&rang")
        self.page_menu = m
        self.a_rotl = A("Xoay trái 90°", lambda t: self.rotate(t, -90), "Ctrl+Shift+L", "rotl", menu=m)
        self.a_rotr = A("Xoay phải 90°", lambda t: self.rotate(t, 90), "Ctrl+Shift+R", "rotr", menu=m)
        self.a_del = A("Xoá trang đang chọn", self.delete_pages, None, "delete", menu=m)
        A("Nhân đôi trang", self.duplicate_page, menu=m)
        A("Chuyển trang lên trước", lambda t: self.move_page(t, -1), "Ctrl+Shift+Up", menu=m)
        A("Chuyển trang xuống sau", lambda t: self.move_page(t, 1), "Ctrl+Shift+Down", menu=m)
        m.addSeparator()
        A("Chèn trang trắng sau trang này", self.insert_blank, menu=m)
        A("Chèn file khác vào sau trang này…", self.insert_file, menu=m)
        m.addSeparator()
        A("Đánh số trang…", self.page_numbers, menu=m)
        A("Đóng dấu chìm (watermark)…", self.watermark, menu=m)
        # --- Công cụ
        m = mb.addMenu("&Công cụ")
        grp = QActionGroup(self)
        defs = [("hand", "Bàn tay (di chuyển, chọn ghi chú)", "hand", "H"), ("select", "Chọn chữ / hình ảnh", "select", "V"), None,
                ("edittext", "Sửa chữ gốc", "edittext", "E"), ("text", "Thêm chữ", "text", "T"),
                ("image", "Chèn ảnh", "image", None), ("erase", "Xoá trắng một vùng", "erase", None), None,
                ("highlight", "Tô sáng", "highlight", None), ("underline", "Gạch chân", "underline", None),
                ("strike", "Gạch ngang", "strike", None), ("note", "Ghi chú dán", "note", None), None,
                ("rect", "Hình chữ nhật", "rect", None), ("ellipse", "Hình elip", "ellipse", None),
                ("line", "Đường thẳng", "line", None), ("arrow", "Mũi tên", "arrow", None), ("ink", "Vẽ tự do", "ink", None)]
        for d in defs:
            if d is None:
                m.addSeparator()
                continue
            key, text, ic, sc = d
            a = QAction(icon(ic), text, self, checkable=True)
            a.setToolTip(text + (f"  ({sc})" if sc else ""))
            if sc:
                a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _=False, k=key: self.pick_tool(k))
            grp.addAction(a)
            m.addAction(a)
            self.tool_actions[key] = a
            self.doc_actions.append(a)
        self.tool_actions["hand"].setChecked(True)
        # --- Chuyển đổi
        # --- Bookmark
        m = mb.addMenu("&Bookmark")
        A("Thêm bookmark tại vị trí đang xem", lambda t: self.bookmark_add(t, False), "Ctrl+B", menu=m)
        A("Thêm bookmark con của mục đang chọn", lambda t: self.bookmark_add(t, True), "Ctrl+Shift+B", menu=m)
        m.addSeparator()
        A("Tự tạo bookmark từ các tiêu đề…", self.bookmark_auto, menu=m)
        A("Tạo bookmark cho từng trang", self.bookmark_pages, menu=m)
        A("Xoá tất cả bookmark", self.bookmark_clear, menu=m)
        m = mb.addMenu("C&huyển đổi")
        A("Dịch tài liệu sang ngôn ngữ khác…", self.translate_doc, menu=m)
        A("Rà soát / sửa câu dịch của trang này…", self.review_translation, menu=m,
          tip="Bảng câu gốc – câu dịch của trang đang xem: sửa câu dịch, trang được dựng lại đúng bố cục")
        m.addSeparator()
        A("PDF → Word (.docx)…", self.to_word, menu=m)
        A("PDF → Excel (.xlsx)…", self.to_excel, menu=m)
        A("PDF → Ảnh (PNG/JPG)…", self.to_images, menu=m)
        A("PDF → Văn bản (.txt)…", self.to_text, menu=m)
        A("PDF → HTML…", self.to_html, menu=m)
        A("Xuất mọi hình ảnh trong PDF ra thư mục…", self.export_images, menu=m)
        m.addSeparator()
        self.a_split = A("Tách file PDF…", self.split, None, "split", menu=m)
        A("Nhận dạng chữ (OCR) cho bản scan…", self.ocr, menu=m)
        A("Soát lỗi chữ OCR…", self.ocr_fix_doc, menu=m,
          tip="Tìm và sửa chữ nhận dạng sai (mất dấu, đọc nhầm, dính chữ) trên trang đã OCR: tự đọc lại, gợi ý, sửa tay, "
              "hoặc nhờ Gemini.")
        self.a_auto_ocr = A("Tự nhận dạng chữ khi kéo chọn / tìm trên trang scan", self._toggle_auto_ocr, doc=False,
                            menu=m, guard=False,
                            tip="Trang scan hoặc file in ra PDF (chữ là ảnh/nét vẽ): khi kéo chọn chữ hoặc tìm kiếm, app tự đọc "
                                "chữ của trang đó (vài giây). Chỉ mở / xem file thì không chạy. Không sửa file.")
        self.a_auto_ocr.setCheckable(True)
        self.a_auto_ocr.setChecked(self.cfg.get("auto_ocr", True))
        A("Nén giảm dung lượng…", self.compress, menu=m)
        # --- Ký & bảo mật
        m = mb.addMenu("&Ký && Bảo mật")
        self.a_sign = A("Ký số (chọn vị trí hiện chữ ký)…", lambda t: self.pick_tool("sign"), "Ctrl+Shift+K", "sign", menu=m,
                        tip="Ký số bằng USB token hoặc file .pfx")
        A("Ký số không hiện khung chữ ký…", lambda t: self.do_sign(t, None, None), menu=m)
        self.a_verify = A("Kiểm tra chữ ký số", self.verify, None, "verify", menu=m)
        m.addSeparator()
        self.a_hand = A("Chèn ảnh chữ ký tay / con dấu…", self.hand_signature, None, "handsign", menu=m)
        m.addSeparator()
        self.a_lock = A("Đặt mật khẩu cho file…", self.set_password, None, "lock", menu=m)
        A("Gỡ mật khẩu", self.remove_password, menu=m)
        A("Mở thư mục chứng thư gốc tin cậy", self.open_trust_dir, doc=False, menu=m)
        # --- Trợ giúp
        m = mb.addMenu("Trợ &giúp")
        A("Hướng dẫn sử dụng", self.open_manual, doc=False, menu=m, guard=False)
        A("Danh sách phím tắt", self.show_shortcuts, doc=False, menu=m, guard=False)
        m.addSeparator()
        A("Kiểm tra cập nhật…", self.check_update, doc=False, menu=m, guard=False,
          tip="Tìm bản mới nhất trên GitHub, tải về và cài đặt luôn")
        A("Giới thiệu", self.about, doc=False, menu=m, guard=False)
        self._apply_shortcuts()

    def _apply_shortcuts(self):
        """Gán phím tắt cho mọi chức năng theo bảng SHORTCUTS (một chỗ duy nhất để dễ rà soát)."""
        def walk(menu):
            for a in menu.actions():
                if a.isSeparator():
                    continue
                if a.menu():
                    walk(a.menu())
                    continue
                key = SHORTCUTS.get(a.text())
                a.setShortcut(QKeySequence(key) if key else QKeySequence())
                if a.text() in SHOW_ONLY:   # phím do khung xem trang tự xử lý, ở đây chỉ để hiển thị
                    a.setShortcutContext(Qt.WidgetShortcut)
                base = a.toolTip().split("  (")[0]
                a.setToolTip(base + (f"  ({key})" if key else ""))
        for act in self.menuBar().actions():
            if act.menu():
                walk(act.menu())

    def shortcut_table(self) -> list[tuple[str, list[tuple[str, str]]]]:
        out = []
        for act in self.menuBar().actions():
            rows = [(a.text().replace("…", ""), a.shortcut().toString(QKeySequence.NativeText))
                    for a in act.menu().actions() if not a.isSeparator() and not a.menu() and not a.shortcut().isEmpty()]
            if rows:
                out.append((act.text().replace("&&", "\x00").replace("&", "").replace("\x00", "&"), rows))
        return out

    def open_manual(self):
        """Mở file hướng dẫn sử dụng (PDF kèm theo app) ở một tab."""
        name = "Huong dan su dung PDF Editor Lite.pdf"
        roots = [getattr(sys, "_MEIPASS", ""), os.path.join(tools.app_dir(), "_internal"), tools.app_dir()]
        for root in roots:
            path = os.path.join(root, "assets", name) if root else ""
            if path and os.path.isfile(path):
                self.open_path(path)
                return
        self.info("Không tìm thấy file hướng dẫn kèm theo app (assets/" + name + ").")

    def component_status(self) -> str:
        """Bảng HTML: các thành phần tuỳ chọn (OCR, LibreOffice, key, AI trên máy…) có sẵn trên máy này không."""
        from . import guide, ocr
        from . import translate as T
        from .dialogs import data_dir
        import importlib.util
        st = {"frozen": tools.FROZEN, "data_dir": data_dir(), "gemini": bool(self.cfg.get("gemini_key")),
              "add": ("Chạy lại bộ cài PDF Editor Lite và tích thành phần này." if sys.platform.startswith("win") else
                      "Cài lại PDF Editor Lite bằng bộ cài mới nhất.") if tools.FROZEN else
                     "Xem mục Nhận dạng chữ (OCR) trong app để cài.",
              "add_ai": "Chạy lại bộ cài và tích “AI dịch chạy trên máy”, hoặc cài Ollama từ ollama.com."
                        if sys.platform != "linux" else
                        "Mở mục “PDF Editor Lite – Cài AI dịch trên máy” trong menu ứng dụng, hoặc cài Ollama từ ollama.com."}
        for key, fn in (("tess", tools.tess_languages), ("rapid", ocr.rapid_available),
                        ("pdf2docx", lambda: importlib.util.find_spec("pdf2docx") is not None),
                        ("openpyxl", lambda: importlib.util.find_spec("openpyxl") is not None),
                        ("pkcs11", lambda: importlib.util.find_spec("pkcs11") is not None)):
            try:
                st[key] = fn()
            except Exception:
                st[key] = None
        try:
            so = tools.find_soffice()
            st["office"] = "LibreOffice" if so else ("Microsoft Office" if tools.has_ms_office() else "")
        except Exception:
            st["office"] = ""
        try:
            st["visio"] = tools.visio_engine()
        except Exception:
            st["visio"] = ""
        try:
            st["local"] = ", ".join(f"{n} ({len(ms)} model)" for n, _b, ms in T.detect_local())
        except Exception:
            st["local"] = ""
        return "<table cellspacing='0' cellpadding='3'>" + guide.status_rows(st) + "</table>"

    def show_shortcuts(self):
        cols = []
        for title, rows in self.shortcut_table():
            body = "".join(f"<tr><td>{n}</td><td style='padding-left:18px'><b>{k}</b></td></tr>" for n, k in rows)
            cols.append(f"<h3 style='margin-bottom:2px'>{title}</h3><table cellpadding='2'>{body}</table>")
        extra = ("<h3 style='margin-bottom:2px'>Trong trang</h3><table cellpadding='2'>"
                 "<tr><td>Phóng to / thu nhỏ bằng chuột</td><td style='padding-left:18px'><b>Ctrl + lăn chuột</b></td></tr>"
                 "<tr><td>Cuộn một màn hình</td><td style='padding-left:18px'><b>Page Up / Page Down / Space</b></td></tr>"
                 "<tr><td>Về trang đầu / trang cuối</td><td style='padding-left:18px'><b>Ctrl+Home / Ctrl+End</b></td></tr>"
                 "<tr><td>Thôi công cụ đang dùng, bỏ chọn</td><td style='padding-left:18px'><b>Esc</b></td></tr>"
                 "<tr><td>Đổi tên bookmark</td><td style='padding-left:18px'><b>F2</b></td></tr></table>")
        d = ReportDialog(self, "Danh sách phím tắt", "".join(cols) + extra)
        d.resize(560, 660)
        d.exec()

    def _apply_icons(self):
        for act in self.menuBar().actions():
            if act.menu():
                apply_menu_icons(act.menu())
                # mỗi lần mở menu: làm mờ những mục lúc này không dùng được; đóng menu thì trả lại
                # (để phím tắt như Ctrl+C không bị khoá theo trạng thái cũ)
                act.menu().aboutToShow.connect(self._dim_unavailable)
                act.menu().aboutToHide.connect(lambda: QTimer.singleShot(0, self, self._update_ui))

    def _set(self, text: str, on: bool):
        for a in self.acts.get(text, []):
            a.setEnabled(bool(on))

    def _dim_compare(self, t):
        """Các mục chỉ dùng được khi có bản dịch / có tài liệu để so sánh: khoá ngay (cả nút, menu lẫn phím tắt)."""
        comparing = t.partner is not None
        self._set("Rà soát / sửa câu dịch của trang này…", self._review_tab(t) is not None)
        self.a_cmp.setEnabled(True)              # chỉ mở một tài liệu vẫn bấm được: app hỏi chọn file thứ hai
        self.a_cmp.setChecked(comparing)
        self.a_sync.setEnabled(comparing)
        self.a_sync.setChecked(comparing and t.sync)
        self.a_diff.setEnabled(comparing)
        self.a_diff.setChecked(comparing and t.diff_on)
        for a_ in (self.a_dnext, self.a_dprev):
            a_.setEnabled(comparing and t.diff_on and bool(t.diff_hunks))

    def _dim_unavailable(self):
        self.recent_menu.setEnabled(bool(self.cfg.get("recent")))   # không dò ổ đĩa mỗi lần cập nhật giao diện
        t = self.tab()
        self._side_label()
        if not t:
            return
        v, m = t.viewer, t.model
        n, cur = m.page_count, v.current_page()
        has_query = bool(self.search_box.text().strip())
        self._set("Sao chép chữ / hình ảnh đang chọn", v.sel_text or v.sel_image)
        self._set("Lưu hình ảnh đang chọn thành file…", v.sel_image)
        self._set("Xoá hình ảnh đang chọn khỏi trang", v.sel_image and not v.sel_image[1].get("graphic"))
        self._set("Xoá ghi chú/ảnh đang chọn", v.annot)
        self._set("Tìm tiếp", has_query)
        self._set("Tìm ngược lại", has_query)
        self._set("Chuyển trang lên trước", cur > 0)
        self._set("Chuyển trang xuống sau", cur < n - 1)
        self._set("Thêm bookmark con của mục đang chọn", t.bookmarks.tree.currentItem() is not None)
        self._set("Xoá tất cả bookmark", t.bookmarks.tree.topLevelItemCount() > 0)
        has_annot = getattr(m, "_has_annot", None)
        if has_annot is None:        # dò một lần rồi nhớ; tài liệu thay đổi thì dò lại (xem add_tab)
            has_annot = False
            try:
                for i in range(min(n, 400)):
                    if m.doc[i].first_annot is not None:
                        has_annot = True
                        break
            except Exception:
                has_annot = True
            m._has_annot = has_annot
        self._set("Làm phẳng ghi chú (gắn chết vào trang)", has_annot)
        self._dim_compare(t)
        self._set("Phóng to", v.zoom < 5.99)
        self._set("Thu nhỏ", v.zoom > 0.101)

    def _build_toolbars(self):
        tb = QToolBar("Chính")
        tb.setMovable(False)
        tb.setIconSize(QSize(22, 22))
        self.addToolBar(tb)
        for a in (self.a_open, self.a_save, self.a_print, None, self.a_undo, self.a_redo, None, self.a_side,
                  self.a_cmp, self.a_sync, self.a_diff, self.a_dprev, self.a_dnext,
                  self.a_zout):
            tb.addSeparator() if a is None else tb.addAction(a)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.addItems(["50%", "75%", "100%", "125%", "150%", "200%", "300%", "400%"])
        self.zoom_box.setFixedWidth(84)
        self.zoom_box.setInsertPolicy(QComboBox.NoInsert)
        self.zoom_box.textActivated.connect(self._zoom_typed)
        self.zoom_box.lineEdit().returnPressed.connect(lambda: self._zoom_typed(self.zoom_box.currentText()))
        tb.addWidget(self.zoom_box)
        for a in (self.a_zin, self.a_fitw, self.a_fitp, None):
            tb.addSeparator() if a is None else tb.addAction(a)
        self.page_box = QSpinBox()
        self.page_box.setFixedWidth(70)
        self.page_box.setKeyboardTracking(False)
        self.page_box.valueChanged.connect(self._goto_typed)
        self.page_lb = QLabel(" / 0 ")
        page_label = QLabel(" Trang ")
        tb.addWidget(page_label)
        tb.addWidget(self.page_box)
        tb.addWidget(self.page_lb)
        tb.addSeparator()
        for a in (self.a_rotl, self.a_rotr, self.a_del, self.a_merge, self.a_split):
            tb.addAction(a)
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(sp)
        tb.addAction(self.a_find)
        self.find_bar = FindBar(self, self.tabs)
        self.search_box = self.find_bar.edit       # ô tìm nằm trong khung tìm nổi
        self.search_lb = self.find_bar.status
        self.search_box.textChanged.connect(lambda s: (not s) and self.do_search(True))
        self.search_box.textChanged.connect(lambda *_: self._dim_unavailable())

        self.addToolBarBreak()
        t2 = QToolBar("Công cụ")
        t2.setMovable(False)
        t2.setIconSize(QSize(22, 22))
        self.addToolBar(t2)
        order = ["hand", "select", None, "edittext", "text", "image", "erase", None, "highlight", "underline", "strike",
                 "note", None, "rect", "ellipse", "line", "arrow", "ink", None]
        for k in order:
            t2.addSeparator() if k is None else t2.addAction(self.tool_actions[k])
        color_label = QLabel(" Màu ")
        t2.addWidget(color_label)
        self.color_btn = QToolButton()
        self.color_btn.setFixedSize(30, 22)
        self.color_btn.setToolTip("Màu của công cụ đang chọn")
        self.color_btn.clicked.connect(self.pick_color)
        t2.addWidget(self.color_btn)
        width_label = QLabel("  Nét ")
        t2.addWidget(width_label)
        self.width_box = QDoubleSpinBox()
        self.width_box.setRange(0.5, 12)
        self.width_box.setSingleStep(0.5)
        self.width_box.setValue(1.5)
        self.width_box.setFixedWidth(64)
        self.width_box.valueChanged.connect(lambda v: self.tab() and setattr(self.tab().viewer, "line_width", v))
        t2.addWidget(self.width_box)
        # ô chỉ dùng được khi có tài liệu đang mở: chưa mở file thì khoá mờ như các nút khác
        self.doc_widgets = [self.zoom_box, page_label, self.page_box, self.page_lb, color_label, self.color_btn,
                            width_label, self.width_box]
        t2.addSeparator()
        for a in (self.a_hand, self.a_sign, self.a_verify, self.a_lock):
            b = QToolButton()
            b.setDefaultAction(a)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            t2.addWidget(b)
        self.a_hand.setIconText("Chữ ký tay")
        self.a_sign.setIconText("Ký số")
        self.a_verify.setIconText("Kiểm tra chữ ký")
        self.a_lock.setIconText("Mật khẩu")

    # ---------------------------------------------------------------- trạng thái
    def _tab_changed(self, *_):
        self._update_ui()

    def _update_ui(self):
        t = self.tab()
        self.stack.setCurrentIndex(1 if self.tabs.count() else 0)
        self._side_label()
        for a in self.doc_actions:
            a.setEnabled(t is not None)
        for w in getattr(self, "doc_widgets", ()):
            w.setEnabled(t is not None)
        if not t:
            self.setWindowTitle(APP_NAME)
            self.page_lb.setText(" / 0 ")
            self.zoom_box.setEditText("")        # chưa có tài liệu: ô trống, không hiện số giả
            self.page_box.blockSignals(True)
            self.page_box.setSpecialValueText(" ")
            self.page_box.setRange(0, 0)
            self.page_box.blockSignals(False)
            self.color_btn.setStyleSheet("QToolButton{background:transparent;border:1px solid #c4c7c5;border-radius:3px;}")
            return
        self.page_box.setSpecialValueText("")
        m = t.model
        self.a_undo.setEnabled(bool(m.undo_stack))
        self.a_redo.setEnabled(bool(m.redo_stack))
        # các mục/nút luôn phản ánh trạng thái tài liệu (cả trên thanh công cụ)
        self.a_save.setEnabled(m.dirty)
        self.a_del.setEnabled(m.page_count > 1)
        self.a_split.setEnabled(m.page_count > 1)
        self.a_verify.setEnabled(bool(getattr(m, "has_sig", False)))
        self._set("Gỡ mật khẩu", m.password)
        self._dim_compare(t)
        self.setWindowTitle(f"{'● ' if m.dirty else ''}{m.title} – {APP_NAME}")
        i = self.tabs.indexOf(t)
        om = t.own_model
        self.tabs.setTabText(i, ("● " if om.dirty else "") + om.title + ("  ⇄" if t.partner is not None else ""))
        self.tabs.setTabToolTip(i, om.path or "Chưa lưu")
        if t.partner_tab is not None:            # sửa bên bản gốc thì tab của bản gốc cũng phải hiện dấu chưa lưu
            pm = t.partner_tab.own_model
            self.tabs.setTabText(self.tabs.indexOf(t.partner_tab), ("● " if pm.dirty else "") + pm.title)
        self.page_box.blockSignals(True)
        self.page_box.setRange(1, max(1, m.page_count))
        self.page_box.setValue(t.viewer.current_page() + 1)
        self.page_box.blockSignals(False)
        self.page_lb.setText(f" / {m.page_count} ")
        self.zoom_box.setEditText(f"{round(t.viewer.zoom * 100)}%")
        a = self.tool_actions.get(t.viewer.tool)
        if a:
            a.setChecked(True)
        else:
            for x in self.tool_actions.values():
                x.setChecked(False)
        self._update_color()
        # Trạng thái mờ/sáng của từng mục luôn được tính lại ở đây (không chờ tới lúc mở menu), để menu hiện đúng ngay
        # từ lần rê chuột đầu tiên và phím tắt của mục không dùng được cũng bị khoá.
        self._dim_unavailable()

    def _update_color(self):
        t = self.tab()
        if t:
            c = t.viewer.colors[t.viewer._color_group()]
            self.color_btn.setStyleSheet(f"QToolButton{{background:{c.name()};border:1px solid #80868b;border-radius:3px;}}")

    def pick_color(self):
        t = self.tab()
        if not t:
            return
        g = t.viewer._color_group()
        c = QColorDialog.getColor(t.viewer.colors[g], self, "Chọn màu")
        if c.isValid():
            t.viewer.colors[g] = c
            self._update_color()

    def _zoom_typed(self, text: str):
        t = self.tab()
        try:
            v = float(text.replace("%", "").replace(",", ".").strip()) / 100
        except ValueError:
            return
        if t and v > 0:
            t.viewer.set_zoom(v)
            t.viewer.setFocus()

    def _goto_typed(self, v: int):
        t = self.tab()
        if t:
            t.viewer.goto_page(v - 1)

    def pick_tool(self, key: str):
        t = self.tab()
        if not t:
            return
        if key == "image":
            p, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh để chèn", self.cfg.get("last_dir", ""), IMG_FILTER)
            if not p:
                self._update_ui()
                return
            t.viewer.set_tool("image", p)
        else:
            t.viewer.set_tool(key)
        t.viewer.setFocus()

    def do_search(self, forward: bool):
        t = self.tab()
        if t and self.search_box.text().strip() and not self.find_bar.isVisible():
            self.find_bar.place()            # F3 khi khung tìm đang đóng: hiện lại khung để thấy thứ tự kết quả
            self.find_bar.show()
            self.find_bar.raise_()
        if t:
            self._search_status(t.viewer.search(self.search_box.text(), forward))

    def _search_status(self, s: str) -> None:
        self.search_lb.setText(s)

    def show_find(self):
        self.find_bar.open()

    # ---------------------------------------------------------------- mở / đóng
    def add_tab(self, model: DocModel) -> DocTab:
        t = DocTab(model, self)
        v = t.own_viewer
        self.wire_viewer(t, v)
        # Tab có thể bị kéo sang cửa sổ khác: các tín hiệu luôn gọi tới cửa sổ đang chứa tab (t.main) lúc đó
        model.stateChanged.connect(lambda: t.main._update_ui())
        model.changed.connect(lambda *_: setattr(model, "_has_annot", None))
        def refresh(*_):
            try:
                if t.main.tab() is t:
                    t.main._dim_unavailable()
            except RuntimeError:      # cửa sổ đang đóng: các thành phần giao diện đã bị huỷ
                pass
        t.bookmarks.tree.currentItemChanged.connect(refresh)
        t.bookmarks.tree.model().rowsInserted.connect(refresh)
        t.bookmarks.tree.model().rowsRemoved.connect(refresh)
        t.bookmarks.tree.model().modelReset.connect(refresh)
        i = self.tabs.addTab(t, model.title)
        self.tabs.setCurrentIndex(i)
        self._update_ui()
        QTimer.singleShot(0, v, v.apply_zoom)
        return t

    def wire_viewer(self, t: DocTab, v: Viewer):
        cur = lambda: t.main.tab() is t and t.viewer is v      # noqa: E731  (t.main: cửa sổ đang chứa tab lúc đó)
        v.message.connect(lambda s_: t.main.msg(s_))
        v.searchChanged.connect(lambda s_: t.main._search_status(s_) if cur() else None)
        v.pageChanged.connect(lambda *_: t.main._update_ui() if cur() else None)
        v.zoomChanged.connect(lambda *_: t.main._update_ui() if cur() else None)
        v.toolChanged.connect(lambda *_: t.main._update_ui() if cur() else None)
        v.signRequested.connect(lambda pg, rect: t.main.guard(lambda: t.main.do_sign(t, pg, rect))())
        v.selectionChanged.connect(lambda *_: t.main._dim_unavailable() if cur() else None)

    # ---------------------------------------------------------------- so sánh song song
    def doc_tabs(self) -> list[DocTab]:
        return [w for w in (self.tabs.widget(i) for i in range(self.tabs.count())) if isinstance(w, DocTab)]

    def compare(self, t: DocTab):
        if t.partner is not None:
            t.stop_compare()
            return self.msg("Đã tắt so sánh song song.")
        others = [x for x in self.doc_tabs() if x is not t]
        if not others:                            # mới mở một tài liệu: chọn luôn file thứ hai để so
            path, _ = QFileDialog.getOpenFileName(self, f"Chọn file để so sánh với “{t.own_model.title}”",
                                                  self.cfg.get("last_dir", ""), OPEN_FILTER)
            if not path:
                return
            other = self.open_path(path)
            if other is None or other is t:
                return
            return self.start_compare(other, t, ("Tài liệu 1", "Tài liệu 2"))
        back = [x for x in others if x.source_tab is t]
        if t.source_tab in others:
            return self.start_compare(t, t.source_tab)
        if back:                                  # đang đứng ở bản gốc: chuyển sang tab bản dịch rồi so sánh
            return self.start_compare(back[-1], t)
        other = others[0]
        if len(others) > 1:
            names = [f"{i + 1}. {x.own_model.title}" for i, x in enumerate(others)]
            name, ok = QInputDialog.getItem(self, APP_NAME, f"So sánh “{t.own_model.title}” với tài liệu nào?\n"
                                            "(tài liệu được chọn nằm bên trái)", names, 0, False)
            if not ok:
                return
            other = others[names.index(name)]
        self.start_compare(t, other, ("Tài liệu 1", "Tài liệu 2"))

    def start_compare(self, t: DocTab, other: DocTab, kinds=("Bản gốc", "Bản dịch")):
        self.tabs.setCurrentWidget(t)
        t.start_compare(other, kinds)
        self._update_ui()
        self.msg("Đang so sánh song song. Bấm vào bên nào thì sửa, lưu, hoàn tác… áp dụng cho bên đó. Bấm F6 để tắt.", 15000)
        if kinds[1] != "Bản dịch":               # so hai file thường: tô sáng luôn chỗ khác nhau (gốc – dịch thì chữ nào cũng khác)
            t.set_diff(True)
            self._update_ui()

    def toggle_diff(self, t: DocTab):
        if t.partner is None:
            return
        t.set_diff(not t.diff_on)
        self._update_ui()
        if not t.diff_on:
            self.msg("Đã tắt tô sáng chỗ khác nhau.")

    def toggle_sync(self, t: DocTab):
        t.sync = not t.sync
        if t.sync and t.partner is not None:
            other = t.partner if t.active is t.own_viewer else t.own_viewer
            t._follow_zoom(t.active, other)
        self._update_ui()
        self.msg("Cuộn đồng bộ hai bên: " + ("BẬT" if t.sync else "TẮT (mỗi bên cuộn riêng để canh lại vị trí)"))

    def convert_dialog(self):
        """Tạo PDF từ file không phải PDF (ảnh, Word, Excel, PowerPoint...)."""
        ps, _ = QFileDialog.getOpenFileNames(self, "Chọn file để tạo PDF", self.cfg.get("last_dir", ""), TOPDF_FILTER)
        for p in ps:
            self.open_path(p)

    def visio_convert(self):
        """Chuyển một hoặc nhiều file Visio sang PDF vector hoặc ảnh chất lượng cao."""
        eng = tools.visio_engine()
        if not eng:
            raise tools.PdfError("Cần Microsoft Visio hoặc LibreOffice (miễn phí) để chuyển file Visio.\n\n"
                                 + ("Chạy lại bộ cài PDF Editor Lite và tích thành phần LibreOffice, hoặc cài "
                                    "LibreOffice từ libreoffice.org." if sys.platform.startswith("win") else
                                    "Cài LibreOffice từ libreoffice.org rồi thử lại."))
        ps, _ = QFileDialog.getOpenFileNames(self, "Chọn file Visio", self.cfg.get("last_dir", ""), VISIO_FILTER)
        if not ps:
            return
        o = form_dialog(self, "Visio → PDF / Ảnh", [
            ("fmt", "Xuất ra", "choice", self.cfg.get("visio_fmt", "pdf"), [
                ("pdf", "PDF vector (nét ở mọi mức phóng, in đẹp nhất)"),
                ("png", "PNG (ảnh không mất chất lượng)"),
                ("jpg", "JPG (chất lượng 100, file nhỏ hơn PNG)"),
                ("svg", "SVG (vector, chèn web / Word / thiết kế)")]),
            ("dpi", "Độ phân giải ảnh PNG / JPG (DPI)", "int", self.cfg.get("visio_dpi", 300), (72, 1200)),
            ("transparent", "PNG nền trong suốt", "bool", self.cfg.get("visio_transparent", False)),
            ("open", "Mở PDF trong app sau khi chuyển", "bool", self.cfg.get("visio_open", len(ps) == 1))],
            note=f"Công cụ dựng bản vẽ: {eng}"
                 + (" (đúng như bản gốc)." if eng == "Microsoft Visio" else
                    ". Máy có Microsoft Visio thì app tự dùng Visio để giống bản gốc nhất.")
                 + "\n300 DPI là chuẩn in ấn; 600 DPI cho bản vẽ nhiều chi tiết nhỏ. Trang khổ rất lớn được tự hạ DPI "
                   "để không tràn bộ nhớ.",
            ok_text="Chọn thư mục lưu…")
        if o is None:
            return
        self.cfg.update(visio_fmt=o["fmt"], visio_dpi=o["dpi"], visio_transparent=o["transparent"], visio_open=o["open"])
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu", os.path.dirname(ps[0]))
        if not d:
            return
        self.cfg["last_dir"] = os.path.dirname(ps[0])
        self.cfg.save()
        fmt = o["fmt"]
        outs: list[str] = []
        errs: list[str] = []
        lowered: list[str] = []
        engines: set[str] = set()
        prog, cb = self.progress("Đang chuyển file Visio…")
        try:
            for k, p in enumerate(ps):
                prog.setLabelText(f"Đang chuyển {os.path.basename(p)} ({k + 1}/{len(ps)})…")
                cb(k, len(ps))
                stem = Path(p).stem
                try:
                    with tempfile.TemporaryDirectory() as td:
                        pdf = os.path.join(td, "o.pdf")
                        engines.add(tools.visio_to_pdf(p, pdf))
                        if fmt == "pdf":
                            dst = self._free_name(os.path.join(d, stem + ".pdf"))
                            shutil.copyfile(pdf, dst)
                            outs.append(dst)
                            continue
                        doc = pymupdf.open(pdf)
                        try:
                            files, low = tools.export_pdf_pages(doc, d, stem, fmt, o["dpi"], o["transparent"])
                        finally:
                            doc.close()
                        outs += files
                        lowered += [f"{os.path.basename(p)} trang {n}: {v} DPI" for n, v in low]
                except tools.PdfError as e:
                    errs.append(f"{os.path.basename(p)}: {e}")
                except Exception as e:
                    errs.append(f"{os.path.basename(p)}: {type(e).__name__}: {e}")
            cb(len(ps), len(ps))
        finally:
            prog.close()
        if fmt == "pdf" and o["open"]:
            for f in outs:
                self.open_path(f)
        lines = []
        if outs:
            kind = {"pdf": "file PDF", "png": "ảnh PNG", "jpg": "ảnh JPG", "svg": "file SVG"}[fmt]
            lines.append(f"Đã xuất {len(outs)} {kind} bằng {', '.join(sorted(engines))} vào:\n{d}")
        if lowered:
            lines.append("Trang khổ quá lớn, đã tự hạ độ phân giải để không tràn bộ nhớ:\n" + "\n".join(lowered[:10]))
        if errs:
            lines.append("Không chuyển được:\n" + "\n".join(errs[:10]))
        (self.error if errs and not outs else self.info)("\n\n".join(lines))
        self.msg(f"Đã chuyển {len(ps) - len(errs)}/{len(ps)} file Visio.")

    @staticmethod
    def _free_name(path: str) -> str:
        """Tên file chưa có trên đĩa: thêm (2), (3)… nếu trùng, để không ghi đè file sẵn có."""
        if not os.path.exists(path):
            return path
        stem, ext = os.path.splitext(path)
        i = 2
        while os.path.exists(f"{stem} ({i}){ext}"):
            i += 1
        return f"{stem} ({i}){ext}"

    def open_dialog(self):
        ps, _ = QFileDialog.getOpenFileNames(self, "Mở file", self.cfg.get("last_dir", ""), OPEN_FILTER)
        for p in ps:
            self.open_path(p)

    def open_path(self, path: str) -> DocTab | None:
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            self.error(f"Không tìm thấy file:\n{path}")
            return None
        for win in [self] + [x for x in _WINDOWS if x is not self]:    # file đã mở ở cửa sổ nào thì chuyển tới tab đó
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if w.own_model.path and os.path.normcase(w.own_model.path) == os.path.normcase(path):
                    win.tabs.setCurrentIndex(i)
                    if win is not self:
                        win.bring_up()
                    return w
        self.cfg["last_dir"] = os.path.dirname(path)
        ext = Path(path).suffix.lower()
        self.busy()
        name = os.path.basename(path)
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        if ext != ".pdf":
            self.loading(f"Đang chuyển {name} sang PDF…")
        elif size > LOADING_MIN_BYTES:        # file nhỏ mở gần như tức thì: không hiện bảng cho khỏi nháy
            self.loading(f"Đang mở {name}…")
        try:
            if ext == ".pdf":
                data = Path(path).read_bytes()
                pw = None
                while True:
                    try:
                        model = DocModel(data, path, pw)
                        break
                    except PermissionError:
                        self.done()
                        pw, ok = QInputDialog.getText(self, "File có mật khẩu",
                                                      ("Mật khẩu chưa đúng, nhập lại:\n" if pw is not None
                                                       else "Nhập mật khẩu để mở:\n") + os.path.basename(path),
                                                      QLineEdit.Password)
                        if not ok:
                            return None
                note = ""
            else:
                data, eng = tools.any_to_pdf_bytes(path)
                model = DocModel(data, None, title=Path(path).stem + ".pdf")
                note = f"Đã tạo PDF từ {os.path.basename(path)}" + (f" bằng {eng}" if eng else "") + ". Bấm Lưu để ghi file."
        except tools.PdfError as e:
            self.done()
            self.error(str(e))
            return None
        except Exception as e:
            self.done()
            self.error(f"Không mở được file:\n{type(e).__name__}: {e}")
            return None
        model.has_sig = b"/ByteRange" in data
        try:
            t = self.add_tab(model)         # dựng tab, vẽ trang đầu: bảng chờ vẫn hiện tới khi xong
        finally:
            self.done()
        if ext == ".pdf":
            rec = [p for p in self.cfg.get("recent", []) if p != path]
            self.cfg["recent"] = [path] + rec[:11]
            if model.has_sig:
                note = "Tài liệu này có chữ ký số. Xem tại Ký & Bảo mật → Kiểm tra chữ ký số."
        self.cfg.save()
        self.msg(note or f"Đã mở {os.path.basename(path)} ({model.page_count} trang)")
        return t

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.cfg.get("recent", []):
            if os.path.exists(p):
                self.recent_menu.addAction(icon("pdf"), p, lambda p=p: self.open_path(p))
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction("(chưa có)").setEnabled(False)

    def new_blank(self):
        d = pymupdf.open()
        d.new_page(width=595, height=842)
        data = d.tobytes()
        d.close()
        m = DocModel(data, None, title="Tài liệu mới.pdf")
        m.has_sig = False
        self.add_tab(m)

    def images_to_pdf(self):
        dlg = ImagesToPdfDialog(self, self.cfg)
        if not dlg.exec() or not dlg.paths():
            return
        self.cfg.save()
        prog, cb = self.progress("Đang tạo PDF từ ảnh…")
        try:
            data = tools.images_to_pdf(dlg.paths(), progress=cb, **dlg.options())
        finally:
            prog.close()
        m = DocModel(data, None, title="Ảnh ghép.pdf")
        m.has_sig = False
        self.add_tab(m)
        self.msg(f"Đã tạo PDF {m.page_count} trang từ ảnh. Bấm Lưu để ghi file.")

    def maybe_save(self, t: DocTab) -> bool:
        if not t.own_model.dirty:
            return True
        self.tabs.setCurrentWidget(t)
        t.set_active(t.own_viewer)
        r = QMessageBox.question(self, APP_NAME, f"“{t.model.title}” có thay đổi chưa lưu. Lưu lại?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            return self._save(t, t.model.path)
        return True

    def close_tab(self, i: int, force: bool = False):
        t = self.tabs.widget(i)
        if not isinstance(t, DocTab):
            return
        if not force and not self.maybe_save(t):
            return
        t.stop_compare()
        for x in [x for w in _WINDOWS for x in w.doc_tabs()]:   # tab khác (cả ở cửa sổ khác) đang so sánh với tài liệu
            if x.partner_tab is t:                               # này: tắt so sánh trước khi đóng
                x.stop_compare()
            if x.source_tab is t:
                x.source_tab = None
        self.tabs.removeTab(i)
        t.shutdown()                             # dừng mọi hẹn giờ của tab trước khi đóng tài liệu
        t.own_model.close()
        t.deleteLater()
        self._update_ui()

    def closeEvent(self, e):
        for i in range(self.tabs.count()):
            if not self.maybe_save(self.tabs.widget(i)):
                e.ignore()
                return
        self.cfg.save()
        if not self._primary:            # cửa sổ tách ra: đóng hẳn, đóng luôn các tài liệu của nó
            for i in range(self.tabs.count() - 1, -1, -1):
                self.close_tab(i, force=True)
            if getattr(self, "find_bar", None) is not None:
                self.find_bar.hide()
            if self in _WINDOWS:
                _WINDOWS.remove(self)
            e.accept()
            return
        if getattr(self, "_resident", False) and not getattr(self, "_quitting", False):
            # khởi động nhanh: đóng các tab, ẩn cửa sổ, app vẫn chạy nền để lần mở sau hiện ngay
            for i in range(self.tabs.count() - 1, -1, -1):
                self.close_tab(i, force=True)
            if getattr(self, "find_bar", None) is not None:
                self.find_bar.hide()
            self.hide()
            e.ignore()
            return
        e.accept()

    # ---------------------------------------------------------------- khởi động nhanh
    def setup_resident(self, background: bool) -> None:
        from . import faststart
        on = faststart.is_enabled()
        self.a_fast.setChecked(on)
        self._resident = on or background
        if self._resident:
            self._make_tray()
            QApplication.instance().setQuitOnLastWindowClosed(False)
            if background:       # dựng sẵn mọi thứ (phông chữ, kiểu giao diện) trong lúc chưa ai cần tới
                QTimer.singleShot(1500, self, lambda: self.isVisible() or self.grab())

    def _make_tray(self) -> None:
        if getattr(self, "_tray", None) is not None:
            return
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(QApplication.instance().windowIcon(), self)
        tray.setToolTip(APP_NAME + " (khởi động nhanh)")
        menu = QMenu(self)
        menu.addAction("Mở " + APP_NAME, self.bring_up)
        menu.addSeparator()
        menu.addAction("Thoát hẳn", self.quit_app)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda r: self.bring_up() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        tray.show()
        self._tray = tray

    def bring_up(self) -> None:
        if not self.isVisible():
            self.place_centered()
            self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        for w in [x for x in _WINDOWS if not x._primary]:      # đóng các cửa sổ tách ra trước (hỏi lưu từng tài liệu)
            if not w.close():
                return
        main = next((x for x in _WINDOWS if x._primary), self)
        main._quitting = True
        if main.close():
            tray = getattr(main, "_tray", None)
            if tray is not None:
                tray.hide()
            QApplication.instance().quit()
        else:
            main._quitting = False

    def set_fast_start(self, on: bool) -> None:
        main = next((x for x in _WINDOWS if x._primary), self)
        if main is not self:             # biểu tượng khay và chế độ chạy nền thuộc về cửa sổ chính
            return main.set_fast_start(on)
        for w in _WINDOWS:
            w.a_fast.setChecked(on)
        from . import faststart
        try:
            faststart.set_enabled(on)
        except Exception as ex:
            self.a_fast.setChecked(faststart.is_enabled())
            self.error(f"Không đổi được thiết lập khởi động nhanh:\n{ex}")
            return
        self._resident = on
        if on:
            self._make_tray()
            QApplication.instance().setQuitOnLastWindowClosed(False)
            self.info("Đã bật khởi động nhanh.\n\nTừ lần bật máy sau, PDF Editor Lite chạy sẵn ở chế độ ẩn (biểu tượng ở khay "
                      "hệ thống, góc dưới bên phải màn hình): mở file PDF là hiện ngay, không phải chờ.\n\n"
                      "Đóng cửa sổ thì app vẫn chạy nền. Muốn tắt hẳn: Tệp → Thoát, hoặc chuột phải biểu tượng ở khay → Thoát hẳn.")
        else:
            tray = getattr(self, "_tray", None)
            if tray is not None:
                tray.hide()
                self._tray = None
            QApplication.instance().setQuitOnLastWindowClosed(True)
            self.msg("Đã tắt khởi động nhanh.")

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and self in _WINDOWS:
            _WINDOWS.remove(self)        # cửa sổ vừa dùng nằm cuối danh sách: file mở sau sẽ vào cửa sổ này
            _WINDOWS.append(self)
        super().changeEvent(e)

    # ---------------------------------------------------------------- kéo tab giữa các cửa sổ
    def drag_tab(self, t: DocTab) -> None:
        """Kéo tab ra khỏi thanh tab (như Chrome/Edge): thả vào cửa sổ PDF Editor Lite khác thì thành tab của cửa sổ đó,
        thả ra chỗ trống thì tách thành cửa sổ mới ngay chỗ thả."""
        if self.tabs.indexOf(t) < 0:
            return
        mime = QMimeData()
        mime.setData(TAB_MIME, b"1")
        drag = QDrag(self.tabs.tabBar())
        drag.setMimeData(mime)
        pix = t.grab()
        if not pix.isNull():
            pix = pix.scaled(360, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            drag.setPixmap(pix)
            drag.setHotSpot(QPoint(pix.width() // 2, 12))
        _DRAG.clear()
        _DRAG["tab"] = t
        try:
            drag.exec(Qt.MoveAction)
            dest, index = _DRAG.get("dest"), _DRAG.get("index", -1)
        finally:
            _DRAG.clear()
        # chuyển tab sau khi kéo thả đã xong hẳn (không làm trong lúc thả, khi thanh tab nguồn vẫn đang xử lý chuột)
        if dest is not None:
            self.move_tab(t, dest, index)
            if dest is not self:
                dest.bring_up()
        else:
            self.detach_tab(t, QCursor.pos())

    def detach_tab(self, t: DocTab, pos: QPoint | None = None) -> None:
        """Tách tab ra thành cửa sổ riêng. Cửa sổ chỉ có một tab thì chỉ dời cửa sổ tới chỗ thả."""
        size = self.normalGeometry().size() if self.isMaximized() or self.isFullScreen() else self.size()
        if self.tabs.count() <= 1:
            if pos is not None and not (self.isMaximized() or self.isFullScreen()):
                self.move(pos - QPoint(size.width() // 2, 15))
            return
        w = MainWindow(self.cfg)
        w.setAttribute(Qt.WA_DeleteOnClose)
        w.a_fast.setChecked(self.a_fast.isChecked())
        w.resize(size)
        w.move(pos - QPoint(size.width() // 2, 15) if pos is not None else self.pos() + QPoint(40, 40))
        w.show()
        self.move_tab(t, w)
        w.raise_()
        w.activateWindow()

    def move_tab(self, t: DocTab, dest: "MainWindow", index: int = -1) -> None:
        """Chuyển tab t sang cửa sổ dest (vị trí index, -1 = cuối), giữ nguyên tài liệu và các thay đổi chưa lưu."""
        i = self.tabs.indexOf(t)
        if i < 0:
            return
        if dest is self:                         # thả lại vào chính cửa sổ này: chỉ đổi chỗ trong thanh tab
            if index > i:
                index -= 1
            if 0 <= index < self.tabs.count() and index != i:
                self.tabs.tabBar().moveTab(i, index)
            return
        t.stop_compare()                         # so sánh song song chỉ chạy giữa hai tab cùng một cửa sổ
        for x in self.doc_tabs():
            if x.partner_tab is t:
                x.stop_compare()
        text, tip = self.tabs.tabText(i), self.tabs.tabToolTip(i)
        self.tabs.removeTab(i)
        t.main = dest
        t.bookmarks.host = (dest, t)
        if not 0 <= index <= dest.tabs.count():
            index = dest.tabs.count()
        j = dest.tabs.insertTab(index, t, text)
        dest.tabs.setTabToolTip(j, tip)
        dest.tabs.setCurrentIndex(j)
        dest._update_ui()
        self._update_ui()
        if not self.tabs.count() and any(w is not self and w.isVisible() for w in _WINDOWS):
            QTimer.singleShot(0, self, self.close)       # đã kéo hết tab đi: đóng cửa sổ trống (như trình duyệt)

    def _tab_menu(self, pos: QPoint) -> None:
        bar = self.tabs.tabBar()
        i = bar.tabAt(pos)
        if i < 0:
            return
        t = self.tabs.widget(i)
        m = QMenu(self)
        m.addAction("Chuyển sang cửa sổ mới", lambda: self.detach_tab(t)).setEnabled(self.tabs.count() > 1)
        others = [w for w in _WINDOWS if w is not self and w.isVisible()]
        if others:
            sub = m.addMenu("Chuyển sang cửa sổ khác")
            for w in others:
                sub.addAction(w.windowTitle(), lambda w=w: (self.move_tab(t, w), w.bring_up()))
        m.addSeparator()
        m.addAction("Đóng tab", lambda: self.close_tab(self.tabs.indexOf(t)))
        m.exec(bar.mapToGlobal(pos))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or (e.mimeData().hasFormat(TAB_MIME) and _DRAG.get("tab") is not None):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if e.mimeData().hasFormat(TAB_MIME):     # tab kéo từ cửa sổ khác (hoặc từ chính cửa sổ này) thả vào đây
            if _DRAG.get("tab") is None:
                return
            bar = self.tabs.tabBar()
            p = bar.mapFrom(self, e.position().toPoint())
            index = bar.tabAt(p) if self.tabs.count() and bar.rect().adjusted(0, -20, 0, 20).contains(p) else -1
            if index >= 0 and p.x() > bar.tabRect(index).center().x():
                index += 1
            _DRAG["dest"], _DRAG["index"] = self, index
            e.acceptProposedAction()
            return
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())

    # ---------------------------------------------------------------- lưu / in
    def _save(self, t: DocTab, path: str | None) -> bool:
        m = t.model
        if not path:
            path = self._out_path(t, "", ".pdf", "PDF (*.pdf)")
            if not path:
                return False
        if getattr(m, "has_sig", False) and m.dirty:
            r = QMessageBox.warning(self, APP_NAME, "Tài liệu này đã có chữ ký số.\nLưu các thay đổi sẽ làm chữ ký số cũ "
                                    "mất hiệu lực.\n\nVẫn lưu?", QMessageBox.Yes | QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
        self.busy()
        try:
            m.save(path)
            m.has_sig = b"/ByteRange" in (m.base_data or b"")
        except Exception as e:
            self.done()
            folder = os.path.dirname(os.path.abspath(path))
            if isinstance(e, PermissionError) or (isinstance(e, FileNotFoundError) and os.path.isdir(folder)):
                why = ("Windows không cho app ghi vào thư mục này. Thường gặp khi thư mục Documents / Desktop / Pictures đang "
                       "được Windows Security bảo vệ (Ransomware protection → Controlled folder access), hoặc file đang mở ở "
                       "chương trình khác, hoặc là thư mục chỉ đọc.")
            elif isinstance(e, FileNotFoundError):
                why = "Thư mục này không còn tồn tại (đã bị đổi tên, chuyển đi hoặc ổ đĩa đã rút ra)."
            else:
                why = "Nếu file đang mở ở chương trình khác, hãy đóng lại rồi thử lại."
            box = QMessageBox(QMessageBox.Warning, APP_NAME, f"Không lưu được file vào:\n{path}\n\n{why}\n\nChi tiết: {e}",
                              parent=self)
            again = box.addButton("Lưu vào thư mục khác…", QMessageBox.AcceptRole)
            box.addButton("Huỷ", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is again:
                return self._save(t, None)
            return False
        self.done()
        self.msg(f"Đã lưu: {path}")
        self._update_ui()
        return True

    def save(self, t):
        self._save(t, t.model.path)

    def save_as(self, t):
        self._save(t, None)

    def _drop_picks(self, t):
        for v in (t.own_viewer, t.partner):      # ghi chú đang chọn có thể không còn sau khi hoàn tác / làm lại
            if v is not None:
                v.annot = None

    def undo(self, t):
        self._drop_picks(t)
        if t.model.undo():
            self.msg("Đã hoàn tác")

    def redo(self, t):
        self._drop_picks(t)
        if t.model.redo():
            self.msg("Đã làm lại")

    def print_doc(self, t):
        from .printing import PrintDialog, run_print
        dlg = PrintDialog(self, t.model.doc, t.model.title, t.viewer.current_page(), t.selected_pages(), self.cfg)
        if not dlg.exec():
            return
        self.cfg.save()
        n = run_print(dlg.result_printer, t.model.doc, dlg.result_opts, self, getattr(dlg, "result_devmode", None))
        if dlg.out_file:
            self.msg(f"Đã lưu bản in: {dlg.out_file}")
        else:
            self.msg(f"Đã gửi {n} tờ tới máy in {dlg.result_printer.printerName()}")

    def doc_info(self, t):
        from html import escape
        m = t.model
        doc = m.doc
        md = doc.metadata or {}
        cur = t.viewer.current_page()
        self.busy()
        try:
            info = tools.document_report(doc, m.base_data, cur)
        finally:
            self.done()
        sec = getattr(m, "security", None) or {}
        size = len(m.base_data) if m.base_data else 0
        stat = ""
        if m.path and os.path.exists(m.path):
            import time
            st = os.stat(m.path)
            stat = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(st.st_mtime))

        def yes(v):
            return "Có" if v else "Không"

        def perm(k):
            return "Cho phép" if sec.get(k, True) else "Không cho phép"

        sections = [
            ("Tập tin", [
                ("Tên file", m.title), ("Đường dẫn", m.path or "(chưa lưu)"),
                ("Dung lượng", f"{size / 1024 / 1024:.2f} MB ({size:,} byte)".replace(",", ".") if size else "–"),
                ("Sửa lần cuối trên đĩa", stat), ("Trạng thái", "Có thay đổi chưa lưu" if m.dirty else "Đã lưu"),
                ("Phiên bản PDF", info["version"]), ("Tối ưu xem trên web", yes(info["linearized"])),
                ("PDF có gắn thẻ (tagged)", yes(info["tagged"]))]),
            ("Mô tả", [
                ("Tiêu đề", md.get("title")), ("Tác giả", md.get("author")), ("Chủ đề", md.get("subject")),
                ("Từ khoá", md.get("keywords")), ("Tạo bằng", md.get("creator")),
                ("Phần mềm xuất PDF", md.get("producer")),
                ("Ngày tạo", tools.pdf_date(md.get("creationDate"))),
                ("Ngày sửa", tools.pdf_date(md.get("modDate")))]),
            ("Trang", [
                ("Số trang", doc.page_count), ("Khổ trang", info["sizes"]),
                (f"Trang đang xem ({cur + 1})", info["current"]), ("Trang bị xoay", info["rotated"]),
                ("Mục lục (bookmark)", f"{info['toc']} mục" if info["toc"] else "Không có")]),
            ("Nội dung" + info["scope"], [
                ("Lớp chữ", info["text"]), ("Số ảnh", info["images"]),
                ("Ghi chú / tô sáng", info["annots"]), ("Liên kết", info["links"]),
                ("Ô biểu mẫu", info["widgets"]), ("File đính kèm", info["embedded"]),
                ("Phông chữ", info["fonts"])]),
            ("Bảo mật", [
                ("Mật khẩu mở file", yes(m.password)), ("Mã hoá", sec.get("method") or "Không"),
                ("In", perm("print")), ("Sao chép nội dung", perm("copy")), ("Chỉnh sửa", perm("modify")),
                ("Thêm ghi chú", perm("annotate")), ("Điền biểu mẫu", perm("form")),
                ("Chữ ký số", f"Có ({info['signatures']} chữ ký)" if info["signatures"] else "Không")]),
        ]
        parts = []
        for title, rows in sections:
            body = "".join(f"<tr><td style='color:#5f6368' width='190'>{escape(str(k))}</td><td>{v if k == 'Phông chữ' else escape(str(v))}</td></tr>"
                           for k, v in rows if v not in (None, ""))
            body = body or "<tr><td style='color:#80868b'>File không ghi thông tin này</td></tr>"
            parts.append(f"<h3 style='margin-bottom:2px'>{title}</h3><table cellpadding='3' width='100%'>{body}</table>")
        d = ReportDialog(self, "Thông tin tài liệu", "".join(parts))
        d.resize(700, 640)
        d.exec()

    # ---------------------------------------------------------------- trang
    def rotate(self, t, deg: int):
        pages = t.selected_pages()
        with t.model.edit(structure=True):
            for i in pages:
                p = t.model.doc[i]
                p.set_rotation((p.rotation + deg) % 360)

    def delete_pages(self, t):
        pages = t.selected_pages()
        if len(pages) >= t.model.page_count:
            return self.error("Không thể xoá hết mọi trang của tài liệu.")
        label = f"trang {pages[0] + 1}" if len(pages) == 1 else f"{len(pages)} trang đang chọn"
        if QMessageBox.question(self, APP_NAME, f"Xoá {label}?") != QMessageBox.Yes:
            return
        with t.model.edit(structure=True):
            t.model.doc.delete_pages(pages)

    def duplicate_page(self, t):
        i = t.viewer.current_page()
        with t.model.edit(structure=True):
            t.model.doc.fullcopy_page(i, i + 1 if i + 1 < t.model.page_count else -1)

    def move_page(self, t, d: int):
        i = t.viewer.current_page()
        j = i + d
        n = t.model.page_count
        if not 0 <= j < n:
            return
        order = list(range(n))
        order[i], order[j] = order[j], order[i]
        with t.model.edit(structure=True):
            t.model.doc.select(order)
        t.viewer.goto_page(j)

    def insert_blank(self, t):
        i = t.viewer.current_page()
        r = t.model.doc[i].rect
        with t.model.edit(structure=True):
            t.model.doc.new_page(pno=i + 1 if i + 1 < t.model.page_count else -1, width=r.width, height=r.height)
        t.viewer.goto_page(i + 1)

    def insert_file(self, t):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn file cần chèn", self.cfg.get("last_dir", ""), OPEN_FILTER)
        if not p:
            return
        self.busy()
        data, _eng = tools.any_to_pdf_bytes(p)
        try:
            src, _enc = tools.open_pdf_bytes(data)
        except PermissionError:
            self.done()
            pw, ok = QInputDialog.getText(self, "File có mật khẩu", "Nhập mật khẩu:", QLineEdit.Password)
            if not ok:
                return
            src, _enc = tools.open_pdf_bytes(data, pw)
        i = t.viewer.current_page()
        with t.model.edit(structure=True):
            t.model.doc.insert_pdf(src, start_at=i + 1 if i + 1 < t.model.page_count else -1)
        n = src.page_count
        src.close()
        self.done()
        self.msg(f"Đã chèn {n} trang")

    def merge(self):
        t = self.tab()
        pre = [t.model.path] if t and t.model.path and not t.model.dirty else []
        dlg = MergeDialog(self, self.cfg, OPEN_FILTER, pre)
        try:
            if not dlg.exec():
                return
            first = dlg.list.item(0).data(Qt.UserRole)
            prog, cb = self.progress("Đang gộp file…")
            try:
                data = dlg.result_bytes(cb)
            finally:
                prog.close()
            n_files = dlg.list.count()
        finally:
            dlg.close_docs()
        self.cfg["last_dir"] = os.path.dirname(first)   # hộp thoại Lưu sẽ mở sẵn ở thư mục của file đầu tiên
        self.cfg.save()
        m = DocModel(data, None, title="File gộp.pdf")
        m.has_sig = False
        self.add_tab(m)
        self.msg(f"Đã gộp {n_files} file thành {m.page_count} trang. Xem lại rồi bấm Lưu (Ctrl+S) để ghi file.")

    def split(self, t):
        base = Path(t.model.title).stem
        dlg = SplitDialog(self, t.model.doc, base, t.viewer.current_page(), self.cfg)
        sel = t.selected_pages()
        picking = t.side.isVisible() and t.side.currentWidget() is t.thumbs and t.active is t.own_viewer
        if len(sel) > 1 and picking:     # chỉ điền sẵn khi người dùng đang chủ động chọn NHIỀU trang ở tab Trang
            # đang chọn sẵn trang ở thanh bên: điền luôn để trích các trang đó ra MỘT file (thay cho mục "Trích trang" cũ)
            dlg.r_ranges.setChecked(True)
            dlg.e_ranges.setText(tools._pages_label(sorted(sel)))
        if not dlg.exec():
            return
        plan = dlg.plan
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu các file tách",
                                             os.path.dirname(t.model.path) if t.model.path else
                                             self.cfg.get("last_dir", ""))
        if not d:
            return
        names = tools.split_filenames(plan, base)
        clash = [n for n in names if os.path.exists(os.path.join(d, n))]
        if clash and QMessageBox.question(
                self, APP_NAME, f"Trong thư mục đã có {len(clash)} file trùng tên (ví dụ {clash[0]}).\nGhi đè lên?") \
                != QMessageBox.Yes:
            return
        prog, cb = self.progress("Đang tách file…")
        try:
            outs = tools.split_write(t.model.doc, plan, d, base, cb)
        finally:
            prog.close()
        self.cfg.save()
        if QMessageBox.question(self, APP_NAME, f"Đã tách thành {len(outs)} file trong thư mục:\n{d}\n\n"
                                "Mở thư mục này?") == QMessageBox.Yes:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def page_numbers(self, t):
        o = form_dialog(self, "Đánh số trang", [
            ("fmt", "Mẫu", "choice", "{n} / {total}", [("{n} / {total}", "1 / 10"), ("{n}", "1"),
                                                       ("Trang {n}", "Trang 1"), ("Trang {n}/{total}", "Trang 1/10")]),
            ("pos", "Vị trí", "choice", "bottom-center", [("bottom-center", "Dưới, giữa"), ("bottom-right", "Dưới, phải"),
                                                          ("bottom-left", "Dưới, trái"), ("top-center", "Trên, giữa"),
                                                          ("top-right", "Trên, phải")]),
            ("size", "Cỡ chữ", "float", 10, (5, 40)), ("start", "Bắt đầu từ số", "int", 1, (0, 99999))])
        if o is None:
            return
        with t.model.edit(structure=True):
            tools.add_page_numbers(t.model.doc, o["fmt"], o["pos"], o["size"], o["start"])
            t.model.fonts_added = True

    def watermark(self, t):
        o = form_dialog(self, "Đóng dấu chìm", [
            ("text", "Nội dung", "str", "BẢN SAO"), ("size", "Cỡ chữ", "float", 60, (8, 300)),
            ("opacity", "Độ đậm (%)", "int", 18, (3, 100)), ("angle", "Góc nghiêng (độ)", "int", 45, (0, 90)),
            ("pages", "Trang áp dụng", "str", "", "Để trống = mọi trang. Ví dụ: 1-3, 5")])
        if o is None or not o["text"].strip():
            return
        pages = tools.parse_ranges(o["pages"], t.model.page_count)
        with t.model.edit(structure=True):
            tools.add_watermark(t.model.doc, o["text"], pages, o["size"], opacity=o["opacity"] / 100, angle=o["angle"])
            t.model.fonts_added = True

    def flatten(self, t):
        if QMessageBox.question(self, APP_NAME, "Gắn chết mọi ghi chú, chữ và ảnh đã thêm vào nội dung trang?\n"
                                "Sau đó không di chuyển hay xoá riêng từng cái được nữa.") != QMessageBox.Yes:
            return
        with t.model.edit(structure=True):
            t.model.doc.bake(annots=True, widgets=False)

    # ---------------------------------------------------------------- bookmark
    def side_toggle(self, t):
        t.side.setVisible(not t.side.isVisible())
        self._side_label()
        if t.side.isVisible():
            t.bookmarks.resync()        # mở lại thanh bên: bookmark phải khớp ngay với chỗ đang xem

    def _side_label(self):
        t = self.tab()
        text = "Ẩn thanh bên (trang, bookmark)" if t and t.side.isVisible() else "Hiện thanh bên (trang, bookmark)"
        self.a_side.setText(text)
        self.a_side.setToolTip(text + "  (F4)")

    def bookmark_show(self, t):
        t.side.setVisible(True)
        t.side.setCurrentWidget(t.bookmarks)
        self._side_label()

    def bookmark_add(self, t, child: bool):
        self.bookmark_show(t)
        t.bookmarks.add(child=child)
        self.msg("Đã thêm bookmark. Gõ tên rồi Enter. Bấm Lưu để ghi vào file.")

    def _bookmark_replace(self, t, toc: list, what: str):
        n = t.bookmarks.count()
        if n and QMessageBox.question(self, APP_NAME, f"Tài liệu đang có {n} bookmark. Thay toàn bộ bằng {what}?") \
                != QMessageBox.Yes:
            return
        with t.model.edit("toc"):
            t.model.doc.set_toc(toc)
        self.bookmark_show(t)
        self.msg(f"Đã tạo {len(toc)} bookmark. Bấm Lưu để ghi vào file.")

    def bookmark_auto(self, t):
        o = form_dialog(self, "Tự tạo bookmark từ các tiêu đề", [
            ("source", "Lấy tiêu đề từ", "choice", self.cfg.get("bm_source", "auto"), [
                ("auto", "Tự động (ưu tiên trang mục lục in sẵn)"),
                ("toc", "Trang mục lục in sẵn trong tài liệu"),
                ("font", "Kiểu chữ tiêu đề (chữ to hơn hoặc in đậm)")]),
            ("levels", "Số cấp tối đa", "int", int(self.cfg.get("bm_levels", 4)), (1, 8))],
            note="Bookmark được dựng nhiều cấp lồng nhau (cấp 1, 2, 3…). Tạo xong vẫn chỉnh tay được.",
            ok_text="Tạo bookmark")
        if o is None:
            return
        self.cfg["bm_source"], self.cfg["bm_levels"] = o["source"], o["levels"]
        self.busy()
        try:
            toc, how = tools.guess_headings(t.model.doc, o["levels"], o["source"])
        finally:
            self.done()
        if not toc:
            hint = {"toc": "Không tìm thấy trang mục lục in sẵn (dạng “Tiêu đề ....... số trang”) trong 40 trang đầu, "
                           "hoặc không dò được trang đích.\nThử chọn “Kiểu chữ tiêu đề”.",
                    "font": "Không nhận ra tiêu đề nào theo kiểu chữ (tài liệu cần có lớp chữ; tiêu đề phải to hơn "
                            "hoặc đậm hơn chữ nội dung)."}.get(o["source"],
                   "Không nhận ra tiêu đề nào (tài liệu cần có lớp chữ; bản scan phải OCR trước).")
            return self.info(hint + "\nBro có thể thêm tay bằng Ctrl+B.")
        depth = max(x[0] for x in toc)
        self._bookmark_replace(t, toc, f"{len(toc)} bookmark ({depth} cấp) lấy từ {how}")

    def bookmark_pages(self, t):
        toc = [[1, f"Trang {i + 1}", i + 1] for i in range(t.model.page_count)]
        self._bookmark_replace(t, toc, "bookmark cho từng trang")

    def bookmark_clear(self, t):
        n = t.bookmarks.count()
        if not n:
            return self.info("Tài liệu chưa có bookmark nào.")
        if QMessageBox.question(self, APP_NAME, f"Xoá cả {n} bookmark của tài liệu?") == QMessageBox.Yes:
            t.bookmarks.clear_all()

    # ---------------------------------------------------------------- chuyển đổi
    def to_word(self, t):
        o = form_dialog(self, "PDF → Word", [
            ("mode", "Cách chuyển", "choice", "text", [           # mặc định khuyến nghị: chữ thường như Word soạn tay
                ("text", "Chữ thường như file Word soạn tay (hợp đồng, công văn, bản scan đã OCR): gõ thêm chữ tự "
                         "xuống dòng; chữ viết tay, chữ ký, con dấu giữ thành hình"),
                ("exact", "Giữ đúng 100% bố cục (tờ rơi, hồ sơ, giấy tờ): mỗi dòng là một khung chữ đặt cố định, "
                          "hình và nền thành ảnh nền"),
                ("flow", "Văn bản liền mạch (sách, báo cáo dài): dễ sửa và thêm bớt chữ, bố cục có thể lệch")]),
            ("dpi", "Độ nét hình / ảnh nền (DPI)", "int", 300, (100, 1200))],
            ok_text="Chọn nơi lưu…")
        if o is None:
            return
        from . import docx_exact
        if o["mode"] in ("exact", "text") and o["dpi"] > docx_exact.HEAVY_DPI:
            n = t.model.page_count
            r = t.model.doc[0].rect
            mp = (o["dpi"] / 72) ** 2 * r.width * r.height / 1e6
            if QMessageBox.question(
                    self, APP_NAME,
                    f"Độ nét {o['dpi']} DPI: ảnh nền mỗi trang khoảng {mp:.0f} triệu điểm ảnh ({n} trang).\n\n"
                    "File Word sẽ nặng, chuyển lâu hơn và Word có thể mở chậm hoặc báo thiếu bộ nhớ (nhất là file nhiều "
                    "trang). Thường 200–300 DPI là đủ nét để in.\n\nVẫn chuyển với độ nét này?") != QMessageBox.Yes:
                return
        self.cfg["word_mode"] = o["mode"]
        out = self._out_path(t, "", ".docx", "Word (*.docx)")
        if not out:
            return
        if o["mode"] == "text":
            from . import docx_text
            prog, cb = self.progress("Đang chuyển sang Word (chữ thường)…")
            try:
                docx_text.convert(t.model.doc, out, o["dpi"], cb)
                self._stamp(out)
            finally:
                prog.close()
            self.msg(f"Đã xuất: {out}")
            self.info(f"Đã chuyển sang Word:\n{out}\n\nChữ nằm trong các đoạn văn bình thường, gõ thêm hay xoá bớt thì "
                      "tự xuống dòng như file Word soạn tay. Chữ viết tay, chữ ký, con dấu, nét bút giữ thành hình nhỏ "
                      "gắn theo dòng chữ. Bố cục gần giống bản gốc; cần giống tuyệt đối thì chọn “Giữ đúng 100% bố cục”.")
            return
        if o["mode"] == "exact":
            from . import docx_exact
            prog, cb = self.progress("Đang chuyển sang Word (giữ đúng bố cục)…")
            try:
                docx_exact.convert(t.model.doc, out, o["dpi"], cb)
                self._stamp(out)
            finally:
                prog.close()
            self.msg(f"Đã xuất: {out}")
            self.info(f"Đã chuyển sang Word, giữ đúng bố cục:\n{out}\n\nMỗi dòng chữ là một khung chữ đặt đúng chỗ, "
                      "sửa trực tiếp được; hình, nét vẽ và màu nền nằm trong ảnh nền của trang. Phông chữ máy không có "
                      "được đổi sang phông gần giống và kéo giãn cho đúng bề rộng dòng.")
            return
        self.msg("Đang chuyển sang Word, tài liệu dài có thể mất vài phút…", 0)
        self.busy()
        tmp = self._temp_pdf(t)
        try:
            tools.pdf_to_docx(tmp, out)
            self._stamp(out)
        finally:
            os.unlink(tmp)
            self.done()
        self.msg(f"Đã xuất: {out}")
        self.info(f"Đã chuyển sang Word:\n{out}\n\nLưu ý: cách chuyển văn bản liền mạch có thể làm lệch bố cục phức tạp; "
                  "cần giữ nguyên bố cục thì chọn “Giữ đúng 100% bố cục”. Bản scan cần chạy OCR trước."
                  + ("\n\nTrang của file này lớn hơn khổ tối đa Word hỗ trợ (56 cm) nên đã bị thu về 56 cm; "
                     "nên dùng “Giữ đúng 100% bố cục” để Word tự thu nhỏ cả trang cho vừa."
                     if any(max(p.rect.width, p.rect.height) > 1584 for p in t.model.doc) else ""))

    @staticmethod
    def _stamp(out: str) -> None:
        """Thông tin file Word / Excel đã xuất: tác giả là người dùng app, chương trình là app (bỏ "python-docx"...)."""
        try:
            tools.office_props(out, AUTHOR, APP_NAME)
        except Exception:
            pass               # không ghi được thông tin thì file vẫn dùng được như thường

    def to_excel(self, t):
        out = self._out_path(t, "", ".xlsx", "Excel (*.xlsx)")
        if not out:
            return
        self.busy()
        try:
            n = tools.pdf_to_xlsx(t.model.doc, out)
            self._stamp(out)
        finally:
            self.done()
        self.info(f"Đã xuất: {out}\n" + (f"Tìm thấy {n} bảng." if n else
                                         "Không nhận ra bảng nào, nội dung được ghi theo từng dòng chữ."))

    def to_images(self, t):
        o = form_dialog(self, "PDF → Ảnh", [
            ("fmt", "Định dạng", "choice", "png", [("png", "PNG (nét, file lớn)"), ("jpg", "JPG (file nhỏ)")]),
            ("dpi", "Độ phân giải (DPI)", "int", 150, (50, 600)),
            ("pages", "Trang", "str", "", "Để trống = mọi trang. Ví dụ: 1-3, 5")], ok_text="Chọn thư mục lưu…")
        if o is None:
            return
        pages = tools.parse_ranges(o["pages"], t.model.page_count)
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu ảnh",
                                             os.path.dirname(t.model.path) if t.model.path else "")
        if not d:
            return
        prog, cb = self.progress("Đang xuất ảnh…")
        try:
            outs = tools.pdf_to_images(t.model.doc, d, Path(t.model.title).stem, o["fmt"], o["dpi"], pages, cb)
        finally:
            prog.close()
        self.info(f"Đã xuất {len(outs)} ảnh vào:\n{d}")

    def translate_doc(self, t):
        from . import translate as T
        from .dialogs import TranslateDialog
        m = t.model
        dlg = TranslateDialog(self, self.cfg, m.page_count, t.viewer.current_page())
        if not dlg.exec():
            return
        self.cfg.save()
        o = dlg.options()
        pages = tools.parse_ranges(o["pages"], m.page_count)
        from . import tm
        from .dialogs import data_dir
        mem = tm.memory(data_dir())
        code = T.lang_name(o["target"])[0]
        from . import ocr
        kind = o.get("images", "off")
        img_note = ""
        if kind == "auto":         # chữ trong hình: mặc định dùng cùng nơi với bộ máy dịch, không tự ý gửi ảnh đi chỗ khác
            kind = "gemini" if o["engine"] == "gemini" and self.cfg.get("gemini_key") else \
                "rapid" if ocr.rapid_available() else "tesseract" if tools.tess_languages() else "off"
            if kind == "off":
                img_note = ("Chữ nằm trong hình ảnh chưa được dịch vì máy chưa có bộ máy nhận dạng chữ nào (dùng Gemini, "
                            "hoặc cài RapidOCR trong hộp Nhận dạng chữ).")
        elif kind == "rapid" and not ocr.rapid_available():
            return self.error("RapidOCR chưa được cài. Mở Chuyển đổi → Nhận dạng chữ (OCR), chọn RapidOCR và bấm nút cài, "
                              "hoặc chọn bộ máy khác cho chữ trong hình ảnh.")
        elif kind == "tesseract" and not tools.tess_languages():
            return self._tesseract_help()
        ocr_engine = None
        data = m.doc.tobytes()
        work = pymupdf.open(stream=data, filetype="pdf")   # làm trên bản sao, file gốc không bị đụng tới
        if kind == "off":
            self.busy()
            try:
                job = T.collect(work, pages, with_toc=o["toc"])
            finally:
                self.done()
        else:
            prog = QProgressDialog("Đang đọc chữ trong các hình ảnh…", "Dừng", 0, len(pages), self)
            prog.setWindowTitle(APP_NAME)
            prog.setWindowModality(Qt.WindowModal)
            prog.setMinimumDuration(0)
            prog.setAutoClose(False)
            prog.setAutoReset(False)
            prog.setValue(0)
            stop = {"on": False}

            def cancel():
                stop["on"] = True
                if ocr_engine is not None:
                    ocr_engine.cancel = True
            prog.canceled.connect(cancel)

            def on_page(a, b):
                if stop["on"]:
                    raise T.Cancelled()
                prog.setValue(a)
                prog.setLabelText(f"Đang đọc chữ trong các hình ảnh… trang {a}/{b}")
                QApplication.processEvents()
            try:
                opts = {"model_dir": "", "lang": "latin"}
                if kind == "gemini":
                    ocr_engine = T.make_engine("gemini", self.cfg)
                    opts["gemini"] = ocr_engine
                elif kind == "tesseract":
                    langs = tools.tess_languages()
                    src = (o.get("source") or "").lower()
                    want = ocr.SOURCE_TESS.get(src) or ocr.SOURCE_TESS.get(src.split("-")[0]) or "vie+eng"
                    if not set(want.split("+")) <= set(langs):
                        want = "vie+eng" if "vie" in langs and "eng" in langs else langs[0]
                    opts["lang"] = want
                else:
                    src = (o.get("source") or "").lower()
                    opts["lang"] = ocr.SOURCE_RAPID.get(src) or ocr.SOURCE_RAPID.get(src.split("-")[0]) or \
                        ("latin" if src in ("", "vi", "fr", "de", "es", "pt", "it") else "multi")
                reader = ocr.make_reader(kind, opts, self.offload, lambda s_: prog.setLabelText(s_), min_score=0.6)
                job = T.collect(work, pages, with_toc=o["toc"], image_reader=reader, progress=on_page,
                                store=mem if o.get("tm", True) else None)
            except T.Cancelled:
                work.close()
                prog.close()
                return self.msg("Đã dừng dịch.")
            except (ocr.OcrError, T.TranslateError) as e:
                prog.close()
                if QMessageBox.question(self, APP_NAME, "Không đọc được chữ trong hình ảnh:\n\n" + str(e)[:600]
                                        + "\n\nVẫn dịch phần chữ thường (bỏ qua chữ trong hình)?") != QMessageBox.Yes:
                    work.close()
                    return
                img_note = "Chữ nằm trong hình ảnh chưa được dịch (bộ máy nhận dạng chữ báo lỗi)."
                if ocr_engine is not None:
                    ocr_engine.cancel = False
                job = T.collect(work, pages, with_toc=o["toc"])
            finally:
                prog.canceled.disconnect(cancel)     # đóng hộp tiến độ cũng phát tín hiệu "Dừng": không để nó huỷ bước dịch
                prog.close()
            if ocr_engine is not None:
                ocr_engine.cancel = False
        job["img_note"] = img_note
        if kind == "gemini":
            try:        # lưu câu trả lời gần nhất của Gemini khi đọc hình, để tra lại nếu đọc thiếu
                with open(os.path.join(data_dir(), "ocr_gemini_gan_nhat.txt"), "w", encoding="utf-8") as f:
                    f.write(ocr.last_raw.get("text", ""))
            except Exception:
                pass
        if not job["texts"] and kind != "off":
            work.close()
            rot = any(m.doc[i].rotation for i in pages)
            return self.info(f"Không có chữ nào để dịch: đã đọc {job['img_seen']} hình/trang ảnh bằng bộ máy nhận dạng, "
                             f"nhận được {job['img_lines']} dòng chữ."
                             + ("\n\nTrang đang bị xoay: hãy xoay trang về đúng chiều (menu Trang) rồi dịch lại."
                                if rot and not job["img_seen"] else "")
                             + ("\n\nBộ máy nhận dạng không trả về dòng nào. Thử lại, hoặc đổi ô “Đọc chữ trong hình” sang "
                                "bộ máy khác." if job["img_seen"] and not job["img_lines"] else ""))
        if not job["texts"]:
            work.close()
            return self.info("Không tìm thấy chữ nào để dịch trong các trang đã chọn.\n"
                             "Nếu đây là bản scan hoặc ảnh chụp (chữ nằm trong ảnh), hãy tích ô "
                             "“Dịch cả chữ nằm trong hình ảnh” trong hộp dịch rồi dịch lại.")
        o["context"] = job["context"]
        texts = job["texts"]
        result: list = [None] * len(texts)
        if o.get("tm", True):                      # câu đã dịch lần trước: lấy lại ngay từ bộ nhớ dịch
            try:
                result = mem.lookup(code, texts)
            except Exception:
                pass
        miss = [k for k, r in enumerate(result) if r is None]
        from_mem = len(texts) - len(miss)
        engine = None
        if miss:
            try:
                engine = ocr_engine if o["engine"] == "gemini" and ocr_engine is not None else \
                    T.make_engine(o["engine"], self.cfg)
            except Exception:
                work.close()
                raise
            ocr_name = {"gemini": "Gemini", "rapid": "RapidOCR", "tesseract": "Tesseract"}.get(kind, "")
            head = f"Đã đọc xong chữ trong hình bằng {ocr_name}.\n" if ocr_name else ""
            if not self._run_engine(engine, [texts[k] for k in miss], o, from_mem, result, miss, head):
                work.close()
                return
            try:
                mem.store(code, [(texts[k], result[k]) for k in miss])
            except Exception:
                pass
        self._finish_translation(t, m, work, job, result, o, engine, code, from_mem, len(miss))

    def _run_engine(self, engine, texts, o, from_mem, result, miss, head="") -> bool:
        prog = QProgressDialog(f"{head}Đang dịch bằng {engine.name}…", "Dừng", 0, 100, self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        prog.setValue(0)
        worker = TranslateWorker(engine, texts, o)
        extra = f" (đã lấy sẵn {from_mem} đoạn từ bộ nhớ dịch)" if from_mem else ""

        def on_progress(a, b, note):
            if note:
                prog.setLabelText(f"{head}Bước dịch bằng {engine.name}: {note}")
            elif b > 0:
                prog.setMaximum(b)
                prog.setValue(a)
                prog.setLabelText(f"{head}Đang dịch bằng {engine.name}… {a}/{b} đoạn{extra}")
        worker.progress.connect(on_progress)
        prog.canceled.connect(lambda: setattr(engine, "cancel", True))
        loop = QEventLoop()
        worker.finished.connect(loop.quit)
        worker.start()
        loop.exec()
        prog.close()
        if worker.cancelled:
            self.msg("Đã dừng dịch.")
            return False
        if worker.error or worker.result is None:
            self.error("Không dịch được.\n\n" + (worker.error or "Bộ máy dịch không trả kết quả."))
            return False
        for k, r in zip(miss, worker.result):
            result[k] = r
        return True

    def _finish_translation(self, t, m, work, job, result, o, engine, code, from_mem, n_new):
        from . import translate as T
        src_bytes = None
        prog2, cb = self.progress("Đang ghép bản dịch vào trang…")
        try:
            src_bytes = m.doc.tobytes()
            stats = T.apply(work, job, result, cb)
            out = work.tobytes(garbage=3, deflate=True)
        finally:
            prog2.close()
            work.close()
        if engine is not None and o["engine"] == "gemini" and getattr(engine, "model", "") and not self.cfg.get("gemini_model"):
            self.cfg["gemini_prefer"] = engine.model     # lần sau dùng luôn model đã chạy được, khỏi dò lại
            self.cfg.save()
        nm = DocModel(out, None, title=f"{Path(m.title).stem}_{code}.pdf")
        nm.has_sig = False
        self.cfg["last_dir"] = os.path.dirname(m.path) if m.path else self.cfg.get("last_dir", "")
        nt = self.add_tab(nm)
        src_tab = t if t.active is t.own_viewer else t.partner_tab   # tab chứa tài liệu vừa được dịch
        nt.source_tab = src_tab
        # giữ lại bản gốc + từng cặp câu để rà soát/sửa câu dịch theo trang (Chuyển đổi → Rà soát câu dịch)
        nt.tr_state = {"src": src_bytes, "target": code, "n": m.page_count,
                 "pages": {i: [(u["text"], result[start + k] or u["text"]) for k, u in enumerate(units)]
                           for i, units, start in job["pages"]},
                 "units": {i: units for i, units, start in job["pages"]}}
        used = sorted(getattr(engine, "used", []) or [])
        how = (f"bằng {engine.name}" + (f" (model {', '.join(used)})" if used else "")) if engine is not None \
            else "hoàn toàn từ bộ nhớ dịch, không gọi máy dịch"
        lines = [f"Đã dịch {stats['replaced']} / {stats['units']} đoạn chữ {how}.",
                 "Bản dịch đang mở ở tab mới và chưa được lưu: xem lại rồi bấm Lưu (Ctrl+S)."]
        if from_mem and engine is not None:
            lines.insert(1, f"{from_mem} đoạn lấy lại từ bộ nhớ dịch, {n_new} đoạn mới gọi máy dịch.")
        lines.insert(2 if from_mem and engine is not None else 1,
                     "Muốn sửa câu dịch cho chuẩn: Chuyển đổi → Rà soát / sửa câu dịch của trang này (Ctrl+Alt+R).")
        if job.get("img_units"):
            lines.append(f"Trong đó có {job['img_units']} dòng chữ nằm trong hình ảnh (đã nhận dạng rồi dịch đè lên hình). "
                         "Chữ quá mờ hoặc quá nhỏ thì được giữ nguyên.")
        if job.get("img_note"):
            lines.append(job["img_note"])
        if stats["no_text"]:
            lines.append(f"{len(stats['no_text'])} trang là ảnh/bản scan nên chưa được dịch (muốn dịch, hãy tích ô "
                         "“Dịch cả chữ nằm trong hình ảnh” trong hộp dịch): trang "
                         + ", ".join(str(p + 1) for p in stats["no_text"][:15]) + ("…" if len(stats["no_text"]) > 15 else ""))
        if stats["skipped_rot"]:
            lines.append(f"{stats['skipped_rot']} dòng chữ xoay nghiêng được giữ nguyên, chưa dịch.")
        if getattr(m, "has_sig", False):
            lines.append("File gốc có chữ ký số; bản dịch là file mới nên không còn chữ ký đó.")
        lines.append("Máy dịch có thể sai thuật ngữ hoặc ngữ cảnh: với hợp đồng và văn bản pháp lý nên có người rà lại.")
        box = QMessageBox(QMessageBox.Information, APP_NAME, "\n\n".join(lines), parent=self)
        b_cmp = box.addButton("So sánh song song gốc – dịch", QMessageBox.AcceptRole)
        box.addButton("Đóng", QMessageBox.RejectRole)
        box.setDefaultButton(b_cmp)
        box.exec()
        if box.clickedButton() is b_cmp:
            self.start_compare(nt, src_tab)

    def _review_tab(self, t) -> DocTab | None:
        """Tab bản dịch dùng được bảng rà soát: chính tab này, hoặc tab bản dịch tạo ra từ tab này (lấy cái mới nhất)."""
        if t is None:
            return None
        if t.tr_state:
            return t
        for x in reversed(self.doc_tabs()):
            if x.source_tab is t and x.tr_state:
                return x
        return None

    def review_translation(self, t):
        """Bảng câu gốc – câu dịch của trang đang xem; sửa xong thì dựng lại trang từ bản gốc và lưu vào bộ nhớ dịch."""
        from . import tm
        from . import translate as T
        from .dialogs import ReviewDialog, data_dir
        target = self._review_tab(t)
        if target is not None and target is not t:      # đang đứng ở bản gốc: chuyển sang tab bản dịch, đúng trang đang xem
            page = t.viewer.current_page()
            self.tabs.setCurrentWidget(target)
            target.goto_both(page)
            t = target
        if t.partner is not None:
            t.set_active(t.own_viewer)
        st = getattr(t, "tr_state", None)
        m = t.own_model
        if not st:
            return self.info("Bảng rà soát chỉ dùng được trên tab bản dịch vừa tạo trong phiên này.\n\n"
                             "Với bản dịch đã lưu từ trước: mở lại file GỐC rồi chạy Dịch tài liệu. Các câu đã dịch được lấy "
                             "ngay từ bộ nhớ dịch (không phải chờ), sau đó dùng bảng rà soát trên tab bản dịch mới.")
        if m.page_count != st["n"]:
            return self.info("Bản dịch đã bị thêm/xoá/đổi thứ tự trang nên không còn khớp với bản gốc để dựng lại trang.")
        i = t.own_viewer.current_page()
        pairs = st["pages"].get(i)
        if not pairs:
            return self.info(f"Trang {i + 1} không có đoạn chữ nào đã dịch.")
        dlg = ReviewDialog(self, i + 1, pairs)
        if not dlg.exec():
            return
        rows = dlg.changed_rows()
        if not rows:
            return self.msg("Không có câu nào thay đổi.")
        new = dlg.result_texts()
        src = pymupdf.open(stream=st["src"], filetype="pdf")
        try:
            units = st["units"].get(i) or []      # dùng lại đúng các đoạn của lần dịch (kể cả chữ đã đọc trong hình ảnh)
            if [u["text"] for u in units] != [s for s, _d in pairs]:
                return self.error("Không dựng lại được trang này từ bản gốc.")
            T.apply_page(src[i], units, new)
            tools.finalize_fonts(src)
            with m.edit(structure=True):
                toc = m.doc.get_toc(simple=False)
                m.doc.insert_pdf(src, from_page=i, to_page=i, start_at=i)
                m.doc.delete_page(i + 1)
                if toc:
                    m.doc.set_toc([[lv, title, pg, {a: b for a, b in (dest or {}).items() if a != "xref"}]
                                   for lv, title, pg, dest in toc])
        finally:
            src.close()
        st["pages"][i] = [(s, new[k]) for k, (s, _d) in enumerate(pairs)]
        if dlg.save_tm.isChecked():
            try:
                tm.memory(data_dir()).store(st["target"], [(pairs[r][0], new[r]) for r in rows], origin="manual")
            except Exception:
                pass
        t.own_viewer.goto_page(i)
        self.msg(f"Đã sửa {len(rows)} câu ở trang {i + 1}" + (" và lưu vào bộ nhớ dịch." if dlg.save_tm.isChecked() else "."))

    def export_images(self, t):
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu hình ảnh",
                                             os.path.dirname(t.model.path) if t.model.path else "")
        if not d:
            return
        prog, cb = self.progress("Đang xuất hình ảnh…")
        try:
            n = tools.export_all_images(t.model.doc, d, Path(t.model.title).stem, progress=cb)
        finally:
            prog.close()
        self.info(f"Đã xuất {n} hình ảnh vào:\n{d}" if n else "Tài liệu không có hình ảnh nào để xuất.")

    def to_text(self, t):
        out = self._out_path(t, "", ".txt", "Văn bản (*.txt)")
        if out:
            tools.pdf_to_text(t.model.doc, out)
            self.msg(f"Đã xuất: {out}")

    def to_html(self, t):
        out = self._out_path(t, "", ".html", "HTML (*.html)")
        if out:
            tools.pdf_to_html(t.model.doc, out)
            self.msg(f"Đã xuất: {out}")

    def offload(self, fn):
        """Chạy fn ở luồng phụ (chờ mạng / tính toán nặng) trong khi cửa sổ vẫn phản hồi; trả kết quả hoặc ném lại lỗi.
        fn không được đụng tới PyMuPDF (thư viện này chỉ an toàn ở luồng chính)."""
        box = {}

        class Job(QThread):
            def run(self):
                try:
                    box["res"] = fn()
                except BaseException as e:      # kể cả Cancelled
                    box["err"] = e
        job = Job()
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        job.start()
        loop.exec()
        job.wait()
        if "err" in box:
            raise box["err"]
        return box.get("res")

    def _tesseract_help(self):
        win = sys.platform.startswith("win")
        steps = ("1. Tải bộ cài “tesseract-ocr-w64-setup” (bản của UB Mannheim, miễn phí).\n"
                 "2. Khi cài, ở bước chọn thành phần mở mục “Additional language data” và tick “Vietnamese”.\n"
                 "3. Giữ nguyên thư mục cài mặc định (C:\\Program Files\\Tesseract-OCR).\n"
                 "4. Đóng PDF Editor Lite rồi mở lại.") if win else \
                ("Linux Mint: sudo apt install tesseract-ocr tesseract-ocr-vie\n"
                 "macOS: brew install tesseract tesseract-lang\nSau đó mở lại PDF Editor Lite.")
        self.error("Bộ máy Tesseract chưa được cài trên máy này.\n\n"
                   "OCR chỉ cần cho bản scan hoặc ảnh chụp (trang không chọn được chữ). "
                   "File đã chọn và tìm kiếm được chữ thì không cần OCR.\n\nCách cài:\n" + steps
                   + "\n\nHoặc chọn bộ máy RapidOCR / Gemini trong hộp Nhận dạng chữ.")

    def install_rapidocr(self) -> bool:
        """Cài RapidOCR vào đúng môi trường Python của app (làm một lần, cần mạng)."""
        import importlib
        import subprocess
        from . import ocr
        if tools.FROZEN:
            self.info("Bản cài đặt này chưa có thành phần RapidOCR.\n\nChạy lại bộ cài PDF Editor Lite, ở bước chọn thành phần "
                      "hãy tích “OCR trên máy cho ảnh chụp / scan xấu (RapidOCR)”.")
            return False
        cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "rapidocr", "onnxruntime"]
        box = {"rc": None, "out": ""}

        class Job(QThread):
            def run(self):
                try:
                    flags = 0x08000000 if sys.platform.startswith("win") else 0      # không bật cửa sổ đen
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, creationflags=flags)
                    box["rc"], box["out"] = r.returncode, (r.stdout or "")[-600:] + (r.stderr or "")[-900:]
                except Exception as e:
                    box["rc"], box["out"] = 1, str(e)
        job = Job()
        prog = QProgressDialog("Đang tải và cài RapidOCR (khoảng 100 MB), vui lòng chờ…", None, 0, 0, self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.show()
        loop = QEventLoop()
        job.finished.connect(loop.quit)
        job.start()
        loop.exec()
        prog.close()
        importlib.invalidate_caches()
        if box["rc"] == 0 and ocr.rapid_available():
            self.info("Đã cài xong RapidOCR.")
            return True
        self.error("Chưa cài được RapidOCR. Kiểm tra mạng rồi thử lại.\n\n" + box["out"][-900:])
        return False

    def _toggle_auto_ocr(self, *_):
        from . import viewer as _v
        on = self.a_auto_ocr.isChecked()
        _v.AUTO_OCR["on"] = on
        self.cfg["auto_ocr"] = on
        self.cfg.save()
        self.msg("Đã bật tự nhận dạng chữ khi kéo chọn / tìm trên trang scan." if on else
                 "Đã tắt tự nhận dạng chữ. Trang scan cần chạy Chuyển đổi → Nhận dạng chữ (OCR) mới chọn được chữ.")

    def ocr(self, t):
        from . import ocr
        from . import translate as T
        from .dialogs import OcrDialog, data_dir
        m = t.model
        doc = m.doc
        dlg = OcrDialog(self, self.cfg, tools.tess_languages(), ocr.rapid_available(), self.install_rapidocr)
        if not dlg.exec():
            return
        self.cfg.save()
        o = dlg.options()
        if o["engine"] == "tesseract" and o.get("lang"):
            from . import viewer as _v
            _v.AUTO_OCR["lang"] = o["lang"]          # tự nhận dạng chữ khi chọn/tìm dùng cùng ngôn ngữ
        if o["engine"] == "tesseract" and not tools.tess_languages():
            return self._tesseract_help()
        if o["engine"] != "gemini" and o["dpi"] > 600:
            if QMessageBox.question(
                    self, APP_NAME,
                    f"Quét ở {o['dpi']} DPI: mỗi trang A4 khoảng {(o['dpi'] / 72) ** 2 * 595 * 842 / 1e6:.0f} triệu điểm ảnh, "
                    "nhận dạng chậm hơn nhiều và tốn bộ nhớ.\n\n"
                    "Lưu ý: DPI cao KHÔNG làm đọc đúng hơn. Tesseract đọc tốt nhất ở 300–400 DPI; quét quá cao chữ bị "
                    "phóng to quá cỡ, tiếng Việt hay mất dấu hơn (thử trên một bản scan: 300 DPI đọc đúng "
                    "“CỘNG HÒA”, 1200 DPI ra “CONG HOA”). DPI cao chỉ nên dùng cho chữ rất nhỏ (chú thích, "
                    "chữ in li ti).\n\nVẫn chạy với độ phân giải này?") != QMessageBox.Yes:
                return
        sample = range(min(doc.page_count, 30))
        with_text = sum(1 for i in sample if ocr.has_text(doc[i]))
        if o["only_scans"] and sample and with_text == doc.page_count:
            return self.info("Mọi trang của tài liệu này đã có sẵn lớp chữ (chọn và tìm kiếm được), không cần OCR.\n"
                             "Nếu vẫn muốn nhận dạng lại, bỏ tích “Chỉ nhận dạng các trang chưa có chữ”.")
        if not o["only_scans"] and sample and with_text >= len(sample) * 0.8:
            if QMessageBox.question(self, APP_NAME, "Tài liệu này đã có sẵn lớp chữ (chọn và tìm kiếm được), không cần OCR.\n"
                                    "Nếu vẫn chạy, chữ nhận dạng sẽ chồng thêm lên (hoặc trang bị đổi thành ảnh với "
                                    "Tesseract).\n\nVẫn chạy OCR?") != QMessageBox.Yes:
                return
        engine = None
        o["model_dir"] = os.path.join(data_dir(), "ocr_models")
        if o["engine"] == "gemini":
            engine = T.make_engine("gemini", self.cfg)
            o["gemini"] = engine
        data = doc.tobytes()
        names = {"tesseract": "Tesseract", "rapid": "RapidOCR", "gemini": "Gemini"}
        prog = QProgressDialog(f"Đang nhận dạng chữ bằng {names[o['engine']]}…", "Dừng", 0, doc.page_count, self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        prog.setValue(0)
        box = {"stop": False, "res": None, "err": "", "cancelled": False}

        def on_progress(a, b):
            prog.setMaximum(b)
            prog.setValue(a)
            prog.setLabelText(f"Đang nhận dạng chữ bằng {names[o['engine']]}… trang {a}/{b}")
            QApplication.processEvents()

        def stop():
            box["stop"] = True
            if engine is not None:
                engine.cancel = True
        prog.canceled.connect(stop)
        try:
            box["res"] = ocr.run(data, o["engine"], o, progress=on_progress, note=lambda s_: prog.setLabelText(s_),
                                 cancel=lambda: box["stop"], offload=self.offload)
        except T.Cancelled:
            box["cancelled"] = True
        except (ocr.OcrError, T.TranslateError, tools.PdfError) as e:
            box["err"] = str(e)
        finally:
            prog.close()
        if box["cancelled"]:
            return self.msg("Đã dừng nhận dạng chữ.")
        if box["err"] or box["res"] is None:
            return self.error("Không nhận dạng được.\n\n" + (box["err"] or "Bộ máy OCR không trả kết quả."))
        out, st = box["res"]
        fixed_note = ""
        if o.get("fix_reread") or o.get("fix_review") or o.get("fix_gemini"):
            fdoc = pymupdf.open(stream=out, filetype="pdf")
            try:
                pages = [i for i in range(fdoc.page_count) if tools.is_ocr_page(fdoc[i])]
                lang = o.get("lang") if o["engine"] == "tesseract" else "vie+eng"
                n_fix = self._ocr_fix(fdoc, pages, o, lang or "vie+eng")
                if n_fix:
                    out = fdoc.tobytes(garbage=3, deflate=True)
                    fixed_note = f"Đã soát và sửa {n_fix} chữ nhận dạng sai."
            finally:
                fdoc.close()
        if t.partner is not None and t.model is not m:
            t.set_active(t.own_viewer)
        m.replace_document(out)
        count = f" ({st['lines']} dòng chữ)" if o["engine"] != "tesseract" else ""
        lines = [f"Đã nhận dạng {st['pages']} trang bằng {names[o['engine']]}{count}. Giờ có thể tìm kiếm, chọn và sao chép "
                 "chữ; bấm Lưu để ghi file."]
        if o["engine"] == "gemini":
            try:        # lưu câu trả lời gần nhất của Gemini để tra lại khi nhận dạng thiếu dòng
                with open(os.path.join(data_dir(), "ocr_gemini_gan_nhat.txt"), "w", encoding="utf-8") as f:
                    f.write(ocr.last_raw.get("text", ""))
            except Exception:
                pass
        if st.get("read", 0) > st["lines"]:
            lines.append(f"{st['read'] - st['lines']} dòng đọc được nhưng không đặt được vào trang.")
        if st["skipped"]:
            lines.append(f"{st['skipped']} trang đã có sẵn chữ nên được giữ nguyên.")
        if st["empty"]:
            lines.append("Không đọc được chữ nào ở trang: " + ", ".join(str(i + 1) for i in st["empty"][:20])
                         + ("…" if len(st["empty"]) > 20 else "") + " (trang trắng hoặc toàn hình).")
        if o["engine"] == "gemini":
            lines.append("Gemini có thể đoán sai chữ nhìn không rõ: nên rà lại con số, tên riêng quan trọng.")
        if fixed_note:
            lines.append(fixed_note)
        self.info("\n\n".join(lines))

    def _ocr_fix(self, fdoc, pages: list, o: dict, lang: str) -> int:
        """Soát lỗi chữ OCR trên fdoc (các trang pages): tự đọc lại, Gemini, hộp soát lỗi. Trả về số chữ đã sửa."""
        from . import ocrfix as F
        from . import translate as T
        from .dialogs import OcrReviewDialog
        if not pages:
            return 0
        reread = bool(o.get("fix_reread")) and bool(tools.tess_languages())
        prog = QProgressDialog("Đang soát lỗi chữ nhận dạng…", "Dừng", 0, len(pages), self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        stop = {"v": False}
        prog.canceled.connect(lambda: stop.__setitem__("v", True))

        def on_prog(a, b, what="Đang soát lỗi chữ nhận dạng"):
            prog.setMaximum(b)
            prog.setValue(a)
            prog.setLabelText(f"{what}… trang {a}/{b}")
            QApplication.processEvents()
        memory = dict(self.cfg.get("ocr_fixes") or {})
        try:
            words = F.analyse(fdoc, pages, lang, memory, reread=reread, progress=on_prog, cancel=lambda: stop["v"])
            if o.get("fix_gemini") and not stop["v"]:
                try:
                    eng = T.make_engine("gemini", self.cfg)
                    allw = [w for p in pages for w in F.page_words(fdoc, p)]
                    # giữ các chữ đã phân tích (đã có gợi ý / tự sửa) để Gemini sửa tiếp trên đó
                    known = {(w.page, round(w.rect.x0), round(w.rect.y0)): w for w in words}
                    allw = [known.get((w.page, round(w.rect.x0), round(w.rect.y0)), w) for w in allw]
                    F.gemini_fix(eng, fdoc, pages, allw, note=lambda s: prog.setLabelText(s), offload=self.offload,
                                 progress=lambda a, b: on_prog(a, b, "Gemini đang sửa chính tả"),
                                 cancel=lambda: stop["v"])
                    ids = {id(w) for w in words}
                    words += [w for w in allw if w.fix is not None and id(w) not in ids]
                except Exception as e:
                    prog.close()
                    self.error("Gemini không sửa được chính tả:\n" + str(e)[:400])
        finally:
            prog.close()
        if not words:
            return 0
        if o.get("fix_review"):
            dlg = OcrReviewDialog(self, fdoc, words)
            if not dlg.exec():
                return 0
            words, learned = dlg.result_words()
            if learned:
                memory.update(learned)
                self.cfg["ocr_fixes"] = memory
                self.cfg.save()
        return F.apply_fixes(fdoc, words)

    def ocr_fix_doc(self, t):
        """Chuyển đổi → Soát lỗi chữ OCR…: soát lỗi lớp chữ OCR của tài liệu đang mở."""
        from .dialogs import OcrFixOptions
        m = t.model
        pages = [i for i in range(m.doc.page_count) if tools.is_ocr_page(m.doc[i])]
        if not pages:
            return self.info("Tài liệu này chưa có trang nào được nhận dạng chữ (OCR).\n"
                             "Chạy Chuyển đổi → Nhận dạng chữ (OCR) cho bản scan trước.")
        dlg = OcrFixOptions(self, self.cfg, tools.tess_languages())
        if not dlg.exec():
            return
        o = dlg.options()
        fdoc = pymupdf.open(stream=m.doc.tobytes(), filetype="pdf")
        try:
            n = self._ocr_fix(fdoc, pages, o, o["lang"])
            if n:
                data = fdoc.tobytes(garbage=3, deflate=True)
        finally:
            fdoc.close()
        if not n:
            return self.msg("Không có chữ nào được sửa.")
        if t.partner is not None and t.model is not m:
            t.set_active(t.own_viewer)
        m.replace_document(data)
        self.info(f"Đã sửa {n} chữ nhận dạng sai. Bấm Lưu để ghi file; chuyển sang Word / Excel sẽ dùng chữ đã sửa.")

    def compress(self, t):
        o = form_dialog(self, "Nén giảm dung lượng", [
            ("level", "Mức nén", "choice", "medium", [("low", "Nhẹ (giữ nguyên ảnh)"), ("medium", "Vừa (ảnh 150 DPI)"),
                                                      ("high", "Mạnh (ảnh 96 DPI, file nhỏ nhất)")])])
        if o is None:
            return
        self.busy()
        before = len(t.model.doc.tobytes(garbage=3, deflate=True))
        data = tools.compress_bytes(t.model.doc, o["level"])
        self.done()
        if len(data) >= before * 0.98:
            return self.info(f"File đã gọn sẵn ({before / 1024 / 1024:.2f} MB), nén thêm không giảm đáng kể.")
        t.model.replace_document(data)
        self.info(f"Dung lượng: {before / 1024 / 1024:.2f} MB → {len(data) / 1024 / 1024:.2f} MB "
                  f"(giảm {100 - len(data) * 100 // before}%).\nBấm Lưu để ghi file.")

    # ---------------------------------------------------------------- ký & bảo mật
    def hand_signature(self, t):
        d = SignatureLibrary(self)
        if d.exec() and d.selected():
            t.viewer.set_tool("image", d.selected())
            t.viewer.setFocus()

    def do_sign(self, t: DocTab, page, rect):
        from . import signing
        m = t.model
        if m.password:
            return self.error("File đang có mật khẩu. Hãy gỡ mật khẩu (Ký & Bảo mật → Gỡ mật khẩu) và lưu lại trước khi ký số.")
        if getattr(m, "has_sig", False) and m.dirty:
            r = QMessageBox.warning(self, APP_NAME, "Tài liệu đã có chữ ký số và bạn vừa chỉnh sửa nó.\nNếu ký tiếp, chữ ký "
                                    "cũ sẽ mất hiệu lực.\n\nMuốn ký thêm mà vẫn giữ chữ ký cũ: hãy mở lại file gốc và ký "
                                    "ngay, không sửa gì.\n\nVẫn tiếp tục?", QMessageBox.Yes | QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        self.busy()
        data = m.export_bytes()
        empty = signing.empty_signature_fields(data)
        self.done()
        dlg = SignDialog(self, self.cfg, rect is not None, empty,
                         box_size=(rect.width, rect.height) if rect is not None else None)
        try:
            if not dlg.exec():
                return
            existing = dlg.field.currentData() or None
            box = appearance = None
            if existing:
                appearance = dlg.appearance(220, 80)
            elif rect is not None:
                box = signing.pdf_box(m.doc[page], rect)
                appearance = dlg.appearance(rect.width, rect.height)
            out = self._out_path(t, "_da_ky", ".pdf", "PDF (*.pdf)")
            if not out:
                return
            self.busy()
            signed = signing.sign_pdf(data, dlg.signer, page_index=page, box=box, appearance=appearance,
                                      existing_field=existing, reason=dlg.reason.text().strip(),
                                      location=dlg.location.text().strip(), tsa_url=dlg.tsa.text().strip(),
                                      certify=dlg.certify.isChecked())
            Path(out).write_bytes(signed)
        except signing.SignError as e:
            self.done()
            return self.error(str(e))
        finally:
            self.done()
            dlg.close_session()
        same = m.path and os.path.normcase(os.path.abspath(out)) == os.path.normcase(m.path)
        if same or not m.dirty:
            self.close_tab(self.tabs.indexOf(t), force=True)
        nt = self.open_path(out)
        if nt:
            nt.viewer.goto_page(page or 0)
        self.info(f"Đã ký số thành công.\n\nFile đã ký: {out}\n\nLưu ý: đừng chỉnh sửa hay lưu đè file này nữa, "
                  "vì mọi thay đổi sẽ làm chữ ký mất hiệu lực.")

    def verify(self, t):
        from . import signing
        m = t.model
        data = m.base_data if (m.base_data and not m.password) else m.export_bytes()
        self.busy()
        res = signing.verify_signatures(data, trust_dir())
        self.done()
        if not res:
            return self.info("Tài liệu này không có chữ ký số nào.")
        parts = []
        if m.dirty:
            parts.append("<p style='color:#b06000'>Bạn đang có chỉnh sửa chưa lưu. Kết quả dưới đây là của bản đang nằm "
                         "trên đĩa.</p>")
        for k, r in enumerate(res, 1):
            i = r["info"]
            if r["error"]:
                head = "<span style='color:#d93025'>✘ Không kiểm tra được</span>"
            elif r["ok"]:
                head = "<span style='color:#188038'>✔ Chữ ký hợp lệ, nội dung không bị sửa sau khi ký</span>"
            else:
                head = "<span style='color:#d93025'>✘ KHÔNG HỢP LỆ: nội dung đã bị thay đổi sau khi ký</span>"
            trust = ("<span style='color:#188038'>Chứng thư thuộc chuỗi tin cậy</span>" if r["trusted"] else
                     "<span style='color:#b06000'>Chưa xác nhận được nhà cung cấp (chưa có chứng thư gốc tin cậy, "
                     "xem ghi chú bên dưới)</span>")
            tm = r["time"].astimezone().strftime("%d/%m/%Y %H:%M:%S") if r["time"] else "không rõ"
            rows = [("Người ký", i.get("cn", "?")), ("Đơn vị", i.get("org", "")), ("Cấp bởi", i.get("issuer", "")),
                    ("Số serial", i.get("serial", "")),
                    ("Hiệu lực chứng thư", f"{i['not_before']:%d/%m/%Y} – {i['not_after']:%d/%m/%Y}" if i else ""),
                    ("Thời điểm ký", tm + (" (có dấu thời gian TSA)" if r["tsa"] else " (theo đồng hồ máy người ký)")),
                    ("Lý do", r["reason"]), ("Nơi ký", r["location"]), ("Sau khi ký", r["modified"]),
                    ("Nguồn gốc", trust), ("Lỗi", r["error"])]
            body = "".join(f"<tr><td style='color:#5f6368'>{a}</td><td>{b}</td></tr>" for a, b in rows if b)
            parts.append(f"<h3>Chữ ký {k}: {head}</h3><table cellpadding='3'>{body}</table>")
        parts.append("<hr><p style='color:#5f6368'>Ghi chú: “Nguồn gốc” xác nhận chứng thư do nhà cung cấp tin cậy cấp, "
                     "dựa trên chứng thư gốc có sẵn trong máy (kho chứng thư của Windows / macOS — thường đã có khi cài "
                     "driver USB token) và chứng thư tự thêm vào app. Máy chưa có thì chép chứng thư gốc (.cer) của nhà cung "
                     "cấp và của Root CA Quốc gia vào thư mục chứng thư tin cậy (Ký &amp; Bảo mật → Mở thư mục chứng thư "
                     "gốc tin cậy). Việc kiểm tra thu hồi chứng thư trực tuyến chưa được hỗ trợ.</p>")
        ReportDialog(self, "Kết quả kiểm tra chữ ký số", "".join(parts)).exec()

    def set_password(self, t):
        o = form_dialog(self, "Đặt mật khẩu cho file", [
            ("pw", "Mật khẩu mở file", "password", ""), ("pw2", "Nhập lại", "password", ""),
            ("print", "Cho phép in", "bool", True), ("copy", "Cho phép sao chép chữ", "bool", True)],
            note="File có mật khẩu sẽ được lưu thành một bản mới (mã hoá AES-256).")
        if o is None:
            return
        if not o["pw"] or o["pw"] != o["pw2"]:
            return self.error("Mật khẩu trống hoặc hai lần nhập không khớp.")
        out = self._out_path(t, "_bao_mat", ".pdf", "PDF (*.pdf)")
        if not out:
            return
        if t.model.fonts_added:
            tools.finalize_fonts(t.model.doc)
        tools.save_encrypted(t.model.doc, out, o["pw"], allow_print=o["print"], allow_copy=o["copy"])
        self.info(f"Đã lưu bản có mật khẩu:\n{out}")

    def remove_password(self, t):
        m = t.model
        if not m.password:
            return self.info("File này không có mật khẩu mở.")
        m.password = None
        m.encrypted = False
        m.dirty = True
        m.stateChanged.emit()
        self.info("Đã gỡ mật khẩu. Bấm Lưu (hoặc Lưu thành…) để ghi file không còn mật khẩu.")

    def open_trust_dir(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(trust_dir()))

    def _startup_report(self) -> str:
        """Bảng thời gian khởi động lần này, từng bước (để tìm chỗ chậm trên máy người dùng)."""
        from . import launch
        m = launch.MARKS
        steps = [("python", "Nạp chương trình (Windows nạp file, quét virus…)"), ("qt", "Nạp giao diện Qt"),
                 ("import", "Nạp thư viện PDF và các chức năng"),
                 ("vi", "Nạp bản dịch tiếng Việt của Qt"), ("icon", "Biểu tượng app"), ("fusion", "Kiểu giao diện"),
                 ("style", "Bảng màu"), ("fonts", f"Dò phông chữ trên máy ({m.get('so_phong', '?')} họ phông)"),
                 ("textuse", "Dùng phông lần đầu"), ("mainwindow", "Dựng cửa sổ chính"),
                 ("window", "Hiện cửa sổ"), ("file", "Đọc file PDF"), ("painted", "Vẽ trang đầu")]
        rows, prev = [], 0.0
        for k, label in steps:
            if k in m:
                rows.append(f"<tr><td>{label}</td><td align='right'>{m[k] - prev:.2f} giây</td></tr>")
                prev = m[k]
        if not rows:
            return ""
        return ("<h3 style='color:#1a56c4;margin:12px 0 2px 0'>Thời gian khởi động lần này: "
                f"{prev:.1f} giây</h3><table>" + "".join(rows) + "</table>")

    # ---------------------------------------------------------------- cập nhật bản mới
    def _run_bg(self, fn, on_tick=None):
        """Chạy fn ở luồng phụ (mạng chậm không làm treo cửa sổ), chờ xong rồi trả kết quả / ném lại lỗi."""
        import threading
        box: dict = {}

        def work():
            try:
                box["ok"] = fn()
            except BaseException as e:               # noqa: BLE001  (chuyển lỗi về luồng giao diện)
                box["err"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()
        while th.is_alive():
            QApplication.processEvents(QEventLoop.AllEvents, 50)
            if on_tick:
                on_tick()
            th.join(0.05)
        if "err" in box:
            raise box["err"]
        return box.get("ok")

    def check_update(self) -> None:
        """Trợ giúp → Kiểm tra cập nhật: tìm bản mới trên GitHub, tải bộ cài đúng loại máy rồi cài đặt."""
        from . import updater
        key = updater.platform_key()
        self.busy()
        try:
            info = self._run_bg(lambda: updater.find_update(VERSION, key))
        except updater.UpdateError as e:
            self.done()
            self.error(f"Không kiểm tra được bản cập nhật.\n\n{e}")
            return
        finally:
            self.done()
        page = info.get("page") or updater.RELEASES_URL
        if info["status"] == "latest":
            self.info(f"Đang dùng bản mới nhất ({VERSION}).")
            return
        if info["status"] == "no_asset" or not key:
            what = updater.PLATFORM_TEXT.get(key, "loại máy này")
            if QMessageBox.question(self, "Kiểm tra cập nhật",
                                    f"Đã có bản {info['latest']} (máy đang dùng bản {VERSION}), nhưng bản này chưa có bộ "
                                    f"cài cho {what}.\n\nMở trang phát hành trên GitHub để xem?") == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl(page))
            return
        ver, asset = info["version"], info["asset"]
        size = f"{asset['size'] / 1048576:,.0f} MB".replace(",", ".") if asset["size"] else "chưa rõ dung lượng"
        notes = info.get("notes") or ""
        if len(notes) > 700:
            notes = notes[:700].rsplit("\n", 1)[0] + "\n…"
        text = (f"Đã có bản mới: {ver} (máy đang dùng bản {VERSION}).\n\n"
                f"Bộ cài cho {updater.PLATFORM_TEXT[key]}: {asset['name']} ({size}).")
        if info.get("skipped"):
            text += (f"\n\nBản mới nhất {info['skipped']} chưa có bộ cài cho {updater.PLATFORM_TEXT[key]} nên sẽ cài bản {ver}.")
        if notes:
            text += "\n\n" + notes
        if not tools.FROZEN:
            box = QMessageBox(QMessageBox.Information, "Kiểm tra cập nhật",
                              text + "\n\nApp đang chạy từ mã nguồn nên không tự cài được: cập nhật mã nguồn (git pull) "
                                     "hoặc tải bộ cài trên trang phát hành.", QMessageBox.NoButton, self)
            b_page = box.addButton("Mở trang phát hành", QMessageBox.AcceptRole)
            box.addButton("Đóng", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_page:
                QDesktopServices.openUrl(QUrl(page))
            return
        box = QMessageBox(QMessageBox.Information, "Kiểm tra cập nhật", text, QMessageBox.NoButton, self)
        b_go = box.addButton("Tải về và cài đặt", QMessageBox.AcceptRole)
        b_page = box.addButton("Xem trang phát hành", QMessageBox.HelpRole)
        box.addButton("Để sau", QMessageBox.RejectRole)
        box.setDefaultButton(b_go)
        box.exec()
        if box.clickedButton() is b_page:
            QDesktopServices.openUrl(QUrl(page))
            return
        if box.clickedButton() is not b_go:
            return
        path = self._download_update(updater, asset, ver)
        if path:
            self._install_update(updater, path, key, ver)

    def _download_update(self, updater, asset: dict, ver: str) -> str | None:
        prog = QProgressDialog(f"Đang tải bản {ver}…", "Huỷ", 0, 100, self)
        prog.setWindowTitle("Cập nhật " + APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        prog.setValue(0)
        state = {"got": 0, "total": asset.get("size") or 0}

        def tick():
            got, total = state["got"], state["total"]
            if total:
                prog.setValue(min(100, int(got * 100 / total)))
                prog.setLabelText(f"Đang tải bản {ver}…  {got / 1048576:,.0f} / {total / 1048576:,.0f} MB".replace(",", "."))
        try:
            path = self._run_bg(lambda: updater.download(asset, lambda g, t: state.update(got=g, total=t or state["total"]),
                                                         prog.wasCanceled), tick)
        except updater.UpdateError as e:
            prog.close()
            if not prog.wasCanceled():
                self.error(str(e))
            return None
        prog.close()
        return path

    def _install_update(self, updater, path: str, key: str, ver: str) -> None:
        if key == "linux-deb":
            cmd = updater.install_command(path, key)
            if not cmd:                          # không có pkexec: mở bằng trình cài phần mềm của máy
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                self.info(f"Đã tải bộ cài bản {ver}:\n{path}\n\nMáy chưa có pkexec nên app mở file bằng trình cài phần mềm "
                          "của máy: bấm Cài đặt, xong thì đóng và mở lại PDF Editor Lite.")
                return
            if QMessageBox.question(self, "Cập nhật " + APP_NAME,
                                    f"Đã tải xong bản {ver}. Cài đặt ngay?\n\nMáy sẽ hỏi mật khẩu quản trị để cài.") != QMessageBox.Yes:
                return
            import subprocess
            self.busy()
            try:
                r = self._run_bg(lambda: subprocess.run(cmd, capture_output=True, text=True))
            finally:
                self.done()
            if r.returncode != 0:
                err = (r.stderr or r.stdout or "").strip()[-600:]
                self.error(f"Chưa cài được bản {ver}" + (f":\n\n{err}" if err else " (đã huỷ hoặc không cho quyền quản trị)."))
                return
            self.info(f"Đã cài xong bản {ver}. Đóng rồi mở lại PDF Editor Lite để dùng bản mới.")
            return
        mac = key.startswith("mac")
        how = ("Trình cài đặt của macOS sẽ mở ra: bấm Tiếp tục / Cài đặt và nhập mật khẩu máy khi được hỏi."
               if mac else "Windows sẽ hỏi quyền quản trị: bấm Có (Yes). App tự mở lại khi cài xong.")
        if QMessageBox.question(self, "Cập nhật " + APP_NAME,
                                f"Đã tải xong bản {ver}. Cài đặt ngay?\n\nPDF Editor Lite sẽ đóng lại để cài (có hỏi lưu các "
                                f"file đang sửa). {how}") != QMessageBox.Yes:
            return
        wins = [w for w in _WINDOWS if not w._primary] + [w for w in _WINDOWS if w._primary]
        for w in wins:                           # hỏi lưu từng tài liệu đang sửa trước khi đóng app
            for i in range(w.tabs.count()):
                if not w.maybe_save(w.tabs.widget(i)):
                    return
        try:
            updater.launch_installer(path, key)
        except (OSError, updater.UpdateError) as e:
            self.error(f"Chưa chạy được bộ cài bản {ver} (có thể chưa cho phép quyền quản trị).\n\n"
                       f"File bộ cài đã tải ở:\n{path}\n\nChi tiết: {e}")
            return
        for w in wins:                           # đã hỏi lưu ở trên: phần chưa lưu là người dùng chọn bỏ
            for i in range(w.tabs.count()):
                w.tabs.widget(i).own_model.dirty = False
        self.quit_app()

    def about(self):
        d = ReportDialog(self, "Giới thiệu",
                         "<style>p,td{font-size:13px;line-height:150%} td{padding:3px 12px 3px 0;vertical-align:top}</style>"
                         f"<h2 style='margin:2px 0'>{APP_NAME}</h2>"
                         f"<p><b>{APP_NAME} by {AUTHOR}</b><br>Phiên bản {VERSION_TEXT} · lõi PDF: PyMuPDF {pymupdf.VersionBind}<br>"
                         f"{COPYRIGHT}<br>Liên hệ: {CONTACT_EMAIL} · {CONTACT_PHONE}</p>"
                         "<p>Trình xem và chỉnh sửa PDF đa năng miễn phí. Cách dùng: Trợ giúp → Hướng dẫn sử dụng (F1).</p>"
                         "<h3 style='color:#1a56c4;margin:12px 0 2px 0'>Tình trạng các thành phần trên máy này</h3>"
                         + self.component_status() + self._startup_report())
        from .dialogs import fit_dialog, center_on_parent
        fit_dialog(d, 720, 640)
        center_on_parent(d)
        d.exec()


def selftest(out: str | None = None) -> int:
    """Kiểm tra nhanh bản đóng gói: các thư viện và tài nguyên kèm theo có đủ không. Dùng khi build bộ cài."""
    import json
    rep: dict = {"version": VERSION, "build": BUILD, "frozen": tools.FROZEN, "app_dir": tools.app_dir()}

    def probe(name, fn):
        try:
            rep[name] = fn()
        except Exception as e:
            rep[name] = f"LOI: {type(e).__name__}: {e}"
    probe("pymupdf", lambda: pymupdf.__doc__.split()[1] if pymupdf.__doc__ else "ok")
    probe("pyhanko", lambda: bool(__import__("pyhanko.sign", fromlist=["signers"]).signers))
    probe("pkcs11", lambda: bool(__import__("pkcs11")))
    probe("pdf2docx", lambda: bool(__import__("pdf2docx")))
    probe("openpyxl", lambda: __import__("openpyxl").__version__)
    probe("fonts", lambda: bool(tools.pick_font_file("Arial", 0, "Tiếng Việt có dấu")[0]))
    probe("tessdata", lambda: tools.tess_languages())
    probe("rapidocr", lambda: __import__("litepdf.ocr", fromlist=["x"]).rapid_available())
    probe("soffice", lambda: tools.find_soffice())
    probe("data_dir", lambda: __import__("litepdf.dialogs", fromlist=["x"]).data_dir())

    def tess():
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((72, 100), "Hello OCR 123", fontsize=20)
        pix = pg.get_pixmap(dpi=150)
        one = pymupdf.open("pdf", pix.pdfocr_tobytes(language="eng", tessdata=tools.find_tessdata()))
        return one[0].get_text().strip()
    if rep.get("tessdata"):
        probe("tesseract_run", tess)

    def rapid():
        from . import ocr
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((72, 100), "Hello OCR 123", fontsize=20)
        out_ = {}
        for lang in ("multi", "latin"):
            eng = ocr.rapid_engine(lang, "")
            out_[lang] = [t for _b, t in ocr.rapid_lines(eng, ocr.pix_array(pg.get_pixmap(dpi=150)))]
        return out_
    if rep.get("rapidocr") is True:
        probe("rapidocr_run", rapid)
    def undo_incr():
        """Hoàn tác kiểu "nối đuôi" của file lớn: thử thật trên máy này (cắt / nối file tạm khi tài liệu vừa đóng)."""
        from . import viewer as V
        d = pymupdf.open()
        for k in range(3):
            d.new_page().insert_text((72, 100), f"Trang {k + 1}", fontsize=20)
        old, V.INCR_MIN = V.INCR_MIN, 0
        try:
            m = V.DocModel(d.tobytes(), None)
            count = lambda: [len(list(pg.annots())) for pg in m.doc]
            seen = [count()]
            for k in range(3):
                with m.edit(k):
                    m.doc[k].add_rect_annot((50, 50, 150, 120))
                seen.append(count())
                if k == 0:
                    mode = bool(m._work)
            with m.edit(structure=True):
                m.doc.delete_page(0)
            seen.append(count())
            back = []
            while m.undo():
                back.append(count())
            fwd = []
            while m.redo():
                fwd.append(count())
            still = bool(m._work)
            files = list(m._files)
            m.close()
            ok = back == seen[-2::-1] and fwd == seen[1:]
            return {"che_do_noi_duoi": mode, "van_noi_duoi_sau_hoan_tac": still, "dung": ok,
                    "file_tam_da_xoa": not any(os.path.exists(f) for f in files)}
        finally:
            V.INCR_MIN = old
    probe("hoan_tac_file_lon", undo_incr)
    text = json.dumps(rep, ensure_ascii=False, indent=1)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0


from .launch import _instance_name, send_to_running  # noqa: E402  (dùng chung với phần khởi động nhanh)


def listen_for_files(win) -> None:
    """Nhận file từ các lần mở app sau (nhấp đúp file khác...) và mở thành tab trong cửa sổ này."""
    import json
    from PySide6.QtNetwork import QLocalServer
    name = _instance_name()
    server = QLocalServer(win)
    if not server.listen(name):             # kênh cũ còn sót lại sau một lần app thoát đột ngột
        QLocalServer.removeServer(name)
        server.listen(name)

    def incoming():
        conn = server.nextPendingConnection()
        if conn is None:
            return

        def read():
            try:
                files = json.loads(bytes(conn.readAll()).decode("utf-8")).get("files", [])
            except Exception:
                files = []
            conn.write(b"ok")
            conn.flush()
            conn.disconnectFromServer()
            w = active_window() or win          # nhiều cửa sổ: mở vào cửa sổ đang dùng / vừa dùng gần nhất
            w.bring_up()
            w.activateWindow()
            for f in files:
                if os.path.exists(f):
                    w.guard(lambda f=f: w.open_path(f))()
        conn.readyRead.connect(read)
    server.newConnection.connect(incoming)
    win._instance_server = server


def run(argv: list[str]) -> int:
    from .launch import main
    return main(argv)


def start(app, files: list[str], lock, splash=None, background: bool = False) -> int:
    """Phần còn lại của việc khởi động (xem launch.py)."""
    from . import launch
    from . import vi_qt
    vi_qt.install(app)            # nút và hộp thoại chuẩn của Qt hiện bằng tiếng Việt
    launch.mark("vi")
    app._instance_lock = lock
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName(AUTHOR)
    if sys.platform.startswith("win"):      # để thanh tác vụ Windows hiện biểu tượng của app thay vì biểu tượng Python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{AUTHOR}.PDFEditorLite")
        except Exception:
            pass
    from .icons import app_icon
    app.setWindowIcon(app_icon())
    launch.mark("icon")
    app.setStyle("Fusion")
    launch.mark("fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#f6f7f9"))
    pal.setColor(QPalette.WindowText, QColor("#202124"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.AlternateBase, QColor("#f1f3f4"))
    pal.setColor(QPalette.Text, QColor("#202124"))
    pal.setColor(QPalette.Button, QColor("#f1f3f4"))
    pal.setColor(QPalette.ButtonText, QColor("#202124"))
    pal.setColor(QPalette.Highlight, QColor("#1a73e8"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipText, QColor("#202124"))
    pal.setColor(QPalette.PlaceholderText, QColor("#9aa0a6"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):   # chữ của mục không khả dụng: xám nhạt
        pal.setColor(QPalette.Disabled, role, QColor("#b4b9c0"))
    pal.setColor(QPalette.Disabled, QPalette.Highlight, QColor("#e8eaed"))
    pal.setColor(QPalette.Disabled, QPalette.HighlightedText, QColor("#b4b9c0"))
    app.setPalette(pal)
    launch.mark("style")
    try:        # dò danh sách phông của máy (Qt làm việc này một lần, máy cài nhiều phông thì lâu): đo riêng để biết
        from PySide6.QtGui import QFontDatabase
        launch.MARKS["so_phong"] = len(QFontDatabase.families())
    except Exception:
        pass
    launch.mark("fonts")
    try:        # vẽ thử một dòng chữ có dấu: lần đầu dùng phông thật sự (đo riêng)
        from PySide6.QtGui import QFontMetrics
        QFontMetrics(app.font()).horizontalAdvance("Tệp Sửa Xem Trang Công cụ")
    except Exception:
        pass
    launch.mark("textuse")
    app.setStyleSheet("QToolBar{border:0;border-bottom:1px solid #dadce0;spacing:2px;padding:3px;background:#f6f7f9;}"
                      "QToolButton{padding:3px;border-radius:4px;} QToolButton:hover{background:#e3e6ea;}"
                      "QToolButton:checked{background:#d2e3fc;} QStatusBar{color:#3c4043;}"
                      "QMenu::item:disabled{color:#b4b9c0;} QToolButton:disabled{color:#b4b9c0;}")
    win = MainWindow()
    win._primary = True
    launch.mark("mainwindow")
    win.place_centered()
    win.setup_resident(background)
    if not background:
        win.show()
    if splash is not None:
        if files:           # còn mở file: giữ bảng chờ tới khi file mở xong (open_files bên dưới), cửa sổ phủ mờ
            win._ext_card = splash
            win.loading("Đang mở " + os.path.basename(files[0])
                        + (f" và {len(files) - 1} file khác" if len(files) > 1 else "") + "…")
        else:
            splash.finish(win)
            splash = None
    launch.mark("window")
    try:
        listen_for_files(win)
    except Exception:
        pass
    if sys.platform == "darwin":      # macOS giao file (bấm đúp trong Finder, kéo vào biểu tượng Dock) bằng sự kiện, không qua tham số
        from PySide6.QtCore import QEvent, QObject

        class _FileOpen(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.FileOpen and ev.file():
                    w = active_window() or win
                    w.open_path(ev.file())
                    w.raise_()
                    w.activateWindow()
                    return True
                return False
        app._file_open = _FileOpen(app)
        app.installEventFilter(app._file_open)
    probe = os.environ.get("LITEPDF_STARTUP_PROBE")

    def open_files():          # mở file sau khi cửa sổ đã vẽ xong: người dùng thấy app lên ngay
        try:
            for i, a in enumerate(files):
                if splash is not None:
                    win.loading(f"Đang mở {os.path.basename(a)}…"
                                + (f" ({i + 1}/{len(files)})" if len(files) > 1 else ""))
                win.open_path(a)
        finally:
            win.loading_end()
            win._ext_card = None
            if splash is not None:
                splash.finish(win)
        launch.mark("file")

        def painted():
            launch.mark("painted")
            launch.save_marks()
            from .loading import save_cache
            QTimer.singleShot(1500, win, save_cache)     # ảnh thẻ chờ cho lần mở sau (hiện ngay, không chờ phông chữ)
        QTimer.singleShot(0, win, painted)
        if probe:
            def report():
                launch.mark("painted")
                import json
                with open(probe, "w", encoding="utf-8") as f:
                    json.dump(launch.MARKS, f)
                app.quit()
            QTimer.singleShot(300, win, report)
    QTimer.singleShot(0, win, open_files)
    return app.exec()
