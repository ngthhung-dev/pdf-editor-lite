"""PDF -> Word giữ đúng bố cục: mỗi trang Word đúng khổ trang PDF; hình, nét vẽ, nền thành một ảnh nền nằm dưới chữ;
mỗi dòng chữ là một khung chữ đặt đúng toạ độ, đúng phông, cỡ, đậm, nghiêng, màu. Chữ vẫn sửa được trong Word.

Hợp với tờ rơi, hồ sơ năng lực, giấy tờ có bố cục cố định (cách chuyển thường của pdf2docx dàn lại chữ theo dòng chảy
nên hay lệch, mất hình). Đổi lại: hình và nét vẽ không sửa riêng được, văn bản dài không tự chảy sang dòng khác."""
from __future__ import annotations

import io
import re
import statistics
import unicodedata
from xml.sax.saxutils import escape

import pymupdf

from . import tools

EMU = 12700                 # 1 điểm = 12700 EMU
WORD_MAX = 22 * 72 - 4      # Word chỉ cho khổ giấy tối đa 22 inch mỗi chiều (chừa một chút cho chắc)
MAX_DPI = 1200
MAX_PIXELS = 150e6          # trần điểm ảnh của ảnh nền một trang (A4 ở 1200 DPI ≈ 139 triệu)
HEAVY_DPI = 400             # trên mức này: báo trước file Word sẽ nặng

# phông có sẵn trên Windows: giữ đúng tên; phông lạ đổi sang phông gần giống và kéo giãn chữ cho đúng bề rộng
_KNOWN = {"arial": "Arial", "timesnewroman": "Times New Roman", "times": "Times New Roman", "calibri": "Calibri",
          "cambria": "Cambria", "tahoma": "Tahoma", "verdana": "Verdana", "segoeui": "Segoe UI",
          "couriernew": "Courier New", "courier": "Courier New", "georgia": "Georgia", "garamond": "Garamond",
          "helvetica": "Arial", "arialnarrow": "Arial Narrow", "trebuchetms": "Trebuchet MS",
          "comicsansms": "Comic Sans MS", "palatinolinotype": "Palatino Linotype", "bookantiqua": "Book Antiqua",
          "centurygothic": "Century Gothic", "symbol": "Symbol", "wingdings": "Wingdings"}
_METRIC = {"Arial": "he", "Times New Roman": "ti", "Courier New": "co"}      # phông chuẩn PDF cùng số đo
_fonts: dict = {}


def _clean_name(raw: str) -> str:
    name = raw.split("+", 1)[-1]
    name = re.split(r"[,-]", name)[0]
    name = re.sub(r"(PSMT|PS|MT)$", "", name)
    for suf in ("Bold", "Italic", "Oblique", "Regular", "Semibold", "Light", "Medium"):
        name = re.sub(suf + "$", "", name)
    return name


def _word_font(raw: str, flags: int) -> tuple[str, bool]:
    """(tên phông dùng trong Word, có phải phông lạ đã đổi không)."""
    key = re.sub(r"[^a-z]", "", _clean_name(raw).lower())
    if key in _KNOWN:
        return _KNOWN[key], False
    for k, v in _KNOWN.items():
        if key.startswith(k) and len(k) > 4:
            return v, False
    serif = bool(flags & 4) and "sans" not in key
    return ("Times New Roman" if serif else "Arial"), True


def _metric_font(word_font: str, bold: bool, italic: bool):
    base = _METRIC.get(word_font)
    if not base:
        return None
    code = {"he": ("helv", "hebo", "heit", "hebi"), "ti": ("tiro", "tibo", "tiit", "tibi"),
            "co": ("cour", "cobo", "coit", "cobi")}[base][(1 if bold else 0) + (2 if italic else 0)]
    if code not in _fonts:
        _fonts[code] = pymupdf.Font(code)
    return _fonts[code]


def _text_width(font, text: str, size: float) -> float:
    # phông chuẩn PDF không có chữ tiếng Việt có dấu: đo theo chữ gốc không dấu (bề rộng gần như nhau)
    plain = "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))
    plain = plain.replace("đ", "d").replace("Đ", "D")
    return font.text_length(plain, fontsize=size)


def _hex(color: int) -> str:
    return f"{color & 0xFFFFFF:06X}"


def _run_xml(text: str, font: str, size_hp: int, bold: bool, italic: bool, color: str, scale: int,
             spacing: int = 0) -> str:
    props = [f'<w:rFonts w:ascii="{escape(font)}" w:hAnsi="{escape(font)}" w:eastAsia="{escape(font)}" '
             f'w:cs="{escape(font)}"/>']
    if bold:
        props.append("<w:b/><w:bCs/>")
    if italic:
        props.append("<w:i/><w:iCs/>")
    if color != "000000":
        props.append(f'<w:color w:val="{color}"/>')
    if spacing:
        props.append(f'<w:spacing w:val="{spacing}"/>')
    if scale != 100:
        props.append(f'<w:w w:val="{max(1, min(600, scale))}"/>')
    props.append(f'<w:sz w:val="{size_hp}"/><w:szCs w:val="{size_hp}"/>')
    return f'<w:r><w:rPr>{"".join(props)}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
       'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"')


def _anchor(oid: int, x: float, y: float, w: float, h: float, z: int, behind: bool, graphic: str) -> str:
    return (f'<w:r {_NS}><w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
            f'relativeHeight="{z}" behindDoc="{1 if behind else 0}" locked="0" layoutInCell="1" allowOverlap="1">'
            f'<wp:simplePos x="0" y="0"/>'
            f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(x * EMU)}</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="page"><wp:posOffset>{int(y * EMU)}</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{max(1, int(w * EMU))}" cy="{max(1, int(h * EMU))}"/>'
            f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            f'<wp:docPr id="{oid}" name="Obj{oid}"/><wp:cNvGraphicFramePr/>{graphic}</wp:anchor></w:drawing></w:r>')


def _picture(oid: int, rid: str, w: float, h: float) -> str:
    return ('<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{oid}" name="Trang{oid}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{int(w * EMU)}" cy="{int(h * EMU)}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>')


def _textbox(runs_xml: str, line_h: float, w: float) -> str:
    twips = max(20, int(round(line_h * 20)))
    return ('<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
            '<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{int(w * EMU)}" cy="{int(line_h * EMU)}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></wps:spPr>'
            '<wps:txbx><w:txbxContent><w:p><w:pPr><w:spacing w:before="0" w:after="0" '
            f'w:line="{twips}" w:lineRule="exact"/><w:ind w:left="0" w:right="0"/></w:pPr>{runs_xml}</w:p>'
            '</w:txbxContent></wps:txbx><wps:bodyPr rot="0" wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" '
            'anchor="t" anchorCtr="0" upright="1"><a:noAutofit/></wps:bodyPr></wps:wsp></a:graphicData></a:graphic>')


def _vml_textbox(oid: int, x: float, y: float, w: float, h: float, z: int, runs_xml: str, line_h: float) -> str:
    """Khung chữ kiểu VML: Word mọi phiên bản (kể cả 2007) đều đọc được."""
    twips = max(20, int(round(line_h * 20)))
    return (f'<w:r {_NS} xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
            f'xmlns:w10="urn:schemas-microsoft-com:office:word"><w:pict>'
            f'<v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe">'
            f'<v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype>'
            f'<v:shape id="tb{oid}" o:spid="_x0000_s{oid}" type="#_x0000_t202" filled="f" stroked="f" '
            f'style="position:absolute;margin-left:{x:.2f}pt;margin-top:{y:.2f}pt;width:{w:.2f}pt;height:{h:.2f}pt;'
            f'z-index:{z};mso-wrap-style:none;mso-position-horizontal-relative:page;'
            f'mso-position-vertical-relative:page;v-text-anchor:top">'
            f'<v:textbox inset="0,0,0,0"><w:txbxContent><w:p><w:pPr><w:spacing w:before="0" w:after="0" '
            f'w:line="{twips}" w:lineRule="exact"/><w:ind w:left="0" w:right="0"/></w:pPr>{runs_xml}</w:p>'
            f'</w:txbxContent></v:textbox><w10:wrap anchorx="page" anchory="page"/></v:shape></w:pict></w:r>')


