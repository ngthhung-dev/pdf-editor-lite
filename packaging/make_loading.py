"""Vẽ sẵn bảng chờ "Đang mở tài liệu… / Đang khởi động…" ra assets/loading/ cho litepdf/native_splash.py
(hiện bảng chờ ngay lúc mở app, không cần chờ Qt nạp phông chữ). Chạy lại khi đổi giao diện bảng chờ (loading.py):
    python packaging/make_loading.py
Chạy trên Windows để chữ dùng đúng phông Segoe UI như app."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from litepdf import native_splash  # noqa: E402
from litepdf.icons import app_icon  # noqa: E402
from litepdf.loading import H, OPEN_TEXT, START_TEXT, W, LoadingCard  # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    out = native_splash.asset_dir()
    os.makedirs(out, exist_ok=True)
    for kind, text in (("open", OPEN_TEXT), ("start", START_TEXT)):
        for pct in native_splash.SCALES:
            dpr = pct / 100
            card = LoadingCard("PDF Editor Lite", text, use_cache=False)
            card._pix = app_icon().pixmap(QSize(64, 64), dpr)        # biểu tượng nét theo tỉ lệ màn hình
            w, h = round(W * dpr), round(H * dpr)
            img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(0)
            card.render(img)
            card.deleteLater()
            data = bytes(img.constBits())[: w * h * 4]       # BGRA đã nhân alpha, đúng dạng Windows cần
            with open(os.path.join(out, f"{kind}_{pct}.bin"), "wb") as f:
                f.write(native_splash.pack(w, h, data))
    print("ok:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
