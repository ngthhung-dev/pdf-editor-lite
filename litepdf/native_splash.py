"""Bảng "Đang mở tài liệu… / Đang khởi động…" vẽ bằng cửa sổ gốc của Windows (không qua Qt).

Lần mở đầu sau khi bật máy, Qt phải đọc danh sách phông chữ của máy rồi mới hiện được bất kỳ cửa sổ nào (máy nhiều
phông mất cả chục giây), nên bảng chờ vẽ bằng Qt hiện rất trễ. Bảng này chỉ là một ảnh vẽ sẵn (assets/loading/, tạo bằng
packaging/make_loading.py) dán lên cửa sổ trong suốt: hiện được ngay, không cần phông chữ. Cửa sổ trong suốt kiểu này
do Windows tự giữ hình, nên vẫn hiện bình thường trong lúc app đang bận nạp phần nặng.

Cùng cách dùng với LoadingCard (set_text, show_now, hide, finish...); riêng dòng chữ không đổi được (ảnh vẽ sẵn)."""
from __future__ import annotations

import os
import struct
import sys
import zlib

SCALES = (100, 125, 150, 175, 200, 225, 250, 300)       # các tỉ lệ màn hình có ảnh vẽ sẵn
MAGIC = b"LPS1"


def asset_dir() -> str:
    root = getattr(sys, "_MEIPASS", "") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "assets", "loading")


def pack(w: int, h: int, bgra: bytes) -> bytes:
    """Ảnh BGRA đã nhân alpha (đúng dạng Windows cần), các dòng từ trên xuống."""
    return MAGIC + struct.pack("<II", w, h) + zlib.compress(bgra, 9)


def _unpack(data: bytes):
    if data[:4] != MAGIC:
        raise ValueError("bad splash image")
    w, h = struct.unpack("<II", data[4:12])
    px = zlib.decompress(data[12:])
    if len(px) != w * h * 4:
        raise ValueError("bad splash image size")
    return w, h, px