_OK_SEP = set(",.:;()-–/%'\"“”‘’!?&+")


def _split_junk(spans: list, page=None) -> list:
    """OCR đọc dính chữ in với nét viết tay ở giữa thành một từ ("ngày.Øtháng" = "ngày" + số viết tay + "tháng"):
    tách tại ký tự lạ thành các mẩu riêng (khung chia theo số ký tự) để chữ in vẫn là chữ, phần lạ giữ trên hình."""
    def odd(c: str) -> bool:      # ký tự không phải chữ / số Việt-Latin, dấu cách hay dấu câu thường gặp ("Ø", "®", "{")
        if c.isspace() or c in _OK_SEP or c.isdigit():
            return False
        if c.isalpha():
            base = unicodedata.normalize("NFD", c)[0].lower()
            return not ("a" <= base <= "z" or base == "đ")
        return True

    out = []
    for s in spans:
        t = s["text"]
        if not any(odd(c) for c in t):
            out.append(s)
            continue
        # mẩu: chữ / số liền nhau; phần còn lại (ký tự lạ + dấu câu dính quanh nó) là một mẩu riêng
        pieces, cur, kind = [], "", None
        for c in t:
            k = "w" if c.isalnum() and not odd(c) else "j"
            if cur and k != kind:
                pieces.append((cur, kind))
                cur = ""
            cur += c
            kind = k
        if cur:
            pieces.append((cur, kind))
        words = [p for p, k in pieces if k == "w" and sum(ch.isalpha() for ch in p) >= 2]
        if not words:
            out.append(s)
            continue
        x0, y0, x1, y1 = s["bbox"]
        n = max(1, len(t))
        cuts, pos = [x0], 0
        for p, _k in pieces:
            pos += len(p)
            cuts.append(x0 + (x1 - x0) * pos / n)
        if page is not None:      # dời chỗ cắt về khe trống gần nhất giữa hai mẩu (chia theo số ký tự chỉ là ước lượng)
            for i in range(1, len(cuts) - 1):
                lo = cuts[i] - 0.5 * (cuts[i] - cuts[i - 1])
                hi = cuts[i] + 0.5 * (cuts[i + 1] - cuts[i])
                g = _ink_gap(page, lo, hi, y0, y1, cuts[i])
                if g is not None:
                    cuts[i] = g
        for i, (p, k) in enumerate(pieces):
            a_, b_ = cuts[i], cuts[i + 1]
            if not p.strip():
                continue
            q = dict(s)
            q["text"] = p
            q["bbox"] = (a_, y0, b_, y1)
            q["origin"] = (a_, s["origin"][1])
            out.append(q)
    return out


def _ink_gap(page, lo: float, hi: float, y0: float, y1: float, near: float):
    """Cột trống (không có mực) trong khoảng [lo, hi] gần near nhất, theo điểm; None nếu không có."""
    import numpy as np
    _ink_rows(page, pymupdf.Rect(lo, y0, hi, y1))           # nạp ảnh trang vào bộ nhớ đệm
    arr, k = _ROWS_CACHE[(id(page.parent), page.number)]
    X0, X1 = max(0, int(lo * k)), min(arr.shape[1], int(hi * k) + 1)
    Y0, Y1 = max(0, int(y0 * k)), min(arr.shape[0], int(y1 * k) + 1)
    if X1 - X0 < 2 or Y1 - Y0 < 2:
        return None
    empty = ~(arr[Y0:Y1, X0:X1] < 160).any(axis=0)
    idx = np.nonzero(empty)[0]
    if len(idx) == 0:
        return None
    best = idx[np.argmin(np.abs((X0 + idx) / k - near))]
    return (X0 + best + 0.5) / k


def _fix_tall_words(spans: list) -> None:
    """Tesseract đôi khi gộp hai dòng (bản scan hơi nghiêng): khung các từ cao gấp đôi, chồng lên dòng bên dưới / trên.
    Thu khung từ đó lại về phía không có dòng chữ khác, đặt lại đường chân chữ và cỡ chữ cho đúng."""
    words = [s for s in spans if s["text"].strip()]
    if len(words) < 5:
        return
    hs = sorted(s["bbox"][3] - s["bbox"][1] for s in words)
    med = hs[len(hs) // 2]
    if med <= 0:
        return
    normal = [s for s in words if s["bbox"][3] - s["bbox"][1] <= 1.35 * med]
    for s in words:
        x0, y0, x1, y1 = s["bbox"]
        h = y1 - y0
        if h <= 1.5 * med:
            continue
        cy = (y0 + y1) / 2
        top, bot = y0, y1
        for q in normal:
            qx0, qy0, qx1, qy1 = q["bbox"]
            if min(x1, qx1) - max(x0, qx0) <= 1 or qy1 <= y0 or qy0 >= y1:
                continue
            if (qy0 + qy1) / 2 > cy:
                bot = min(bot, qy0 + 0.15 * (qy1 - qy0))
            else:
                top = max(top, qy1 - 0.15 * (qy1 - qy0))
        if bot - top < 0.6 * med or (top, bot) == (y0, y1):
            continue
        k = (bot - top) / h
        s["bbox"] = (x0, top, x1, bot)
        s["origin"] = (s["origin"][0], bot - 0.2 * (bot - top))
        s["size"] = s["size"] * k


_BULLET_MISREAD = set("se0o°*«»©®•·")


def _fix_bullet(page, row: list) -> None:
    """Dấu đầu dòng "•" (chấm tròn đặc) OCR hay đọc thành "s", "e", "o", "*": mẩu một ký tự đứng đầu dòng, cách chữ sau
    một khoảng, mực là một chấm tròn đặc nhỏ hơn chữ → ghi lại đúng là "•"."""
    if len(row) < 2:
        return
    s = row[0]
    tx = s["text"].strip()
    if len(tx) != 1 or tx not in _BULLET_MISREAD:
        return
    b = pymupdf.Rect(s["bbox"])
    if pymupdf.Rect(row[1]["bbox"]).x0 - b.x1 < 0.25 * s["size"]:
        return
    try:
        import numpy as np
        pix = page.get_pixmap(dpi=200, clip=b + (-1, -1, 1, 1), colorspace=pymupdf.csGRAY)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width] < 128
    except Exception:
        return
    ys, xs = np.nonzero(a)
    if len(ys) < 6:
        return
    h, w = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    fill = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1].mean()
    if 0.65 <= w / h <= 1.5 and fill >= 0.6 and h * 72 / 200 < 0.6 * s["size"]:
        s["text"] = s["text"].replace(tx, "•")


