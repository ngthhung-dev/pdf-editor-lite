"""Vẽ biểu tượng PDF Editor Lite: tờ giấy trắng gập góc, nhãn PDF đỏ, bút xanh.

Chạy:  python packaging/make_icon.py [thư mục ra]   (mặc định: assets/; cần Pillow, phông Arial Bold của Windows)
Ra:    app_icon.ico (16–256, mỗi cỡ vẽ riêng, lưu PNG), app_icon.png (256), app_icon_1024.png, preview.png.

Vẽ trên lưới 256, phóng 4 lần rồi thu nhỏ cho mịn. Cỡ 16–48 không dùng chữ thu nhỏ (bị nhoè) mà vẽ nhãn và chữ PDF
bằng phông điểm ảnh. Mọi nét phải nằm trong lưới 0–256 (có lề), nếu không sẽ bị cắt mép khi xuất ảnh."""
import io
import math
import os
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "assets")
RED, BLUE, BLUE_D, WHITE = (217, 48, 37), (26, 115, 232), (11, 87, 208), (255, 255, 255)
EDGE, FOLD = (176, 184, 196), (226, 231, 238)
FONT = r"C:\Windows\Fonts\arialbd.ttf"

# Bút xanh chéo 45° ở góc dưới phải, dáng thon. Ràng buộc:
# - mũi bút (kể cả viền trắng) nằm trong tờ giấy: viền xám vẽ vào phía trong nên mép trong ở y = 239 (cỡ 16–24: 232);
# - đuôi bút được thò ra ngoài tờ giấy nhưng phải nằm trong khung ảnh 0–256 (bản đầu đuôi vươn tới x ≈ 271, bị cắt);
# - thân bút không chạm nhãn PDF (góc bo tâm (162, 176), bán kính 14).
PEN = {"tip": (148, 232), "nib": 30, "body": 92, "w": 28}
PEN_SMALL = {"tip": (146, 226), "nib": 30, "body": 80, "w": 34}
PEN_OUTLINE, PEN_OUTLINE_SMALL = 3, 5     # bề dày viền trắng phía ngoài bút (đơn vị lưới 256)


def pen_polys(pen: dict):
    a = math.radians(-45)
    ux, uy = math.cos(a), math.sin(a)          # hướng thân bút (lên phải)
    nx, ny = -uy, ux
    tipx, tipy = pen["tip"]
    bx, by = tipx + ux * pen["nib"], tipy + uy * pen["nib"]    # chỗ ngòi nối thân
    ex, ey = bx + ux * pen["body"], by + uy * pen["body"]      # đuôi bút
    hw = pen["w"] / 2
    body = [(bx + nx * hw, by + ny * hw), (ex + nx * hw, ey + ny * hw), (ex - nx * hw, ey - ny * hw),
            (bx - nx * hw, by - ny * hw)]
    tip = [(bx + nx * hw, by + ny * hw), (tipx, tipy), (bx - nx * hw, by - ny * hw)]
    cx, cy = ex - ux * pen["w"] * 0.6, ey - uy * pen["w"] * 0.6  # vạch ngăn đầu bút
    cap = [(cx + nx * hw, cy + ny * hw), (cx - nx * hw, cy - ny * hw)]
    neck = [(bx + nx * hw, by + ny * hw), (bx - nx * hw, by - ny * hw)]   # vạch trắng tách ngòi với thân
    return body, tip, cap, neck


