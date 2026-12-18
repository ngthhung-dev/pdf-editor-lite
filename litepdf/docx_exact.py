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


def _lines(page, ocr: bool = False) -> list:
    """Các dòng chữ ngang nhìn thấy được: [(khung, [span...])].
    ocr: trang bản scan đã OCR, lấy cả lớp chữ ẩn (chữ nhìn thấy nằm trong ảnh)."""
    out = []
    d = tools.text_dict(page)
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            dx, dy = ln.get("dir", (1, 0))
            if abs(dy) > 0.01 or dx < 0:
                continue
            spans = [s for s in ln.get("spans", []) if s["text"].strip() and (ocr or s.get("alpha", 255) > 0)]
            # khoảng trống lớn giữa hai mẩu chữ (cột, ô của bảng): tách thành khung riêng để mỗi phần đứng đúng chỗ
            groups: list[list] = []
            for sp in spans:
                if groups and pymupdf.Rect(sp["bbox"]).x0 - pymupdf.Rect(groups[-1][-1]["bbox"]).x1 <= 1.2 * sp["size"]:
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


def _vi_word_ok(word: str) -> bool:
    """Từ có chữ cái tiếng Việt (có dấu) phải ghép được từ các tiếng hợp lệ; OCR đọc nhầm chữ viết tay hay ra "thrē"."""
    for tok in re.findall(r"[^\W\d_]+", tools.vi_fix_spaces(word)):
        if any(ord(c) > 127 for c in tok) and not tools._vi_syllable(tok.lower()):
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

    def handwritten(s) -> bool:
        """Chữ ký, chữ viết tay, con dấu: mực màu, cỡ to bất thường, hoặc OCR đọc ra chữ không thành tiếng Việt."""
        if ink_of(s)[1] > 45:
            return True
        if med_size and s["size"] > 2.0 * med_size:
            return True
        return not _vi_word_ok(s["text"])

    kept = []
    for _r, spans in lines:
        # từ rác (chữ viết tay, con dấu, hoa văn OCR đọc nhầm) giữ lại trên ảnh nền: tách dòng thành các đoạn chữ thật
        parts, cur = [], []
        for s in spans:
            if not s["text"].strip():
                continue
            punct = all(ch in ",.:;)(-–—/" for ch in s["text"].strip())
            if punct or (_ocr_word_ok(s["text"]) and not handwritten(s)):
                cur.append(s)
            elif cur:
                parts.append(cur)
                cur = []
        if cur:
            parts.append(cur)
        for words in parts:
            if not _ocr_text_ok(" ".join(s["text"] for s in words)):
                continue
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
        ocr_items = _ocr_lines(page, lines) if ocr else []
        if ocr:                                        # chỉ các dòng chữ thật mới tô trắng trên ảnh nền
            lines = [(r, words) for r, words, _st, _sz in ocr_items]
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
        img, _ext = _background(doc, pno, lines, dpi, ocr)
        rid, _image = wd.part.get_or_add_image(io.BytesIO(img))
        z = 1
        para._p.append(parse_xml(_anchor(oid, 0, 0, W * s, H * s, z, True, _picture(oid, rid, W * s, H * s))))
        oid += 1
        for r, _words, styled, size in ocr_items:
            z += 1
            line_h = max(r.height * s, 1.0)
            bw = r.width * s * 1.15 + 4
            runs = _ocr_runs(styled, size, r.width, s)
            if boxes == "vml":
                para._p.append(parse_xml(_vml_textbox(oid, r.x0 * s, r.y0 * s, bw, line_h, z, runs, line_h)))
            else:
                para._p.append(parse_xml(_anchor(oid, r.x0 * s, r.y0 * s, bw, line_h, z, False,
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