def _lines(page, ocr: bool = False) -> list:
    """Các dòng chữ ngang nhìn thấy được: [(khung, [span...])].
    ocr: trang bản scan đã OCR, lấy cả lớp chữ ẩn (chữ nhìn thấy nằm trong ảnh)."""
    out = []
    d = tools.text_dict(page)
    rows = []
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            dx, dy = ln.get("dir", (1, 0))
            if abs(dy) > 0.01 or dx < 0:
                continue
            rows.append([s for s in ln.get("spans", []) if s["text"].strip() and (ocr or s.get("alpha", 255) > 0)])
    if ocr:
        rows = [_split_junk(r, page) for r in rows]
        _fix_tall_words([s for r in rows for s in r])
        # bản scan: chữ đã soát lỗi (ghi sau, nằm khối riêng) nhập lại vào dòng OCR cùng đường chân chữ ngay bên cạnh
        rows = [r for r in rows if r]
        # lặp tới khi không gộp thêm được: mẩu đã gộp với nhau ("hữu" + "tại"…) còn gộp tiếp vào dòng dài bên cạnh
        for _round in range(6):
            changed = False
            for r in sorted(rows, key=len):
                if not r:
                    continue
                rb = pymupdf.Rect(r[0]["bbox"])
                for sp in r[1:]:
                    rb |= pymupdf.Rect(sp["bbox"])
                sz = max(sp["size"] for sp in r)
                best, gap = None, None
                for q in rows:
                    if q is r or not q or len(q) < len(r):
                        continue
                    if abs(q[0]["origin"][1] - r[0]["origin"][1]) > 0.25 * max(sz, q[0]["size"]):
                        continue
                    if any(min(rb.x1, s2["bbox"][2]) - max(rb.x0, s2["bbox"][0]) > 1 for s2 in q):
                        continue
                    g = min(min(abs(rb.x0 - s2["bbox"][2]), abs(s2["bbox"][0] - rb.x1)) for s2 in q)
                    if g <= 2 * sz and (gap is None or g < gap):
                        best, gap = q, g
                if best is not None:
                    best.extend(r)
                    best.sort(key=lambda s2: s2["bbox"][0])
                    r.clear()
                    changed = True
            rows = [r for r in rows if r]
            if not changed:
                break
        rows = [r for r in rows if r]
        for r in rows:
            _fix_bullet(page, r)
    for spans in rows:
        # khoảng trống lớn giữa hai mẩu chữ (cột, ô của bảng): tách thành khung riêng để mỗi phần đứng đúng chỗ
        groups: list[list] = []
        # cỡ chữ của dòng (dấu phẩy, dấu chấm OCR báo cỡ rất nhỏ: không lấy cỡ của riêng mẩu đó)
        row_sz = statistics.median(sp["size"] for sp in spans) if spans else 10.0
        lim = (1.5 if ocr else 1.2) * row_sz
        for sp in spans:
            if groups and pymupdf.Rect(sp["bbox"]).x0 - pymupdf.Rect(groups[-1][-1]["bbox"]).x1 <= max(lim, 1.2 * sp["size"]):
                groups[-1].append(sp)
            else:
                groups.append([sp])
        for g in groups:
            r = pymupdf.Rect(g[0]["bbox"])
            for sp in g[1:]:
                r |= pymupdf.Rect(sp["bbox"])
            out.append((r, g))
    return out


# ------------------------------------------------------------------ bản scan đã OCR
OCR_FONT = "Times New Roman"       # văn bản tiếng Việt (hành chính, hợp đồng) gần như luôn dùng Times New Roman
_JUNK = set("®©{}|~^¦¬<>")


def _ocr_text_ok(text: str) -> bool:
    """Dòng OCR có phải chữ thật không (bỏ các dòng rác OCR đọc nhầm từ hoa văn, nét kẻ, chữ ký: "6® 5® 6®", "-")."""
    t = "".join(text.split())
    al = sum(ch.isalnum() for ch in t)
    if al < 2 or al / len(t) < 0.6:
        return False
    return not (any(ch in _JUNK for ch in t) and al / len(t) < 0.85)


def _ocr_word_ok(word: str) -> bool:
    """Một từ OCR có phải chữ thật không (từ một ký tự như "A", "9", "ở" vẫn là chữ thật)."""
    t = word.strip()
    al = sum(ch.isalnum() for ch in t)
    return bool(al) and not any(ch in _JUNK for ch in t) and al / len(t) >= 0.5


