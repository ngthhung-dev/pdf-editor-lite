"""PDF → Word dạng chữ thường (như file Word soạn tay): chữ nằm trong các đoạn văn bình thường của trang, gõ thêm / bớt
thì tự xuống dòng; không còn khung chữ đặt cố định.

- Các dòng chữ ghép thành đoạn văn: dòng trước chạy tới lề phải, dòng sau thẳng lề, không phải đầu mục ("1.", "-", "•"…).
- Giữ lề trái, thụt đầu dòng, mục đánh số (thụt treo), căn giữa / căn đều hai bên, chữ đậm, khoảng cách giữa các đoạn.
- Dòng có nhiều cột cùng hàng ("Ông/Bà      : NGUYỄN…      Sinh năm…"): một đoạn, các cột cách nhau bằng tab đặt đúng chỗ.
- Bản scan đã OCR: chữ in thành chữ; chữ viết tay, chữ ký, nét bút, con dấu, ký hiệu thành hình nhỏ nền trong suốt, gắn
  vào đoạn văn ngay trên nó (chữ xê dịch thì hình đi theo).
- Trang bị xoay: giữ cả trang thành ảnh.
"""
from __future__ import annotations

import io
import re
import statistics

import pymupdf

from . import tools
from .docx_exact import (EMU, OCR_FONT, WORD_MAX, _anchor, _background, _hex, _lines, _ocr_lines, _ocr_pictures, _picture,
                         _run_xml, _word_font)

_MARKER = re.compile(r"^(\d{1,2}[.)]|[a-zđ][.)]|\(\d{1,2}\)|[IVX]{1,4}[.)]|[-–—•+➢>*·o])$")


def _anchor_para(oid: int, x: float, dy: float, w: float, h: float, z: int, graphic: str) -> str:
    """Hình nổi đặt theo trang (ngang) và theo đoạn văn chứa nó (dọc): chữ xê dịch thì hình đi theo."""
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    return (f'<w:r {ns}><w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
            f'relativeHeight="{z}" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
            f'<wp:simplePos x="0" y="0"/>'
            f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(x * EMU)}</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="paragraph"><wp:posOffset>{int(dy * EMU)}</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{max(1, int(w * EMU))}" cy="{max(1, int(h * EMU))}"/>'
            f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            f'<wp:docPr id="{oid}" name="Hinh{oid}"/><wp:cNvGraphicFramePr/>{graphic}</wp:anchor></w:drawing></w:r>')


class _Line:
    """Một dòng chữ trên trang: các cột (mỗi cột: x, [(chữ, phông, cỡ, đậm, nghiêng, màu)]), đường chân chữ, cỡ chữ."""
    __slots__ = ("x0", "x1", "base", "size", "cols", "bold")

    def __init__(self, x0, x1, base, size, cols):
        self.x0, self.x1, self.base, self.size, self.cols = x0, x1, base, size, cols
        runs = [r for _x, rs in cols for r in rs if r[0].strip()]
        n = sum(len(r[0]) for r in runs) or 1
        self.bold = sum(len(r[0]) for r in runs if r[3]) > 0.6 * n

    def text(self) -> str:
        return " ".join("".join(r[0] for r in rs) for _x, rs in self.cols)

    def first_word(self) -> str:
        t = self.text().strip()
        return t.split()[0] if t else ""


def _page_lines(page, ocr: bool) -> tuple[list, list, set]:
    """Các mẩu chữ của trang: [(khung, đường chân chữ, cỡ, [(chữ, phông, cỡ, đậm, nghiêng, màu)])], các span OCR, id
    các span OCR đã thành chữ."""
    lines = _lines(page, ocr)
    pieces = []
    if ocr:
        items = _ocr_lines(page, lines)
        kept = {id(sp) for _r, ws, _st, _sz in items for sp in ws}
        for r, words, styled, size in items:
            try:
                base = statistics.median(w["origin"][1] for w in words)
            except Exception:
                base = r.y1 - 0.2 * r.height
            runs = []
            for k, (t, b) in enumerate(styled):
                runs.append(((" " if k else "") + t, OCR_FONT, size, b, False, "000000"))
            pieces.append((r, base, size, runs))
        spans_all = [sp for _r, sps in lines for sp in sps if sp["text"].strip()]
        return pieces, spans_all, kept, lines
    for r, spans in lines:
        runs = []
        for sp in spans:
            font, _sw = _word_font(sp["font"], sp["flags"])
            runs.append((sp["text"], font, sp["size"], bool(sp["flags"] & 16), bool(sp["flags"] & 2), _hex(sp["color"])))
        base = statistics.median(sp["origin"][1] for sp in spans)
        size = statistics.median(sp["size"] for sp in spans)
        pieces.append((r, base, size, runs))
    return pieces, [], set(), lines