def draw(size: int, label: bool = True) -> Image.Image:
    small = size <= 24
    k = 4 * size / 256                           # hệ số đổi lưới 256 -> ảnh vẽ (gấp 4)
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P = lambda *xy: [v * k for v in xy]
    edge_w = max(2, round((14 if small else 7) * k))
    # tờ giấy bo tròn góc, cắt góc phải trên để gập
    x0, y0, x1, y1, f = 46, 10, 206, 246, 52
    d.rounded_rectangle(P(x0, y0, x1, y1), radius=16 * k, fill=WHITE, outline=EDGE, width=edge_w)
    d.polygon([tuple(P(*p)) for p in ((x1 - f, y0 - 2), (x1 + 4, y0 - 2), (x1 + 4, y0 + f))], fill=(0, 0, 0, 0))
    d.polygon([tuple(P(*p)) for p in ((x1 - f, y0), (x1 - f, y0 + f - 10), (x1 - f + 10, y0 + f), (x1, y0 + f))],
              fill=FOLD, outline=EDGE, width=edge_w)
    d.line([tuple(P(x1 - f, y0)), tuple(P(x1, y0 + f))], fill=EDGE, width=edge_w)
    # viền trắng của bút vẽ trước nhãn: nhãn đè lên viền nên góc nhãn không bị viền xén mất
    body, tip, cap, neck = pen_polys(PEN_SMALL if small else PEN)
    ow = (PEN_OUTLINE_SMALL if small else PEN_OUTLINE) * k
    for poly in (body, tip):                       # viền đều, góc tròn: cạnh dày 2*ow + chấm tròn bán kính ow ở mỗi đỉnh
        pts = [tuple(P(*p)) for p in poly]
        d.polygon(pts, fill=WHITE)
        for a, b in zip(pts, pts[1:] + pts[:1]):
            d.line([a, b], fill=WHITE, width=max(2, round(ow * 2)))
        for x, y in pts:
            d.ellipse([x - ow, y - ow, x + ow, y + ow], fill=WHITE)
    # nhãn PDF đỏ (lấn ra ngoài mép trái tờ giấy cho nổi)
    if label and not small:
        lab = (14, 112, 176, 190)
        d.rounded_rectangle(P(*lab), radius=14 * k, fill=RED)
        font = ImageFont.truetype(FONT, int(62 * k))
        bb = d.textbbox((0, 0), "PDF", font=font)
        cx, cy = (lab[0] + lab[2]) / 2 * k, (lab[1] + lab[3]) / 2 * k
        d.text((cx - (bb[2] + bb[0]) / 2, cy - (bb[3] + bb[1]) / 2), "PDF", font=font, fill=WHITE)
    # thân và ngòi bút (không chạm nhãn)
    d.polygon([tuple(P(*p)) for p in body], fill=BLUE)
    d.polygon([tuple(P(*p)) for p in tip], fill=BLUE_D)
    d.line([tuple(P(*p)) for p in neck], fill=WHITE, width=max(2, round(ow)))   # kẻ trắng tách ngòi với thân
    if not small:
        d.line([tuple(P(*p)) for p in cap], fill=WHITE, width=max(2, round(PEN_OUTLINE * k)))
    return im.resize((size, size), Image.LANCZOS)


# Phông điểm ảnh cho cỡ nhỏ
GLYPHS = {
    5: {"P": ["111", "101", "111", "100", "100"], "D": ["110", "101", "101", "101", "110"],
        "F": ["111", "100", "110", "100", "100"]},
    6: {"P": ["1110", "1001", "1001", "1110", "1000", "1000"], "D": ["1110", "1001", "1001", "1001", "1001", "1110"],
        "F": ["1111", "1000", "1110", "1000", "1000", "1000"]},
    7: {"P": ["1110", "1001", "1001", "1110", "1000", "1000", "1000"],
        "D": ["1110", "1001", "1001", "1001", "1001", "1001", "1110"],
        "F": ["1111", "1000", "1000", "1110", "1000", "1000", "1000"]},
}
# cỡ ảnh -> (chiều cao chữ, x nhãn, y nhãn, rộng nhãn, cao nhãn)
SMALL = {16: (5, 0, 6, 13, 7), 20: (6, 0, 7, 16, 8), 24: (7, 1, 8, 17, 9)}


def draw_small(size: int) -> Image.Image:
    """Cỡ 16–24: tờ giấy + bút vẽ mịn, nhãn đỏ và chữ PDF vẽ đúng từng điểm ảnh."""
    im = draw(size, label=False)
    gh, lx, ly, lw, lh = SMALL[size]
    d = ImageDraw.Draw(im)
    d.rectangle([lx, ly, lx + lw - 1, ly + lh - 1], fill=RED + (255,))
    for cx, cy in ((lx, ly), (lx + lw - 1, ly), (lx, ly + lh - 1), (lx + lw - 1, ly + lh - 1)):
        im.putpixel((cx, cy), RED + (150,))            # bo nhẹ 4 góc nhãn
    glyphs = GLYPHS[gh]
    gw = len(glyphs["P"][0])
    x = lx + (lw - (3 * gw + 2)) // 2
    y = ly + (lh - gh) // 2
    for ch in "PDF":
        for r, row in enumerate(glyphs[ch]):
            for c, bit in enumerate(row):
                if bit == "1":
                    im.putpixel((x + c, y + r), WHITE + (255,))
        x += gw + 1
    return im