def _ink_reader(page, dpi: int = 150):
    """Hàm đo mực trong một khung trên ảnh trang: (độ dày nét trung bình, độ đậm màu của mực).
    Nét dày hơn hẳn: chữ đậm. Mực có màu (xanh, đỏ, tím): chữ ký, chữ viết tay, con dấu, không phải chữ in."""
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    k, W, H, st = dpi / 72, pix.width, pix.height, pix.stride
    try:
        import numpy as np
        arr = np.frombuffer(pix.samples, np.uint8).reshape(H, st)[:, :W * 3].reshape(H, W, 3)
    except Exception:
        arr = None
    buf = pix.samples

    def ink(r) -> tuple[float, float]:
        x0, y0 = max(0, int(r.x0 * k)), max(0, int(r.y0 * k))
        x1, y1 = min(W, int(r.x1 * k) + 1), min(H, int(r.y1 * k) + 1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return 0.0, 0.0
        if arr is not None:
            box = arr[y0:y1, x0:x1].astype(np.int16)
            lo, hi = box.min(axis=2), box.max(axis=2)
            on = lo < 140
            dark = int(on.sum())
            runs = int(on[:, 0].sum()) + int((on[:, 1:] & ~on[:, :-1]).sum())
            chroma = float((hi - lo)[on].mean()) if dark else 0.0
            # mực xanh nhạt (bút bi) phần lớn không đủ tối để tính là "mực": đếm thêm điểm có màu rõ
            colored = int((((hi - lo) > 40) & (lo < 200)).sum())
            if colored >= 8 and colored > 0.8 * dark:
                chroma = max(chroma, 100.0)
        else:
            dark = runs = 0
            csum = 0
            for y in range(y0, y1):
                prev = False
                for x in range(x0, x1):
                    o = y * st + x * 3
                    px = buf[o:o + 3]
                    cur = min(px) < 140
                    if cur:
                        dark += 1
                        runs += not prev
                        csum += max(px) - min(px)
                    prev = cur
            chroma = csum / dark if dark else 0.0
        return (dark / runs if runs else 0.0), chroma

    return ink


_DESC = set("gjpqyQ,;()[]{}")


def hand_written(page, rows: list, ink=None) -> set:
    """Nhận chữ viết tay, chữ ký trên bản scan đã OCR (mực xanh, đỏ, tím hay mực đen). rows: các dòng OCR [[span...]].
    Trả về id các span viết tay. Một từ là viết tay khi:
      - mực có màu (bút bi xanh, đỏ, tím); hoặc
      - OCR đọc ra chữ không thành tiếng Việt VÀ từ đó không nằm đúng hàng chữ in (đứng riêng, cao / thấp bất thường,
        chân chữ / đầu chữ lệch khỏi hàng chữ in bên cạnh) hoặc nét mực nhạt hơn hẳn chữ in; hoặc
      - nằm trong dòng OCR mà phần lớn các từ là viết tay (dòng viết tay: "Tôi đã đọc và đồng ý").
    Chữ in OCR đọc sai (mất dấu, nhầm chữ) nằm đúng hàng chữ in nên vẫn giữ là chữ.
    "Chữ in" để so: từ đúng chính tả, cao gần bằng cỡ chữ thường của trang, trong dòng có ít nhất 3 từ như vậy."""
    if ink is None:
        ink = _ink_reader(page)
    lines = []
    for row in rows:
        ws = []
        for s in row:
            t = s["text"].strip()
            if not t:
                continue
            r = pymupdf.Rect(s["bbox"])
            top, bot, core = _ink_rows(page, r)
            if top is None:
                continue
            col = ink(r)[1]
            ws.append({"s": s, "t": t, "x0": r.x0, "x1": r.x1, "top": top, "bot": bot, "col": col, "core": core,
                       "punct": not any(c.isalnum() for c in t),
                       "ok": col <= 30 and _vi_word_ok(t)})
        if ws:
            lines.append(ws)
    words = [w for ws in lines for w in ws]
    from collections import Counter
    seen = Counter(p.strip(",.:;()\"'-").lower() for w in words for p in w["t"].split())
    oks = sorted(w["bot"] - w["top"] for w in words if w["ok"] and sum(c.isalpha() for c in w["t"]) >= 2)
    if len(oks) < 5:
        return {id(w["s"]) for w in words if w["col"] > 45}
    med = oks[len(oks) // 2] or 1.0
    typed_rows = []
    for ws in lines:
        typed = [w for w in ws if w["ok"] and sum(c.isalpha() for c in w["t"]) >= 2
                 and 0.6 <= (w["bot"] - w["top"]) / med <= 1.5]
        typed_rows.append(typed)
    cores = sorted(w["core"] for ty in typed_rows for w in ty)
    # mực nhạt hơn hẳn chữ in của trang (bút bi đen / xanh đen thường nhạt hơn mực in laser)
    light_at = max(cores[int(0.9 * (len(cores) - 1))] + 25, 75) if cores else 255

    def light(w) -> bool:
        return w["core"] > light_at and any(c.isalpha() for c in w["t"])
    refs = []
    for ty in typed_rows:
        ty = [w for w in ty if not light(w)]
        if len(ty) >= 3:
            refs += ty
    ref_ids = {id(w) for w in refs}
    out = set()
    for ws in lines:
        hits = 0
        # dòng từ 3 chữ trở lên, gần như mọi chữ là tiếng thật: chữ in (tiêu đề in nhạt màu), không xét độ nhạt
        clean = [w for w in ws if not w["punct"]]
        unreal = sum(not _real_word(w["t"], seen) for w in clean if any(c.isalpha() for c in w["t"]))
        printed_row = len(clean) >= 3 and unreal <= max(1, 0.2 * len(clean))
        for w in ws:
            if w["col"] > 45:
                out.add(id(w["s"]))
                hits += 1
                continue
            if w["punct"] or id(w) in ref_ids:
                continue
            near = [q for q in refs if abs(q["bot"] - w["bot"]) < 0.8 * med and
                    min(abs(q["x0"] - w["x1"]), abs(w["x0"] - q["x1"])) < 6 * med]
            h = (w["bot"] - w["top"]) / med
            if not near:
                odd, alone = True, True
            else:
                alone = False
                base = statistics.median(q["bot"] for q in near)
                top = statistics.median(q["top"] for q in near)
                bdev = (w["bot"] - base) / med
                if any(c in _DESC for c in w["t"]):
                    bdev = min(0.0, bdev)
                odd = h > 1.9 or h < 0.3 or abs(bdev) > 0.45 or (top - w["top"]) / med > 0.9
            if (not w["ok"] and (odd or light(w))) or (light(w) and not printed_row and not _real_word(w["t"], seen)) or \
                    (alone and w["core"] > light_at and not printed_row):
                out.add(id(w["s"]))
                hits += 1
        words_n = [w for w in ws if not w["punct"]]
        lights = sum(light(w) for w in words_n)
        gib_row = any(not w["ok"] for w in words_n)      # dòng toàn chữ đúng chính tả: chữ in (tiêu đề in nhạt)
        if words_n and gib_row and (lights >= max(2, 0.6 * len(words_n)) or
                        (hits >= max(1, 0.5 * len(words_n)) and not any(id(w) in ref_ids for w in ws))):
            out.update(id(w["s"]) for w in words_n)       # dòng viết tay: cả dòng
    return out


def _real_word(t: str, seen=None) -> bool:
    """Chữ chắc chắn là tiếng Việt thật: mọi tiếng đúng chính tả chặt VÀ là tiếng thông dụng hoặc gặp lại trong trang
    ("NGHĨA", "Phúc", "đồng"); không phải "Ne", "mee", "Nye" (OCR đọc nét viết tay ra chữ ngẫu nhiên)."""
    from . import ocrfix as F
    parts = [p.strip(",.:;()\"'-") for p in t.split()]
    parts = [p for p in parts if p]
    if not parts or not all(p.isalpha() for p in parts):
        return False
    return all(F.word_ok_strict(p) and (p.lower() in F.COMMON or (seen is not None and seen[p.lower()] >= 2))
               for p in parts)


_ROWS_CACHE: dict = {}


def _ink_rows(page, r):
    import numpy as np
    """Hàng điểm mực trên cùng / dưới cùng (điểm) trong khung r: khung mực thật của từ."""
    key = (id(page.parent), page.number)
    got = _ROWS_CACHE.get(key)
    if got is None:
        pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
        if len(_ROWS_CACHE) > 4:
            _ROWS_CACHE.clear()
        got = _ROWS_CACHE[key] = (arr, 150 / 72)
    arr, k = got
    x0, y0 = max(0, int(r.x0 * k)), max(0, int(r.y0 * k))
    x1, y1 = min(arr.shape[1], int(r.x1 * k) + 1), min(arr.shape[0], int(r.y1 * k) + 1)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None, None, 0.0
    box = arr[y0:y1, x0:x1]
    on = box < 160
    idx = on.any(axis=1).nonzero()[0]
    if len(idx) == 0:
        return None, None, 0.0
    core = float(np.percentile(box[on], 5))          # điểm đậm nhất của nét: mực in laser đặc, bút bi nhạt hơn
    return (y0 + idx[0]) / k, (y0 + idx[-1] + 1) / k, core


def _vi_word_ok(word: str) -> bool:
    """Từ có chữ cái tiếng Việt (có dấu) phải ghép được từ các tiếng hợp lệ; OCR đọc nhầm chữ viết tay hay ra "thrē".
    Một chữ cái đứng riêng (đơn vị tiền "40.000.000đ", "Đ") không xét."""
    for tok in re.findall(r"[^\W\d_]+", tools.vi_fix_spaces(word)):
        if len(tok) > 1 and not (tok.isupper() and len(tok) <= 4) and any(ord(c) > 127 for c in tok) \
                and not tools._vi_syllable(tok.lower()):          # chữ viết tắt in hoa ("VNĐ", "TĐ") không xét
            return False
    return True


def _ocr_lines(page, lines: list) -> list:
    """Chuẩn bị các dòng chữ OCR để đặt vào Word cho gọn và đều:
    - bỏ dòng rác và dòng OCR đọc trùng (chồng lên nhau), các chỗ đó giữ nguyên trên ảnh nền;
    - chèn dấu cách OCR bỏ sót giữa hai tiếng ("Tựdo" → "Tự do");
    - cỡ chữ: thân bài dùng chung một cỡ (đo theo bề rộng dòng), tiêu đề to hơn hẳn thì giữ cỡ riêng;
    - chữ đậm: đo độ dày nét chữ trên ảnh scan.
    Trả về [(khung, [span...], [(chữ, đậm)...], cỡ chữ)]."""
    ink = _ink_reader(page)
    sizes = [s["size"] for _r, spans in lines for s in spans if s["text"].strip()]
    med_size = statistics.median(sizes) if sizes else 0.0
    measured: dict[int, tuple[float, float]] = {}

    def ink_of(s):
        if id(s) not in measured:
            measured[id(s)] = ink(pymupdf.Rect(s["bbox"]))
        return measured[id(s)]

    hand = hand_written(page, [spans for _r, spans in lines], ink)

    def handwritten(s) -> bool:
        """Chữ ký, chữ viết tay, con dấu (xem hand_written)."""
        return id(s) in hand

    for _r, spans in lines:
        for s in spans:            # ký tự rác dính ở đầu / cuối từ ("{thang", "Bên|"): bỏ ký tự đó, giữ từ
            t = s["text"]
            u = t.strip().strip("".join(_JUNK))
            if u and u != t.strip() and not any(ch in _JUNK for ch in u) and sum(c.isalpha() for c in u) >= 2:
                s["text"] = u
    kept = []
    for _r, spans in lines:
        # từ rác (chữ viết tay, con dấu, hoa văn OCR đọc nhầm) giữ lại trên ảnh nền: tách dòng thành các đoạn chữ thật
        parts, cur = [], []
        for s in spans:
            if not s["text"].strip():
                continue
            punct = all(ch in ",.:;)(-–—/" for ch in s["text"].strip())
            # dấu câu giữ làm chữ, trừ nét bút màu OCR đọc thành dấu (vòng khoanh số mục đọc thành ")")
            if (punct and not (handwritten(s) and ink_of(s)[1] > 45)) or (_ocr_word_ok(s["text"]) and not handwritten(s)):
                cur.append(s)
            elif cur:
                parts.append(cur)
                cur = []
        if cur:
            parts.append(cur)
        for words in parts:
            text = " ".join(s["text"] for s in words)
            if not _ocr_text_ok(text):
                continue
            w1 = text.strip()
            if w1.isalpha() and len(w1) <= 3 and w1.islower() and not tools._vi_syllable(w1):
                continue                         # mẩu lẻ OCR đọc từ nét viết tay ("uv"): giữ trên hình
            r = pymupdf.Rect(words[0]["bbox"])
            for s in words[1:]:
                r |= pymupdf.Rect(s["bbox"])
            if any((r & q).get_area() > 0.5 * min(r.get_area(), q.get_area()) for q, *_ in kept):
                continue                         # OCR đọc trùng một dòng hai lần: giữ lần đầu
            kept.append((r, words))
    if not kept:
        return []
    mf = _metric_font(OCR_FONT, False, False)
    info = []
    for r, words in kept:
        texts = [tools.vi_fix_spaces(" ".join(s["text"].split())) for s in words]
        # nét bút màu gạch ngang qua chữ in: OCR đọc chỗ nét bút đè thành dấu "-" dính chữ ("-Bên-A."). Nét bút đã giữ
        # làm hình đè lên chữ, chữ trong Word bỏ các dấu "-" đó
        for j, s in enumerate(words):
            if "-" in texts[j]:
                try:
                    col = ink_of(s)[1]
                except Exception:
                    col = 0.0
                if col > 10:
                    fixed = re.sub(r"(?<=\w)-(?=\w)", " ", texts[j])
                    fixed = re.sub(r"^-+(?=\w)", "", fixed)
                    texts[j] = fixed or texts[j]
        sw = [ink_of(s)[0] for s in words]
        text = " ".join(texts)
        fit = r.width / max(0.1, _text_width(mf, text, 1.0))
        tess = statistics.median(s["size"] for s in words)
        info.append({"texts": texts, "sw": sw, "fit": fit, "tess": tess, "len": len(text)})
    # cỡ chữ thân bài: theo các dòng dài (bề rộng đo được đáng tin)
    longs = [d["fit"] for d in info if d["len"] >= 20] or [d["fit"] for d in info]
    body = statistics.median(longs)
    tess_med = statistics.median(d["tess"] for d in info)
    letters = [w for d in info for w, t in zip(d["sw"], d["texts"]) if w and sum(c.isalpha() for c in t) >= 2]
    med_sw = statistics.median(letters) if letters else 0.0
    out = []
    for (r, words), d in zip(kept, info):
        if d["len"] >= 12:
            size = body if 0.8 * body <= d["fit"] <= 1.25 * body else d["fit"]
        else:              # dòng ngắn: bề rộng không đủ tin, chỉ tiêu đề to hẳn mới giữ cỡ riêng
            size = d["fit"] if d["tess"] > 1.35 * tess_med and d["fit"] > body else body
        size = max(4.0, min(round(size * 2) / 2, 72.0))
        # chỉ xét từ có chữ cái (dãy số nét dày hơn chữ thường, dễ bị nhầm là chữ đậm)
        ws = [w for w, t in zip(d["sw"], d["texts"]) if w and sum(c.isalpha() for c in t) >= 2]
        line_bold = bool(med_sw and ws and statistics.median(ws) > 1.15 * med_sw)
        styled = []
        for t, w in zip(d["texts"], d["sw"]):
            b = line_bold or bool(med_sw and w > 1.35 * med_sw and sum(c.isalpha() for c in t) >= 2)
            styled.append((t, b))
        out.append((r, words, styled, size))
    return out


def _ocr_runs(styled: list, size: float, width: float, s: float) -> str:
    """Một dòng chữ OCR thành các đoạn chữ Word: cùng phông, cùng cỡ; gộp các từ liền nhau cùng kiểu (đậm / thường);
    cả dòng giãn cùng một tỉ lệ cho vừa đúng bề rộng dòng trên bản scan."""
    groups: list[list] = []
    for t, b in styled:
        if groups and groups[-1][1] == b:
            groups[-1][0] += " " + t
        else:
            groups.append([(" " if groups else "") + t, b])
    hp = max(2, int(round(size * s * 2)))
    have = sum(_text_width(_metric_font(OCR_FONT, b, False), t, hp / 2) for t, b in groups)
    k = width * s / have if have > 1 else 1.0
    scale = 100 if abs(k - 1) <= 0.03 else int(round(max(0.6, min(1.6, k)) * 100))
    return "".join(_run_xml(t, OCR_FONT, hp, b, False, "000000", scale) for t, b in groups)


def _background(doc, pno: int, lines: list, dpi: int, ocr: bool = False) -> tuple[bytes, str]:
    """Ảnh trang không có những dòng chữ sẽ đặt lại thành khung chữ.
    ocr: bản scan đã OCR, chữ nhìn thấy nằm trong ảnh: tô trắng chỗ các dòng chữ trên ảnh nền để Word chỉ còn chữ thật
    (không chồng hai lớp chữ); hình, con dấu, chữ ký ngoài các dòng chữ vẫn giữ."""
    tmp = pymupdf.open()
    tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    pg = tmp[0]
    for r, spans in lines:
        for s in spans:
            sb = pymupdf.Rect(s["bbox"])
            if ocr:
                # khung OCR thường sát thân chữ: nới lên trên cho hết dấu thanh / dấu mũ tiếng Việt, xuống dưới cho hết
                # chân chữ (g, y, p); phần nới có chạm dòng bên cạnh cũng không sao vì dòng đó cũng thành chữ thật
                pg.add_redact_annot(sb + (-1.5, -0.45 * s["size"], 1.5, 0.25 * s["size"]), fill=(1, 1, 1),
                                    cross_out=False)
                continue
            o = pymupdf.Point(s["origin"])
            band = pymupdf.Rect(sb.x0 + 0.2, o.y - 0.5 * s["size"], sb.x1 - 0.2, o.y - 0.2 * s["size"])
            pg.add_redact_annot(band if not band.is_empty else sb, fill=False, cross_out=False)
    if lines:
        pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS if ocr else pymupdf.PDF_REDACT_IMAGE_NONE,
                            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    rect = pg.rect
    z = dpi / 72
    # Ảnh nền theo đúng DPI người dùng chọn (tới 1200). Chỉ chặn khi một trang vượt MAX_PIXELS (≈ A4 ở 1200 DPI) để app
    # không hết bộ nhớ lúc dựng ảnh (khổ lớn như A3, A2 ở DPI cao). DPI cao làm file Word nặng, Word mở chậm.
    z = min(z, (MAX_PIXELS / max(1.0, rect.width * rect.height)) ** 0.5)
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
    return pix.tobytes("jpeg", jpg_quality=90), "jpeg"


def _components(mask) -> list:
    """Các vùng liền nhau của mặt nạ (numpy bool 2 chiều): [(y0, x0, y1, x1, [(y, xa, xb)...])] (theo từng đoạn ngang)."""
    import numpy as np
    H, W = mask.shape
    parent: list[int] = []

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    runs = []                      # (y, xa, xb)
    prev: list[tuple[int, int, int]] = []
    pad = np.zeros((H, W + 2), np.int8)
    pad[:, 1:-1] = mask
    d = np.diff(pad, axis=1)
    for y in range(H):
        st = np.flatnonzero(d[y] == 1)
        en = np.flatnonzero(d[y] == -1)
        cur = []
        j = 0
        for xa, xb in zip(st.tolist(), en.tolist()):
            rid = len(runs)
            runs.append((y, xa, xb))
            parent.append(rid)
            while j < len(prev) and prev[j][1] < xa:     # đoạn trên kết thúc trước đoạn này: bỏ qua (nối 4 hướng)
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < xb:
                ra, rb = find(rid), find(prev[k][2])
                if ra != rb:
                    parent[ra] = rb
                k += 1
            cur.append((xa, xb, rid))
        prev = cur
    groups: dict[int, list] = {}
    for rid, rn in enumerate(runs):
        groups.setdefault(find(rid), []).append(rn)
    out = []
    for rs in groups.values():
        out.append((min(r[0] for r in rs), min(r[1] for r in rs), max(r[0] for r in rs) + 1, max(r[2] for r in rs), rs))
    return out


def _ocr_pictures(page, spans_all: list, kept_ids: set, dpi: int) -> list:
    """Bản scan đã OCR: phần mực KHÔNG thành chữ trong Word (chữ ký, chữ viết tay, con dấu, số / dấu OCR không đọc
    được, đường kẻ...) tách thành từng hình nhỏ nền trong suốt, mỗi chữ / cụm nét một hình, đặt đúng chỗ.
    Không còn ảnh nền cả trang: không còn vệt xám của bản scan, không còn mẩu chữ bị tô trắng dở. Đốm bụi nhỏ bỏ đi.
    Trả về [(khung trên trang, ảnh PNG)]."""
    import numpy as np
    A = 100                                    # độ phân giải dò mực (1 điểm ảnh ≈ 0,72 pt)
    k = A / 72
    pix = page.get_pixmap(dpi=A, colorspace=pymupdf.csRGB, alpha=False)
    H, W = pix.height, pix.width
    arr = np.frombuffer(pix.samples, np.uint8).reshape(H, pix.stride)[:, :W * 3].reshape(H, W, 3).astype(np.int16)
    lo, hi = arr.min(axis=2), arr.max(axis=2)
    ink = (lo < 150) | (((hi - lo) > 30) & (lo < 225))      # mực đen + mực màu nhạt (bút bi xanh)
    # ký hiệu OCR thấy mà không thành chữ (dấu đầu dòng "+", "➢" in nét mảnh, nhạt): nhận cả mực xám nhạt trong khung đó,
    # không thì bị coi là đốm bụi và mất
    for s in spans_all:
        tx = s["text"].strip()
        if id(s) in kept_ids or not tx or len(tx) > 2 or any(c.isalnum() for c in tx):
            continue
        b = pymupdf.Rect(s["bbox"])
        y0, y1 = int(max(0, b.y0 * k)), int(min(H, b.y1 * k + 1))
        x0, x1 = int(max(0, b.x0 * k)), int(min(W, b.x1 * k + 1))
        if y1 > y0 and x1 > x0:
            ink[y0:y1, x0:x1] |= lo[y0:y1, x0:x1] < 205
    # mỗi điểm mực thuộc về từ OCR gần nhất (khung nới lên cho dấu thanh, xuống cho chân chữ); từ đó thành chữ trong
    # Word thì điểm mực bỏ đi, không thì giữ làm hình. Hai dòng sát nhau: điểm thuộc dòng gần hơn (không tô lẹm dòng kia)
    # OCR đọc trùng một dòng hai lần (bản trùng không thành chữ): mực của bản trùng cũng là của dòng đã thành chữ
    kept_r = [pymupdf.Rect(s["bbox"]) for s in spans_all if id(s) in kept_ids]
    kept_ids = set(kept_ids)
    for s in spans_all:
        if id(s) not in kept_ids:
            b = pymupdf.Rect(s["bbox"])
            if any((b & q).get_area() > 0.5 * b.get_area() for q in kept_r if q.intersects(b)):
                kept_ids.add(id(s))
    dist = np.full((H, W), np.inf, np.float32)
    own_kept = np.zeros((H, W), bool)
    ys = np.arange(H, dtype=np.float32)[:, None] / k
    xs = np.arange(W, dtype=np.float32)[None, :] / k
    def accent_like(s) -> bool:
        """Mẩu chữ lẻ không thành chữ nằm ngay trên một chữ đã thành chữ (OCR đọc dấu thanh "̀" thành ";", ".", "Ñ")."""
        tx = s["text"].strip()
        if id(s) in kept_ids or len(tx) > 1 or tx.isdigit():
            return False
        b = pymupdf.Rect(s["bbox"])
        cy = (b.y0 + b.y1) / 2
        return any(min(b.x1, q.x1) - max(b.x0, q.x0) > 0.3 * b.width and q.y0 - 0.6 * q.height < cy < q.y0 + 0.35 * q.height
                   for q in kept_r)
    for s in spans_all:
        if accent_like(s):
            continue        # mực đó là dấu của chữ bên dưới
        b = pymupdf.Rect(s["bbox"])
        sz = max(4.0, s["size"])
        x0, x1 = int(max(0, (b.x0 - 1.5) * k)), int(min(W, (b.x1 + 1.5) * k + 1))
        y0, y1 = int(max(0, (b.y0 - 0.45 * sz) * k)), int(min(H, (b.y1 + 0.25 * sz) * k + 1))
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = ys[y0:y1], xs[:, x0:x1]
        d = np.maximum(np.maximum(b.y0 - yy, 0), np.maximum(yy - b.y1, 0)) + \
            np.maximum(np.maximum(b.x0 - xx, 0), np.maximum(xx - b.x1, 0))
        sub = dist[y0:y1, x0:x1]
        better = d < sub
        sub[better] = d[better]
        own_kept[y0:y1, x0:x1][better] = id(s) in kept_ids
    # nét nghiêng của chữ in nghiêng ("1" của "172A") thò ra ngoài khung OCR: mực đen chưa thuộc từ nào, sát hai bên
    # một từ đã thành chữ và DÍNH LIỀN với nét của từ đó (lan dần từ nét chữ) cũng là của từ đó. Ký hiệu đứng riêng
    # (dấu đầu dòng "+", "•") và mực màu (số viết tay sát chữ) vẫn giữ làm hình
    neutral = ink & ((hi - lo) <= 30)
    zone = np.zeros((H, W), bool)
    for s in spans_all:
        if id(s) not in kept_ids:
            continue
        b = pymupdf.Rect(s["bbox"])
        mx = 0.35 * max(4.0, s["size"])
        y0, y1 = int(max(0, b.y0 * k)), int(min(H, b.y1 * k + 1))
        for xa, xb in ((b.x0 - mx, b.x0 - 1.5), (b.x1 + 1.5, b.x1 + mx)):
            xa, xb = int(max(0, xa * k)), int(min(W, xb * k + 1))
            if xb > xa and y1 > y0:
                zone[y0:y1, xa:xb] = True
    zone &= neutral & np.isinf(dist)
    if zone.any():
        seed = ink & own_kept
        grown = np.zeros((H, W), bool)
        for _i in range(int(0.35 * 14 * k) + 2):
            d1 = seed | grown
            nb = d1.copy()
            nb[1:] |= d1[:-1]
            nb[:-1] |= d1[1:]
            nb[:, 1:] |= d1[:, :-1]
            nb[:, :-1] |= d1[:, 1:]
            new = nb & zone & ~grown
            if not new.any():
                break
            grown |= new
        own_kept |= grown
    # nét bút màu đè lên chữ in (vòng khoanh số mục, gạch ngang cả dòng, chữ viết tay chồng lên chữ): chữ in thành chữ
    # trong Word, còn nét bút vẫn giữ làm hình đè lên đúng chỗ như bản scan. Chữ in màu (tiêu đề đỏ) không bị nhân đôi:
    # chỉ tách khi phần lớn mực của từ đó là mực đen
    colored = ink & ((hi - lo) > 30)
    if colored.any():
        for s in spans_all:
            if id(s) not in kept_ids:
                continue
            b = pymupdf.Rect(s["bbox"])
            y0, y1 = int(max(0, b.y0 * k)), int(min(H, b.y1 * k + 1))
            x0, x1 = int(max(0, b.x0 * k)), int(min(W, b.x1 * k + 1))
            if y1 <= y0 or x1 <= x0:
                continue
            ci, cc = ink[y0:y1, x0:x1].sum(), colored[y0:y1, x0:x1].sum()
            if cc and cc < 0.5 * ci:
                own_kept[y0:y1, x0:x1] &= ~colored[y0:y1, x0:x1]
        # mực màu chưa thuộc chữ nào cũng không bao giờ bị nhận là nét của chữ in
        own_kept &= ~(colored & np.isinf(dist))
    keep = ink & ~own_kept
    if not keep.any():
        return []
    gone = ink & own_kept                      # mực của chữ đã thành chữ trong Word (nới 1 điểm: cả mép nét)
    g1 = gone.copy()
    g1[1:] |= gone[:-1]
    g1[:-1] |= gone[1:]
    g1[:, 1:] |= gone[:, :-1]
    g1[:, :-1] |= gone[:, 1:]
    gone = g1 & ~keep
    # gom nét thành từng chữ / cụm: các nét cách nhau dưới khoảng gap thì chung một hình
    sizes = [s["size"] for s in spans_all if id(s) in kept_ids] or [11.0]
    med = statistics.median(sizes)
    gx, gy = max(2, int(0.3 * med * k)), 1     # theo chiều dọc gần như không nới: hai dòng viết tay không dính nhau
    grow = keep.copy()
    for sh in range(1, gx + 1):
        grow[:, sh:] |= keep[:, :-sh]
        grow[:, :-sh] |= keep[:, sh:]
    g2 = grow.copy()
    for sh in range(1, gy + 1):
        g2[sh:] |= grow[:-sh]
        g2[:-sh] |= grow[sh:]
    hi_pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    HH, WW = hi_pix.height, hi_pix.width
    big = np.frombuffer(hi_pix.samples, np.uint8).reshape(HH, hi_pix.stride)[:, :WW * 3].reshape(HH, WW, 3)
    K = hi_pix.width / W                       # tỉ lệ ảnh nét / ảnh dò
    comps = _components(g2)
    # dấu thanh, dấu mũ viết tay tách khỏi chữ (chỉ nới dọc 1 điểm): gộp vào cụm ngay bên dưới
    small = med * k
    comps.sort(key=lambda c: -(c[2] - c[0]) * (c[3] - c[1]))      # cụm lớn trước, dấu nhỏ gộp vào sau
    merged = []
    for c in comps:
        y0, x0, y1, x1, rs = c
        if y1 - y0 < 0.5 * small and x1 - x0 < 0.9 * small:
            best = None
            for j, o in enumerate(merged):
                if o[1] < x1 + 1 and x0 < o[3] + 1 and 0 <= o[0] - y1 <= 0.6 * small and (o[2] - o[0]) >= 0.5 * small:
                    if best is None or o[0] < merged[best][0]:
                        best = j
            if best is not None:
                o = merged[best]
                merged[best] = (min(o[0], y0), min(o[1], x0), max(o[2], y1), max(o[3], x1), o[4] + rs)
                continue
        merged.append(c)
    out = []
    for y0, x0, y1, x1, rs in merged:
        comp = np.zeros((y1 - y0, x1 - x0), bool)
        for y, xa, xb in rs:
            comp[y - y0, xa - x0:xb - x0] = True
        own = comp & keep[y0:y1, x0:x1]
        n = int(own.sum())
        if n < 4 or (n < 10 and (y1 - y0) * (x1 - x0) < 40):
            continue                           # đốm bụi, chấm lẻ của bản scan
        # khung hình: sát phần mực, nới 1 điểm ảnh dò
        oy, ox = np.nonzero(own)
        ty0, ty1 = max(0, y0 + int(oy.min()) - 1), min(H, y0 + int(oy.max()) + 2)
        tx0, tx1 = max(0, x0 + int(ox.min()) - 1), min(W, x0 + int(ox.max()) + 2)
        # vùng được hiện: cả cụm (nét mảnh, nhạt ở mép cũng giữ), trừ chỗ mực của chữ đã thành chữ trong Word
        mg = comp[ty0 - y0:ty1 - y0, tx0 - x0:tx1 - x0] & ~gone[ty0:ty1, tx0:tx1]
        Y0, Y1 = int(ty0 * K), min(HH, int(ty1 * K) + 1)
        X0, X1 = int(tx0 * K), min(WW, int(tx1 * K) + 1)
        if Y1 - Y0 < 2 or X1 - X0 < 2:
            continue
        crop = big[Y0:Y1, X0:X1].astype(np.int16)
        iy = np.minimum(((np.arange(Y0, Y1) / K).astype(int) - ty0), mg.shape[0] - 1)
        ix = np.minimum(((np.arange(X0, X1) / K).astype(int) - tx0), mg.shape[1] - 1)
        allow = mg[iy[:, None], ix[None, :]]
        clo = crop.min(axis=2)
        area = (ty1 - ty0) * (tx1 - tx0)
        if area > 3000 and n > 0.35 * area:   # ảnh chụp / vùng tô đặc: giữ nguyên nền, không làm trong suốt
            alpha = np.where(allow, 255, 0)
        else:
            # giấy → trong suốt; mực → độ phủ theo độ tối, màu tính ngược để đặt lên giấy trắng ra đúng màu bản scan
            # (không bị nhạt đi): màu gốc p = a·c + (1 − a)·255  →  c = 255 − (255 − p) / a
            a = np.clip((245 - clo) / 110.0, 0.0, 1.0) * allow
            safe = np.maximum(a, 0.05)[:, :, None]
            crop = np.clip(255 - (255 - crop) / safe, 0, 255).astype(np.int16)
            alpha = (a * 255).astype(np.int16)
        rgba = np.dstack([crop, alpha]).astype(np.uint8)
        pm = pymupdf.Pixmap(pymupdf.csRGB, X1 - X0, Y1 - Y0, rgba.tobytes(), 1)
        rect = pymupdf.Rect(X0 / K / k, Y0 / K / k, X1 / K / k, Y1 / K / k)
        out.append((rect, pm.tobytes("png")))
    return out


def convert(doc, out: str, dpi: int = 200, progress=None, boxes: str = "wps") -> None:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.oxml import parse_xml
    from docx.shared import Pt

    wd = Document()
    for p in list(wd.paragraphs):
        p._element.getparent().remove(p._element)
    oid = 1
    n = doc.page_count
    for pno in range(n):
        page = doc[pno]
        if progress:
            progress(pno, n)
        rot = page.rotation
        ocr = rot == 0 and tools.is_ocr_page(page)     # bản scan đã OCR: dùng lớp chữ ẩn làm chữ thật trong Word
        lines = _lines(page, ocr) if rot == 0 else []  # trang bị xoay: giữ cả trang thành ảnh cho chắc đúng
        spans_all = [sp for _r, sps in lines for sp in sps if sp["text"].strip()] if ocr else []
        ocr_items = _ocr_lines(page, lines) if ocr else []
        pics = None
        if ocr:                                        # chỉ các dòng chữ thật mới tô trắng trên ảnh nền
            lines = [(r, words) for r, words, _st, _sz in ocr_items]
            try:      # phần mực không thành chữ: từng hình nhỏ riêng thay cho một ảnh nền cả trang
                pics = _ocr_pictures(page, spans_all, {id(sp) for _r, ws, _st, _sz in ocr_items for sp in ws}, dpi)
            except Exception:
                pics = None                            # (thiếu numpy...) dùng ảnh nền cả trang như cũ
        W, H = page.rect.width, page.rect.height
        s = min(1.0, WORD_MAX / max(W, H))
        sec = wd.sections[0] if pno == 0 else wd.add_section(WD_SECTION.NEW_PAGE)
        sec.page_width, sec.page_height = Pt(W * s), Pt(H * s)
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Pt(0)
        sec.header_distance = sec.footer_distance = Pt(0)
        para = wd.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing = Pt(1)
        z = 1
        if pics is None:
            img, _ext = _background(doc, pno, lines, dpi, ocr)
            rid, _image = wd.part.get_or_add_image(io.BytesIO(img))
            para._p.append(parse_xml(_anchor(oid, 0, 0, W * s, H * s, z, True, _picture(oid, rid, W * s, H * s))))
            oid += 1
        else:
            for pr, png in pics:
                rid, _image = wd.part.get_or_add_image(io.BytesIO(png))
                z += 1
                pw, ph = pr.width * s, pr.height * s
                para._p.append(parse_xml(_anchor(oid, pr.x0 * s, pr.y0 * s, pw, ph, z, False,
                                                 _picture(oid, rid, pw, ph))))
                oid += 1
        for r, words, styled, size in ocr_items:
            z += 1
            # khung OCR chỉ ôm sát nét chữ: dòng cao cố định bằng khung đó làm Word cắt mất dấu (ấ, ỗ, Ủ) và chân chữ.
            # Dòng cao đủ chứa dấu chồng của tiếng Việt; Word đặt chữ sát đáy dòng cao cố định (chân chữ dưới đường
            # chân chữ ≈ 0,22 cỡ chữ): đặt khung theo đường chân chữ OCR, không theo đáy khung (dòng toàn số không có
            # chân chữ, đáy khung cao hơn dòng có chữ "g", "y")
            line_h = max(r.height * s, size * s * 1.45, 1.0)
            try:
                base = statistics.median(w["origin"][1] for w in words)
            except Exception:
                base = r.y1 - 0.2 * r.height
            top = base * s - line_h + 0.22 * size * s
            bw = r.width * s * 1.15 + 4
            runs = _ocr_runs(styled, size, r.width, s)
            if boxes == "vml":
                para._p.append(parse_xml(_vml_textbox(oid, r.x0 * s, top, bw, line_h, z, runs, line_h)))
            else:
                para._p.append(parse_xml(_anchor(oid, r.x0 * s, top, bw, line_h, z, False,
                                                 _textbox(runs, line_h, bw))))
            oid += 1
        for r, spans in ([] if ocr else lines):
            # từng mẩu chữ: (chữ, kiểu chữ, độ giãn) + khoảng trống phải có trước nó (điểm) để mẩu đó bắt đầu đúng chỗ
            pieces = []
            prev = None
            for sp in spans:
                text = sp["text"]
                sb = pymupdf.Rect(sp["bbox"])
                bold, italic = bool(sp["flags"] & 16), bool(sp["flags"] & 2)
                font, swapped = _word_font(sp["font"], sp["flags"])
                size_hp = max(2, int(round(sp["size"] * s * 2)))
                mf = _metric_font(font, bold, italic)
                scale = 100
                if mf is not None:             # kéo giãn chữ cho đúng bề rộng của mẩu gốc
                    want = sb.width * s
                    have = _text_width(mf, text, size_hp / 2)
                    if have > 1 and want > 1:
                        k = want / have
                        if abs(k - 1) > 0.02 or swapped:
                            scale = int(round(k * 100))
                gap = (sb.x0 - prev[1]) * s if prev is not None else 0.0
                pieces.append({"text": text, "font": font, "hp": size_hp, "b": bold, "i": italic,
                               "c": _hex(sp["color"]), "w": scale, "gap": gap, "mf": mf})
                prev = (sp, sb.x1)
            runs = []
            for k, pc in enumerate(pieces):
                nxt = pieces[k + 1] if k + 1 < len(pieces) else None
                text, extra = pc["text"], 0.0
                if nxt is not None and nxt["gap"] > 0.04 * nxt["hp"] / 2:
                    # khoảng cách tới mẩu sau (chữ dàn đều hai bên, cột…): dồn vào ký tự cuối của mẩu này
                    if not text.endswith(" ") and not nxt["text"].startswith(" "):
                        text += " "
                        sw = _text_width(pc["mf"], " ", pc["hp"] / 2) * pc["w"] / 100 if pc["mf"] else 0.25 * pc["hp"] / 2
                        extra = nxt["gap"] - sw
                    else:
                        extra = nxt["gap"]
                if extra and len(text) > 1:
                    runs.append(_run_xml(text[:-1], pc["font"], pc["hp"], pc["b"], pc["i"], pc["c"], pc["w"]))
                    runs.append(_run_xml(text[-1], pc["font"], pc["hp"], pc["b"], pc["i"], pc["c"], pc["w"],
                                         int(round(extra * 20))))
                else:
                    runs.append(_run_xml(text, pc["font"], pc["hp"], pc["b"], pc["i"], pc["c"], pc["w"],
                                         int(round(extra * 20))))
            z += 1
            top = r.y0 * s
            line_h = max(r.height * s, 1.0)
            # khung rộng hơn dòng một chút: phông trên máy khác đôi chút cũng không bị xuống dòng
            bw = r.width * s * 1.15 + 4
            if boxes == "vml":
                para._p.append(parse_xml(_vml_textbox(oid, r.x0 * s, top, bw, line_h, z, "".join(runs), line_h)))
            elif boxes == "wps":
                graphic = _textbox("".join(runs), line_h, bw)
                para._p.append(parse_xml(_anchor(oid, r.x0 * s, top, bw, line_h, z, False, graphic)))
            oid += 1
    wd.save(out)