def _group_lines(pieces: list) -> list[_Line]:
    """Mẩu chữ cùng đường chân chữ → một dòng (các mẩu cách xa nhau thành các cột)."""
    pieces = sorted(pieces, key=lambda p: (p[1], p[0].x0))
    out: list[list] = []
    for p in pieces:
        if out and abs(out[-1][-1][1] - p[1]) <= 0.35 * max(p[2], out[-1][-1][2]):
            out[-1].append(p)
        else:
            out.append([p])
    lines = []
    for grp in out:
        grp.sort(key=lambda p: p[0].x0)
        cols = []
        for r, _b, size, runs in grp:
            if cols and r.x0 - cols[-1][2] <= 1.5 * size:      # sát nhau: chung một cột
                cols[-1][1].extend([(" " + runs[0][0].lstrip(),) + runs[0][1:]] + runs[1:])
                cols[-1][2] = r.x1
            else:
                cols.append([r.x0, list(runs), r.x1])
        size = statistics.median(p[2] for p in grp)
        base = statistics.median(p[1] for p in grp)
        lines.append(_Line(grp[0][0].x0, max(p[0].x1 for p in grp), base, size, [(c[0], c[1]) for c in cols]))
    return lines


def _paragraphs(lines: list[_Line], left: float, right: float) -> list[list[_Line]]:
    """Ghép các dòng liền nhau của cùng một đoạn văn."""
    gaps = [b.base - a.base for a, b in zip(lines, lines[1:]) if 0 < b.base - a.base < 2.2 * a.size]
    pitch = statistics.median(gaps) if gaps else 14.0
    paras: list[list[_Line]] = []
    for ln in lines:
        if paras:
            par = paras[-1]
            a = par[-1]
            cont_x = par[1].x0 if len(par) > 1 else None
            ok = (len(a.cols) == 1 and len(ln.cols) == 1
                  and 0 < ln.base - a.base <= 1.6 * pitch
                  and a.x1 >= right - 3.5 * a.size                          # dòng trên chạy tới lề phải
                  and not _MARKER.match(ln.first_word())
                  and abs(ln.size - a.size) <= 0.25 * a.size and ln.bold == a.bold
                  and (abs(ln.x0 - cont_x) <= 0.8 * ln.size if cont_x is not None
                       else ln.x0 <= par[0].x0 + 1.0 * ln.size or _MARKER.match(par[0].first_word())))
            if ok:
                par.append(ln)
                continue
        paras.append([ln])
    return paras