def bold_glyph(d: ImageDraw.ImageDraw, ch: str, x: int, y: int, w: int, h: int, t: int, fill) -> None:
    """Chữ P / D / F nét đậm t điểm ảnh, vẽ bằng các khối chữ nhật cho sắc nét; góc ngoài bên phải bỏ 1 điểm ảnh cho
    mềm."""
    def box(x0, y0, x1, y1):                      # [x0, x1) x [y0, y1)
        if x1 > x0 and y1 > y0:
            d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=fill)
    box(x, y, x + t, y + h)                       # thân dọc bên trái
    if ch == "F":
        ym = y + (h * 4) // 9
        box(x, y, x + w, y + t)
        box(x, ym, x + w - 1, ym + t)
    elif ch == "P":
        ym = y + (h * 5) // 9                     # bụng chữ P chiếm hơn nửa chiều cao
        box(x, y, x + w - 1, y + t)
        box(x, ym, x + w - 1, ym + t)
        box(x + w - t, y + 1, x + w, ym + t - 1)
    elif ch == "D":
        box(x, y, x + w - 1, y + t)
        box(x, y + h - t, x + w - 1, y + h)
        box(x + w - t, y + 1, x + w, y + h - 1)


# Cỡ 32–48: chữ thu nhỏ từ phông thường bị nhoè nên vẽ chữ PDF nét đậm theo từng điểm ảnh. Nhãn giữ đúng chỗ của bản
# lớn (mép phải ~176, mép dưới ~190 trên lưới 256) để không đè bút.
# cỡ ảnh -> (x nhãn, y nhãn, rộng nhãn, cao nhãn, rộng chữ, cao chữ, nét, khoảng cách chữ)
MID = {24: (1, 8, 20, 11, 5, 8, 2, 1), 32: (0, 11, 22, 12, 6, 8, 2, 1), 40: (2, 15, 25, 14, 7, 10, 2, 1), 48: (3, 20, 30, 15, 8, 11, 2, 2)}


def draw_mid(size: int) -> Image.Image:
    im = draw(size, label=False)
    lx, ly, lw, lh, gw, gh, t, gap = MID[size]
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([lx, ly, lx + lw - 1, ly + lh - 1], radius=2, fill=RED + (255,))
    x = lx + (lw - (3 * gw + 2 * gap)) // 2
    y = ly + (lh - gh) // 2
    for ch in "PDF":
        bold_glyph(d, ch, x, y, gw, gh, t, WHITE + (255,))
        x += gw + gap
    return im


def icon(size: int) -> Image.Image:
    if size in MID:
        return draw_mid(size)
    if size in SMALL:
        return draw_small(size)
    return draw(size)


def write_ico(path: str, images: list) -> None:
    """ICO nhiều cỡ, mỗi cỡ là ảnh PNG vẽ riêng (không thu nhỏ từ ảnh lớn)."""
    blobs = []
    for im in images:
        b = io.BytesIO()
        im.save(b, "PNG")
        blobs.append(b.getvalue())
    off = 6 + 16 * len(images)
    head = struct.pack("<HHH", 0, 1, len(images))
    dirs = b""
    for im, data in zip(images, blobs):
        w = im.width if im.width < 256 else 0
        dirs += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(data), off)
        off += len(data)
    with open(path, "wb") as f:
        f.write(head + dirs + b"".join(blobs))


def main():
    os.makedirs(OUT, exist_ok=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    write_ico(os.path.join(OUT, "app_icon.ico"), [icon(s) for s in sizes])
    icon(256).save(os.path.join(OUT, "app_icon.png"))
    big = icon(1024)
    big.save(os.path.join(OUT, "app_icon_1024.png"))
    l, t, r, b = big.getbbox()
    if l == 0 or t == 0 or r == 1024 or b == 1024:
        raise SystemExit(f"Hình chạm mép ảnh (bbox {big.getbbox()}): sẽ bị cắt, chỉnh lại toạ độ.")
    print("ok", sizes, "bbox 1024:", (l, t, r, b))


if __name__ == "__main__":
    main()