class NativeSplash:
    def __init__(self, kind: str):
        import ctypes
        from ctypes import wintypes as wt
        self._ct, self._wt = ctypes, wt
        u32, g32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
        self._u32 = u32
        H = wt.HANDLE
        u32.DefWindowProcW.restype = ctypes.c_ssize_t
        u32.CreateWindowExW.restype = wt.HWND
        u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wt.HWND, H, H, ctypes.c_void_p]
        u32.GetDC.restype = H
        u32.GetDC.argtypes = [wt.HWND]
        u32.ReleaseDC.argtypes = [wt.HWND, H]
        u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        u32.DestroyWindow.argtypes = [wt.HWND]
        u32.IsWindowVisible.argtypes = [wt.HWND]
        u32.MonitorFromPoint.restype = H
        u32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        u32.GetMonitorInfoW.argtypes = [H, ctypes.c_void_p]
        u32.UpdateLayeredWindow.argtypes = [wt.HWND, H, ctypes.c_void_p, ctypes.c_void_p, H, ctypes.c_void_p,
                                            wt.DWORD, ctypes.c_void_p, wt.DWORD]
        g32.CreateCompatibleDC.restype = H
        g32.CreateCompatibleDC.argtypes = [H]
        g32.CreateDIBSection.restype = H
        g32.CreateDIBSection.argtypes = [H, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), H, wt.DWORD]
        g32.SelectObject.restype = H
        g32.SelectObject.argtypes = [H, H]
        g32.DeleteObject.argtypes = [H]
        g32.DeleteDC.argtypes = [H]

        try:        # cùng chế độ DPI với Qt (Qt đặt trước thì lệnh này chỉ báo lỗi, không sao)
            u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass

        # màn hình chính: tỉ lệ phóng to và vùng làm việc (trừ thanh tác vụ)
        mon = u32.MonitorFromPoint(wt.POINT(0, 0), 1)      # MONITOR_DEFAULTTOPRIMARY

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        u32.GetMonitorInfoW(mon, ctypes.byref(mi))
        dpi = 96
        try:
            sh = ctypes.WinDLL("shcore")
            sh.GetDpiForMonitor.argtypes = [H, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT)]
            dx, dy = wt.UINT(), wt.UINT()
            if sh.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0 and dx.value:
                dpi = dx.value
        except Exception:
            pass
        pct = dpi * 100 // 96
        best = min(SCALES, key=lambda s: (abs(s - pct), -s))
        with open(os.path.join(asset_dir(), f"{kind}_{best}.bin"), "rb") as f:
            w, h, px = _unpack(f.read())

        wc_proc = ctypes.cast(u32.DefWindowProcW, ctypes.c_void_p)      # cửa sổ không tự xử lý gì: để Windows lo

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", ctypes.c_void_p),
                        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", H), ("hIcon", H),
                        ("hCursor", H), ("hbrBackground", H), ("lpszMenuName", wt.LPCWSTR),
                        ("lpszClassName", wt.LPCWSTR), ("hIconSm", H)]
        k32 = ctypes.WinDLL("kernel32")
        k32.GetModuleHandleW.restype = H
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = wc_proc
        wc.hInstance = hinst
        wc.lpszClassName = "PDFEditorLiteSplash"
        u32.RegisterClassExW.argtypes = [ctypes.c_void_p]
        u32.RegisterClassExW(ctypes.byref(wc))          # đã đăng ký rồi thì báo lỗi, không sao

        r = mi.rcWork
        x = (r.left + r.right) // 2 - w // 2
        y = (r.top + r.bottom) // 2 - h // 2
        # WS_EX_LAYERED | TOPMOST | TOOLWINDOW (không hiện trên thanh tác vụ) | NOACTIVATE | TRANSPARENT (chuột xuyên qua)
        ex = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000 | 0x00000020
        self.hwnd = u32.CreateWindowExW(ex, "PDFEditorLiteSplash", "PDF Editor Lite", 0x80000000,   # WS_POPUP
                                        x, y, w, h, None, None, hinst, None)
        if not self.hwnd:
            raise OSError("CreateWindowEx failed")

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                        ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                        ("biClrImportant", wt.DWORD)]
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)    # -h: từ trên xuống
        screen = u32.GetDC(None)
        mem = g32.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        bmp = g32.CreateDIBSection(mem, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, px, len(px))
        old = g32.SelectObject(mem, bmp)

        class BLEND(ctypes.Structure):
            _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte),
                        ("fmt", ctypes.c_ubyte)]
        pos, size, src = wt.POINT(x, y), wt.SIZE(w, h), wt.POINT(0, 0)
        u32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(pos), ctypes.byref(size), mem, ctypes.byref(src),
                                0, ctypes.byref(BLEND(0, 0, 255, 1)), 2)      # AC_SRC_ALPHA, ULW_ALPHA
        g32.SelectObject(mem, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mem)
        u32.ReleaseDC(None, screen)

    # ------------------------------------------------------------------ cùng cách dùng với LoadingCard
    def set_text(self, _text: str) -> None:
        pass                    # ảnh vẽ sẵn: giữ dòng chữ chung

    def isVisible(self) -> bool:
        return bool(self.hwnd) and bool(self._u32.IsWindowVisible(self.hwnd))

    def show_now(self) -> None:
        if self.hwnd:
            self._u32.ShowWindow(self.hwnd, 4)          # SW_SHOWNOACTIVATE
            self.raise_()

    def raise_(self) -> None:
        if self.hwnd:       # HWND_TOPMOST, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
            self._u32.SetWindowPos(self.hwnd, self._wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def paint_now(self) -> None:
        pass                    # Windows tự giữ hình của cửa sổ trong suốt

    def hide(self) -> None:
        if self.hwnd:
            self._u32.ShowWindow(self.hwnd, 0)

    def finish(self, _win=None) -> None:
        if self.hwnd:
            self._u32.DestroyWindow(self.hwnd)
            self.hwnd = None


def show(kind: str):
    """Hiện bảng chờ ngay ("open" = đang mở tài liệu, "start" = đang khởi động). Không được thì trả về None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        s = NativeSplash(kind)
        s.show_now()
        return s
    except Exception:
        return None