def convert(doc, out: str, dpi: int = 200, progress=None) -> None:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
    from docx.oxml import parse_xml
    from docx.shared import Pt

    wd = Document()
    for p in list(wd.paragraphs):
        p._element.getparent().remove(p._element)
    oid, z = 1, 1
    n = doc.page_count
    for pno in range(n):
        page = doc[pno]
        if progress:
            progress(pno, n)
        W, H = page.rect.width, page.rect.height
        s = min(1.0, WORD_MAX / max(W, H))
        sec = wd.sections[0] if pno == 0 else wd.add_section(WD_SECTION.NEW_PAGE)
        sec.page_width, sec.page_height = Pt(W * s), Pt(H * s)
        sec.header_distance = sec.footer_distance = Pt(0)
        rot = page.rotation
        ocr = rot == 0 and tools.is_ocr_page(page)
        pieces, spans_all, kept, raw = _page_lines(page, ocr) if rot == 0 else ([], [], set(), [])
        pics = []
        if ocr:
            try:
                pics = _ocr_pictures(page, spans_all, kept, dpi)
            except Exception:
                pics = None
        lines = _group_lines(pieces)
        if not lines or pics is None:
            # trang không có chữ (ảnh, bản vẽ) hoặc trang xoay: cả trang thành một ảnh
            sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Pt(0)
            para = wd.add_paragraph()
            pix = page.get_pixmap(dpi=min(dpi, 300))
            img = pix.tobytes("png")
            para.add_run().add_picture(io.BytesIO(img), width=Pt(W * s - 1), height=Pt(H * s - 1))
            continue
        left = min(ln.x0 for ln in lines)
        right = max(ln.x1 for ln in lines)
        body = statistics.median(ln.size for ln in lines)
        gaps = [b.base - a.base for a, b in zip(lines, lines[1:]) if 0 < b.base - a.base < 2.2 * a.size]
        pitch = statistics.median(gaps) if gaps else body * 1.2
        sec.left_margin = Pt(left * s)
        sec.right_margin = Pt(max(0.0, (W - right) * s - 2))
        # chân trang (dòng chữ nhỏ sát đáy trang, cách xa thân bài): đưa vào phần Footer của Word, thân bài có dài ra
        # cũng không đẩy chân trang sang trang sau
        foot = []
        while len(lines) > 1 and lines[-1].base > H * 0.93 and lines[-1].size <= body * 1.05 \
                and lines[-1].base - lines[-2].base > 3 * max(lines[-2].size, lines[-1].size) and len(foot) < 2:
            foot.insert(0, lines.pop())
        sec.footer.is_linked_to_previous = False
        fp = sec.footer.paragraphs[0]
        for r in list(fp.runs):
            r._r.getparent().remove(r._r)
        if foot:
            last = foot[-1]
            sec.footer_distance = Pt(max(0.0, (H - last.base - 0.25 * last.size) * s))
            ff = fp.paragraph_format
            ff.space_before = ff.space_after = Pt(0)
            ff.left_indent = Pt(max(0.0, foot[0].x0 - left) * s)
            for k, ln in enumerate(foot):
                for ci, (x, runs) in enumerate(ln.cols):
                    if ci:
                        ff.tab_stops.add_tab_stop(Pt(max(0.0, x - left) * s), WD_TAB_ALIGNMENT.LEFT)
                        fp._p.append(parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/'
                                               'main"><w:tab/></w:r>'))
                    for j, (tx, font, size, b, it, color) in enumerate(runs):
                        tx = tx.lstrip() if j == 0 else tx
                        if tx:
                            fp._p.append(parse_xml(_run_xml(tx, font, max(2, int(round(size * s * 2))), b, it, color,
                                                            100).replace("<w:r>", '<w:r xmlns:w="http://schemas.'
                                                            'openxmlformats.org/wordprocessingml/2006/main">', 1)))
                if k < len(foot) - 1:
                    fp._p.append(parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/'
                                           'main"><w:br/></w:r>'))
        # Word / LibreOffice chỉ hiện chân trang khi lề dưới đủ chứa nó
        sec.bottom_margin = Pt(max(0.0, (H - foot[0].base + 1.3 * foot[0].size) * s) if foot else 0)
        paras = _paragraphs(lines, left, right)
        prev_bottom = None
        anchors = []                     # (đầu đoạn y trên trang, đoạn Word)
        for par in paras:
            first = par[0]
            lh = max(pitch if len(par) > 1 or abs(first.size - body) < 0.2 * body else first.size * 1.2,
                     first.size * 1.12)
            if len(par) > 1:
                lh = max(statistics.median(b.base - a.base for a, b in zip(par, par[1:])), first.size * 1.12)
            top = first.base - lh + 0.22 * first.size          # đầu dòng: Word đặt chữ sát đáy dòng cao cố định
            p = wd.add_paragraph()
            pf = p.paragraph_format
            pf.space_after = Pt(0)
            if prev_bottom is None:          # đoạn đầu trang: lề trên đúng bằng chỗ dòng đầu
                sec.top_margin = Pt(max(0.0, top * s))
                pf.space_before = Pt(0)
            else:
                pf.space_before = Pt(max(0.0, (top - prev_bottom) * s))
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(lh * s)
            pf.widow_control = False
            # lề: dòng sau của đoạn (hoặc dòng đầu nếu chỉ một dòng) làm lề trái, dòng đầu thụt vào / thụt treo
            cont = par[1].x0 if len(par) > 1 else first.x0
            pf.left_indent = Pt(max(0.0, cont - left) * s)
            pf.first_line_indent = Pt((first.x0 - cont) * s)
            # căn lề
            mid = (left + right) / 2
            if len(par) > 1 and all(ln.x1 >= right - 3.5 * ln.size for ln in par[:-1]):
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            elif len(par) == 1 and len(first.cols) == 1 and first.x0 - left > 4 * first.size \
                    and abs((first.x0 + first.x1) / 2 - mid) < 1.5 * first.size:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pf.left_indent = pf.first_line_indent = Pt(0)
            # nhiều cột cùng hàng: tab đặt đúng chỗ từng cột
            if len(first.cols) > 1:
                for x, _rs in first.cols[1:]:
                    pf.tab_stops.add_tab_stop(Pt(max(0.0, x - left) * s), WD_TAB_ALIGNMENT.LEFT)
            xml = []
            for li, ln in enumerate(par):
                for ci, (_x, runs) in enumerate(ln.cols):
                    if ci:
                        xml.append('<w:r><w:tab/></w:r>')
                    for k, (t, font, size, b, it, color) in enumerate(runs):
                        if li and ci == 0 and k == 0:
                            t = " " + t.lstrip()       # nối dòng sau vào đoạn: một dấu cách giữa hai dòng
                        elif ci and k == 0:
                            t = t.lstrip()
                        if t:
                            xml.append(_run_xml(t, font, max(2, int(round(size * s * 2))), b, it, color, 100))
            ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            for r in xml:
                p._p.append(parse_xml(r.replace("<w:r>", f"<w:r {ns}>", 1)))
            prev_bottom = top + lh * len(par)
            for li, ln in enumerate(par):     # từng dòng: chỗ trên bản gốc ↔ chỗ trong đoạn Word
                # vị trí "theo đoạn" của Word / LibreOffice tính từ đầu đoạn, kể cả khoảng cách trước đoạn
                anchors.append((ln.base, ln.size, ln.base - lh + 0.22 * ln.size,
                                li * lh + pf.space_before.pt / s, p))
        # file PDF thường có bảng, khung màu, đường kẻ, hình: một ảnh nền cả trang (không có chữ) nằm dưới chữ
        if not ocr and (page.get_drawings() or page.get_images()):
            try:
                img, _ext = _background(doc, pno, raw, dpi, False)
                rid, _image = wd.part.get_or_add_image(io.BytesIO(img))
                anchors[0][4]._p.append(parse_xml(_anchor(oid, 0, 0, W * s, H * s, 0, True,
                                                         _picture(oid, rid, W * s, H * s))))
                oid += 1
            except Exception:
                pass
        # hình (chữ viết tay, chữ ký, nét bút, ký hiệu): gắn vào dòng chữ gần nhất theo chiều dọc, giữ đúng khoảng
        # lệch so với dòng đó như bản gốc (chữ trong Word xê dịch thì hình đi theo dòng của nó)
        for pr, png in pics or []:
            rid, _image = wd.part.get_or_add_image(io.BytesIO(png))
            cy = (pr.y0 + pr.y1) / 2
            _b, _sz, ltop, off, host = min(anchors, key=lambda a: abs(cy - (a[0] - 0.35 * a[1])))
            z += 1
            pw, ph = pr.width * s, pr.height * s
            host._p.append(parse_xml(_anchor_para(oid, pr.x0 * s, (pr.y0 - ltop + off) * s, pw, ph, z,
                                                  _picture(oid, rid, pw, ph))))
            oid += 1
    if progress:
        progress(n, n)
    wd.save(out)
