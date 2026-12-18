"""Soát lỗi chữ OCR (bản scan mờ, chữ đọc sai: "thita dat" thay vì "thửa đất", "DIEU" thiếu dấu).

Ba cách, dùng riêng hoặc kết hợp:
1. Tự đọc lại (trên máy): tìm các từ không thành tiếng Việt, phóng to + làm nét đúng dòng đó rồi cho Tesseract đọc lại
   nhiều lần; chọn kết quả đúng chính tả, hợp với các chữ khác trong tài liệu và danh sách tiếng thông dụng.
2. Hộp soát lỗi: liệt kê từ còn nghi sai kèm ảnh cắt từ bản scan và gợi ý để người dùng sửa tay; các lần sửa được nhớ
   (cfg["ocr_fixes"]) để lần sau tự sửa.
3. Gemini (trên mạng, tuỳ chọn): gửi ảnh trang và chữ đã đọc, nhờ sửa lỗi nhận dạng theo ngữ cảnh câu.

Sửa trực tiếp trên lớp chữ ẩn của trang (ảnh scan giữ nguyên): xoá chữ ẩn của từ sai, đặt chữ ẩn mới đúng chỗ đó.
Chuyển sang Word / Excel sau đó dùng chữ đã sửa.
"""
from __future__ import annotations

import base64
import json
import os
import math
import re
import time
import unicodedata
import urllib.error
import urllib.parse
from collections import Counter

import pymupdf

from . import tools

_TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}
_JUNK = set("®©{}|~^¦¬<>@#*_=\\")
_PUNCT = "\"'“”‘’()[].,;:!?-–—/…"

# Các tiếng thông dụng (văn bản hành chính, hợp đồng, kinh doanh): dùng để phục hồi dấu khi OCR đọc mất dấu
COMMON = set("""
a ai an anh ba bà bác bạn bán bản bảo bắt bằng bất bên bị biết biên bình bỏ bộ bổ bồi bởi bước bưu ca các cách cam cảnh
cán cao cáo cập cấp cầu cấu cha chánh chân chấm chất châu chậm chế chi chí chỉ chính chịu cho chọn chồng chủ chuyển chung
chúng chưa chức chứng chương có con còn cô công cổ cơ cục của cùng cũ cũng cung cuối cư cử cứ cước cứu dân dẫn dấu dịch
diện dụng dung duy dư dự đã đại đảm đàn đánh đáp đất đặc đặt đăng đầu đầy đây để đề đến đều địa điểm điện điều định
đình đó đóng đoàn đọc đối đội đồng đổi đơn đúng được đường gia giá giải giám giao giấy giữ giữa gì gồm gốc gửi hai hàng
hành hạn hạng hãng hạnh hạt hậu hiện hiệu hình hòa hoà hóa hoá hoàn hoạt học hỏi hội hơn hợp hưởng hướng hữu ích kê kế
kết kèm khả khác khách khai khẩu khấu khi khiếu kho khoá khóa khoản khoảng khu không khu kinh ký kỳ kỹ kiểm kiến lại làm
lãi lần lập lấy lẻ lên lệ lệnh liên lịch lợi lục luật lực lương lưu lý mà mã mại mang mặt mất mẫu mỗi mọi một mới mức
mươi mười năm nay này nào năng nếu nêu ngày ngân nghiệp nghĩa nghìn ngoài người ngũ nguyên ngưng nhà nhau nhân nhận
nhất nhiệm nhiều như nhưng những nội nộp nơi nước nữa ông pháp phạm phần phát phép phí phía phiếu phó phòng phố phối
phụ phúc phù phương quá quan quản quận quốc quy quyền quyết rõ sau sản sang sáu sẽ sinh số sở sung suất sự sửa sử tác
tài tại tạm tạo tăng tất tên tế thanh thành tháng thay thẩm thân thất thế thêm theo thể thi thì thiết thiệt thông thời
thu thù thuận thuê thuế thuộc thực thức thường thương thửa thứ thư tiền tiến tiếp tiêu tin tình tính tỉnh toà toán
toàn tổ tổng tôi tố tờ trả trách trạng trên trình trong trọng trở trung trước trường trưởng trừ từ tư tự tục tuổi tuy
tương tháng ủy uỷ và vào văn vẫn vật vấn về việc viên việt vị vi vì với vụ vực xã xác xây xem xét xin xuất ý
tất cả đủ hiểu đọc ký kia lời nói quả giống hủy huỷ bỏ thỏa thoả trang trí mô ưu tiếp sạch sống tốt hôm bao nhiêu
""".split())


# Các cặp tiếng hay đi liền nhau (văn bản hành chính, hợp đồng): phục hồi dấu theo ngữ cảnh khi OCR đọc mất / sai dấu
# nhưng chữ vẫn là một tiếng hợp lệ ("ngay" → "ngày", "hợp đông" → "hợp đồng", "CUA BEN A" → "CỦA BÊN A").
PHRASES = """
hợp đồng, đồng ý, thỏa thuận, thoả thuận, bên a, bên b, của bên, cho bên, với bên, các bên, hai bên, đại diện,
ngày tháng năm, ngày cấp, nơi cấp, sinh năm, sinh ngày, số tiền, tiền cọc, đặt cọc, bằng chữ, giá thuê nhà, cho thuê nhà,
bên thuê, nhà ở, thời hạn, thời gian, thời điểm, trước thời hạn, hết hạn, kỳ hạn, thanh toán, phương thức thanh toán,
hình thức, chuyển khoản, tiền mặt, thanh lý, vi phạm, bồi thường, chịu trách nhiệm, nghĩa vụ, quyền lợi, lợi ích,
cam kết, điều khoản, điều kiện, hiệu lực, kể từ ngày, đến ngày, ngày ký, thành phố hồ chí minh, quận, huyện, phường,
thị trấn, tỉnh, địa chỉ, tại địa chỉ, diện tích, thực địa, thửa đất, đất ở, quyền sử dụng, sở hữu, giấy chứng nhận,
giấy tờ, hồ sơ, mặt bằng, trên đất, bàn giao, hiện trạng, căn nhà, toàn bộ, một phần, phần thửa, tờ bản đồ, nhà nước,
pháp luật, pháp lý, quy định, theo quy định, tòa án, thẩm quyền, giải quyết, hòa giải, tranh chấp, thương lượng,
chi phí, xây dựng, sửa chữa, trang trí, đầu tư, khấu hao, chia đều, còn lại, tổn thất, cơ sở vật chất,
dịch bệnh, thiên tai, chiến tranh, bất khả kháng, thông báo, ngưng hoạt động, kinh doanh, nhà hàng, mục đích,
đúng mục đích, được thuê, lý do chính đáng, đơn phương, đình chỉ, thực hiện, hành vi, ưu tiên, nhân thân, thông tin,
chính xác, sự thật, tự chịu, đã khai, đã ghi, ghi trong, bên kia, như nhau, giống nhau, giá trị, lập thành, các bản,
giữ bản, trước đây, đối tác, bị hủy bỏ, hủy bỏ, đọc lại, đã hiểu, hiểu rõ, tất cả, những thỏa thuận, việc ký,
ký và ghi rõ họ tên, tôi đã đọc và đồng ý, cùng nhau, phù hợp, mô hình, toàn quyền, tiền nước, tiền điện, điện thoại,
vệ sinh, nghìn đồng, triệu đồng, trăm nghìn, mươi triệu, bốn mươi, hai mươi, năm mươi, sáu mươi, cụ thể, như sau,
sau đây, các quyền sau đây, các nghĩa vụ sau đây, để lại, không được, không quá, ngày làm việc, chuyển nhượng,
sang nhượng, cho thuê lại, phải thông báo, trả lại, trả tiền, tiền thuê, đúng kỳ, nhận đủ, nhận nhà, bảo đảm, đảm bảo,
ổn định, hỗ trợ, giấy phép, xin sửa, tạo điều kiện, thuận lợi, hiệu quả, lấy lại, trong thời gian, mà không, nếu bên,
nếu có, trường hợp, mà gây thiệt hại, phải bồi thường, tương đương, bổ sung, phụ lục, dự toán, chi tiết, tính tại,
cộng hòa xã hội chủ nghĩa việt nam, độc lập tự do hạnh phúc, đối tượng, giá thuê, thời hạn thuê, sẽ hoàn trả,
miễn phí, tiền thuê nhà, trách nhiệm do vi phạm hợp đồng, cam kết của các bên, điều khoản cuối cùng,
bằng hợp đồng này, nghĩa vụ và quyền của bên, phương thức thanh toán, hàng tháng, tài sản gắn liền, các điều khoản, đối với,
giá thuê nhà và phương thức, diện tích đất thực địa, đất thực địa, cụ thể như sau, tiền thuê nhà, có các nghĩa vụ,
có các quyền, sử dụng ổn định, trả mặt bằng, mặt bằng cho, tài sản, quyền sau đây, hết hạn hợp đồng, cần phải,
bằng cách hòa giải, nếu hòa giải, không thành thì đưa ra, để được giải quyết, thực hiện đúng và đầy đủ tất cả,
đã tự đọc lại hợp đồng này, hợp đồng này, kể từ ngày ký, đều bị hủy bỏ, đại diện bên, thuê nhà từ ngày,
tính tiền nhà, nhận đủ tiền thuê, sẽ mất, không lấy lại, lấy lại mặt bằng, bổ sung phụ lục, các bản đều giống nhau,
hai bên đã hiểu rõ, việc ký hợp đồng này, đã ghi trong hợp đồng này, nếu bên nào vi phạm, mà gây thiệt hại,
thì phải bồi thường, hôm nay ngày, ngày tháng, tháng năm, thửa đất số, một phần thửa, tờ bản đồ số
"""
PHRASES = [" ".join(p.split()) for p in PHRASES.replace("\n", " ").split(",") if p.strip()]


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def fold(s: str) -> str:
    """Bỏ dấu, chữ thường: "Thửa" → "thua", "Đất" → "dat"."""
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


def _no_tone(s: str) -> str:
    return nfc("".join(c for c in unicodedata.normalize("NFD", s) if c not in _TONES))


def syllable_ok(tok: str) -> bool:
    """Một tiếng đúng chính tả tiếng Việt (chặt hơn tools._vi_syllable): âm cuối p/t/c/ch phải có dấu sắc hoặc nặng;
    "iê", "yê", "uô", "ươ" phải có dấu mũ / râu ("dieu", "nguoi" là đọc mất dấu)."""
    low = nfc(tok.lower())
    if not tools._vi_syllable(low):
        return False
    tones = {c for c in unicodedata.normalize("NFD", low) if c in _TONES}
    if re.search(r"(p|t|c|ch)$", low) and not tones & {"\u0301", "\u0323"}:
        return False
    v = _no_tone(low)
    if re.search(r"ie|ye|uo|ưo", v) and not v.startswith("gi"):
        return False
    return True


def word_ok(tok: str) -> bool:
    """Một cụm chữ cái (có thể dính nhiều tiếng do OCR bỏ sót dấu cách) gồm toàn tiếng đúng chính tả."""
    parts = tools.vi_fix_spaces(tok).split()
    return bool(parts) and all(syllable_ok(p) for p in parts)


def _split_core(word: str) -> tuple[str, str, str]:
    """"(Bên" → ("(", "Bên", ""); "nhà):" → ("", "nhà", "):")."""
    m = re.match(r"^([^\w]*)(.*?)([^\w]*)$", word, re.S)
    return (m.group(1), m.group(2), m.group(3)) if m else ("", word, "")


def suspicious(word: str) -> bool:
    """Từ OCR nghi đọc sai: có ký tự rác, hoặc phần chữ cái không thành tiếng Việt (bỏ qua số, chữ viết tắt in hoa
    ngắn như "TP", "BDC", một chữ cái đứng riêng)."""
    if any(c in _JUNK for c in word):
        return True
    for tok in re.findall(r"[^\W\d_]+", word):
        if len(tok) == 1:
            continue
        if tok.isupper() and ((tok.isascii() and len(tok) <= 3) or not re.search(r"[AEIOUY]", fold(tok).upper())):
            continue                      # chữ viết tắt: "TP", "BDC", "CMND"
        if not word_ok(tok):
            return True
    return False


def _split2(tok: str) -> str | None:
    """Tách một cụm chữ cái thành đúng hai tiếng hợp lệ ("ởvà" → "ở và"); nhiều cách tách thì không tách."""
    low = tok.lower()
    if tok.isascii():
        return None                   # chữ không dấu: thường là đọc mất dấu ("thita", "DIEU"), không phải dính từ
    # tiếng sau phải bắt đầu bằng phụ âm ("ởvà" → "ở và"; không tách "quyét" thành "quy ét")
    ways = [i for i in range(1, len(low)) if syllable_ok(low[:i]) and syllable_ok(low[i:]) and not tools._vi_vowel(low[i])]
    return tok[:ways[0]] + " " + tok[ways[0]:] if len(ways) == 1 else None


def respace(core: str) -> str | None:
    """Chèn dấu cách OCR bỏ sót: giữa các tiếng dính nhau, giữa chữ và số ("ởsố70117090443" → "ở số 70117090443").
    Trả về None nếu không tách được thành toàn tiếng đúng chính tả."""
    runs = re.findall(r"[^\W\d_]+|\d[\d.,/]*|[^\w]+", core)
    out, changed = [], False
    for r in runs:
        if r[0].isalpha():
            if word_ok(r) and len(tools.vi_fix_spaces(r).split()) == 1:
                out.append(r)
                continue
            s = tools.vi_fix_spaces(r)
            if len(s.split()) == 1:
                s = _split2(r) or r
            if not all(syllable_ok(x) for x in s.split()):
                return None
            changed = changed or s != r
            out.append(s)
        else:
            out.append(r)
    text = ""
    for i, r in enumerate(out):
        if i and (r[0].isalnum() and out[i - 1][-1].isalnum()):
            text += " "
            changed = True
        text += r
    return text if changed else None


def match_case(src: str, new: str) -> str:
    if src.isupper():
        return new.upper()
    if src[:1].isupper():
        return new[:1].upper() + new[1:]
    return new


def _edit1(a: str, b: str) -> bool:
    """a, b khác nhau tối đa một ký tự (thay, thêm, bớt)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


# ------------------------------------------------------------------ đọc chữ của trang
class Word:
    __slots__ = ("page", "rect", "text", "line", "pos", "fix", "auto", "cands", "why")

    def __init__(self, page: int, rect, text: str, line: tuple, pos: int):
        self.page, self.rect, self.text, self.line, self.pos = page, pymupdf.Rect(rect), text, line, pos
        self.fix: str | None = None        # chữ sửa thành (None: chưa sửa)
        self.auto = ""                     # cách sửa tự động: "đọc lại" / "đã nhớ" / "Gemini"
        self.cands: list[str] = []         # gợi ý
        self.why = ""


def page_words(doc, pno: int) -> list[Word]:
    out = []
    for x0, y0, x1, y1, text, b, l, w in doc[pno].get_text("words"):
        out.append(Word(pno, (x0, y0, x1, y1), nfc(text), (pno, b, l), w))
    return out


def build_vocab(words: list[Word]) -> tuple[Counter, Counter]:
    """Các tiếng đúng chính tả trong tài liệu (đếm) và các cặp tiếng liền nhau trong cùng dòng."""
    uni, bi = Counter(), Counter()
    prev = None
    for w in words:
        _a, core, _b = _split_core(w.text)
        toks = [t.lower() for t in tools.vi_fix_spaces(core).split()] if core else []
        good = [t for t in toks if syllable_ok(t)]
        for t in good:
            uni[t] += 1
        if prev is not None and prev[0] == w.line and toks and good and toks[0] == good[0]:
            bi[(prev[1], toks[0])] += 1
        prev = (w.line, toks[-1]) if toks and syllable_ok(toks[-1]) else None
    return uni, bi


# ------------------------------------------------------------------ 1. đọc lại các dòng có từ nghi sai
def _variants(page, rect, lang: str):
    """Ảnh của dòng chữ ở vài cách làm nét khác nhau: (pixmap RGB, tỉ lệ điểm ảnh / điểm)."""
    import numpy as np
    out = []
    for dpi, mode in ((500, "stretch"), (500, "otsu"), (350, "otsu")):
        pix = page.get_pixmap(dpi=dpi, clip=rect, colorspace=pymupdf.csRGB, alpha=False)
        if pix.width < 8 or pix.height < 8:
            continue
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * 3]
        a = a.reshape(pix.height, pix.width, 3).min(axis=2).astype(np.float32)    # lấy kênh tối nhất: mực màu cũng đậm
        lo, hi = np.percentile(a, 2), np.percentile(a, 98)
        g = np.clip((a - lo) * 255.0 / max(1.0, hi - lo), 0, 255)
        if mode == "otsu":
            hist = np.bincount(g.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
            tot = hist.sum()
            cum, mean = np.cumsum(hist), np.cumsum(hist * np.arange(256))
            w0 = cum / tot
            m0 = mean / np.maximum(cum, 1)
            m1 = (mean[-1] - mean) / np.maximum(tot - cum, 1)
            th = int(np.argmax(w0 * (1 - w0) * (m0 - m1) ** 2))
            g = np.where(g > th, 255, 0)
        # viền trắng: Tesseract đọc dòng sát mép ảnh kém
        pad = int(0.15 * g.shape[0]) + 4
        g = np.pad(g.astype(np.uint8), pad, constant_values=255)
        rgb = np.repeat(g[:, :, None], 3, axis=2)
        p2 = pymupdf.Pixmap(pymupdf.csRGB, rgb.shape[1], rgb.shape[0], rgb.tobytes(), 0)
        out.append((p2, dpi / 72, pad))
    return out


def _read_pix(pix, lang: str) -> list:
    """[(x0, x1, chữ)] (điểm ảnh) các từ Tesseract đọc được trong ảnh."""
    one = pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=tools.find_tessdata()))
    try:
        pg = one[0]
        k = pix.width / max(1.0, pg.rect.width)
        return [(x0 * k, x1 * k, nfc(t)) for x0, _y0, x1, _y1, t, *_ in pg.get_text("words")]
    finally:
        one.close()


def reread_line(page, words: list[Word], targets: list[Word], lang: str) -> dict:
    """Đọc lại một dòng: {từ nghi sai: Counter(chữ đọc được)}."""
    r = pymupdf.Rect(words[0].rect)
    for w in words[1:]:
        r |= w.rect
    h = r.height
    clip = (r + (-0.6 * h, -0.35 * h, 0.6 * h, 0.35 * h)) & page.rect
    votes = {id(t): Counter() for t in targets}
    for pix, k, pad in _variants(page, clip, lang):
        try:
            got = _read_pix(pix, lang)
        except Exception:
            continue
        for t in targets:
            a, b = (t.rect.x0 - clip.x0) * k + pad, (t.rect.x1 - clip.x0) * k + pad
            parts = [s for x0, x1, s in got if min(x1, b) - max(x0, a) > 0.5 * min(x1 - x0, b - a)]
            if parts:
                votes[id(t)][" ".join(parts)] += 1
    return votes


# ------------------------------------------------------------------ chọn chữ sửa
def _candidates(w: Word, votes: Counter, uni: Counter, bi: Counter, memory: dict, prev_tok: str, next_tok: str):
    """Các gợi ý cho từ w, xếp từ tốt nhất: [(điểm, phần chữ, nguồn)]."""
    pre, core, post = _split_core(w.text)
    low = core.lower()
    scored: dict[str, list] = {}

    def add(c: str, pts: float, src: str):
        c = nfc(c.strip())
        if not c:
            return
        e = scored.setdefault(c.lower(), [0.0, c, set()])
        e[0] += pts
        e[2].add(src)

    if low in memory:
        add(memory[low], 10, "nhớ")
    for txt, n in votes.items():
        _a, c2, _b = _split_core(txt)
        if c2 and c2.lower() != low and word_ok_strict(c2) and len(c2) <= 2 * len(core) + 2 \
                and (sum(ch.isalpha() for ch in c2) >= 2) == (sum(ch.isalpha() for ch in core) >= 2):
            add(c2, 2.0 * n, "đọc lại")
    sp = respace(core)
    if sp and sp != core:
        add(sp, 6.0, "tách từ")           # chỉ thêm dấu cách giữa các tiếng / giữa chữ và số: gần như chắc chắn đúng
    toks = tools.vi_fix_spaces(core).split()
    if len(toks) == 1 and toks[0].isalpha():
        f = fold(toks[0])
        pool = set(uni) | COMMON
        for v in pool:
            fv = fold(v)
            if fv == f or (len(f) >= 3 and _edit1(fv, f)):
                pts = (1.5 if fv == f else 0.6) + min(2.0, math.log1p(uni.get(v, 0))) + (0.8 if v in COMMON else 0)
                if prev_tok and bi.get((prev_tok, v)):
                    pts += 2.5
                if next_tok and bi.get((v, next_tok)):
                    pts += 2.5
                add(v, pts, "chính tả")
    # cộng điểm cho gợi ý vừa được đọc lại vừa có trong tài liệu / danh sách thông dụng
    for e in scored.values():
        if "đọc lại" in e[2] and all(t.lower() in uni or t.lower() in COMMON for t in e[1].split()):
            e[0] += 1.5
    out = sorted(scored.values(), key=lambda e: -e[0])
    return [(round(p, 2), c if "đọc lại" in s else match_case(core, c), s) for p, c, s in out]


_PHRASE_PAIRS: set = set()
_BEFORE_NUM = {"thang": "tháng", "ngay": "ngày", "nam": "năm", "so": "số", "thăng": "tháng", "ngây": "ngày"}


def pair_table(words: list[Word]) -> dict:
    """Bảng cặp tiếng theo mặt chữ không dấu: {"hop dong": Counter({"hợp đồng": 25, "hợp đông": 6})}.
    Đếm các cặp tiếng đúng chính tả trong tài liệu, cộng các cụm thông dụng (PHRASES)."""
    table: dict[str, Counter] = {}

    def add(a: str, b: str, n: int):
        table.setdefault(fold(a) + " " + fold(b), Counter())[a + " " + b] += n
    for ph in PHRASES:
        toks = ph.split()
        for x, y in zip(toks, toks[1:]):
            add(x, y, 6)
            _PHRASE_PAIRS.add(x + " " + y)
    prev = None
    for w in words:
        _a, core, _b = _split_core(w.text)
        tok = core.lower() if core and core.isalpha() and syllable_ok(core.lower()) else None
        if prev is not None and tok and prev[0] == w.line:
            add(prev[1], tok, 1)
        prev = (w.line, tok) if tok else None
    return table


def context_fixes(lw: list[Word], table: dict, skip) -> list[Word]:
    """Phục hồi dấu theo ngữ cảnh trên một dòng: tiếng hợp lệ nhưng sai / mất dấu ("ngay 20 thang" → "ngày ... tháng",
    "hợp đông" → "hợp đồng", "CUA BEN A" → "CỦA BÊN A"). Đặt w.fix, w.auto ("ngữ cảnh" nếu chắc) và trả về các từ đề xuất."""
    first, last, edit = [], [], []
    for w in lw:
        _a, core, _b = _split_core(w.fix if w.fix is not None else w.text)
        parts = [p.lower() for p in re.findall(r"[^\W\d_]+|\d+", tools.vi_fix_spaces(core))] if core else []
        parts = [p if p.isalpha() else None for p in parts] or [None]
        first.append(parts[0])
        last.append(parts[-1])
        # chỉ sửa từ một tiếng, chưa sửa, không phải chữ viết tay; từ đã sửa vẫn làm ngữ cảnh cho từ bên cạnh
        edit.append(len(parts) == 1 and parts[0] is not None and (w.fix is None or w.auto == "bỏ ký tự rác")
                    and not skip(w))
    best: dict[int, tuple] = {}            # vị trí → (điểm, chữ mới, chắc)
    for i in range(len(lw) - 1):
        a, b = last[i], first[i + 1]
        if not a or not b or not (edit[i] or edit[i + 1]):
            continue
        cnt = table.get(fold(a) + " " + fold(b))
        if not cnt:
            continue
        top, n_top = cnt.most_common(1)[0]
        cur = a + " " + b
        n_cur = cnt.get(cur, 0)
        if top == cur or n_top < max(3, 2 * n_cur + 1):
            continue
        sure = n_top >= 6 and n_top >= 3 * n_cur + 3
        na, nb = top.split()
        for j, new, old in ((i, na, a), (i + 1, nb, b)):
            if not edit[j] or new == old:
                continue
            if old in COMMON and new not in COMMON and top not in _PHRASE_PAIRS:
                continue                   # đừng đổi tiếng thông dụng thành tiếng ít gặp ("đồng" → "đông")
            if j not in best or best[j][0] < n_top:
                best[j] = (n_top, new, sure)
    # trước một con số: "thang 12" → "tháng 12", "ngay 15" → "ngày 15", "nam 2024" → "năm 2024", "so 1253" → "số 1253"
    for i in range(len(lw) - 1):
        if not edit[i] or i in best:
            continue
        nxt = lw[i + 1].text.strip(_PUNCT)
        if not nxt[:1].isdigit():
            continue
        new = _BEFORE_NUM.get(first[i])
        if new and (first[i] != "nam" or (len(nxt) == 4 and nxt.isdigit())):
            best[i] = (99, new, True)
    out = []
    for j, (_n, new, sure) in sorted(best.items()):
        w = lw[j]
        pre, core, post = _split_core(w.fix if w.auto == "bỏ ký tự rác" else w.text)
        if w.auto == "bỏ ký tự rác":
            pre = ""
        fixed = pre + match_case(core, new) + post
        w.cands = [match_case(core, new)] + [c for c in w.cands if c.lower() != new]
        if sure:
            w.fix, w.auto = fixed, "ngữ cảnh"
        elif w.auto == "bỏ ký tự rác":
            w.cands = [match_case(core, new)] + [c for c in w.cands if c.lower() != new]
        if w not in out:
            out.append(w)
    return out


def _page_reads(page, lang: str, dpi: int = 400) -> list[list]:
    """Đọc lại cả trang bằng Tesseract trên hai ảnh làm nét khác nhau (kéo giãn độ tương phản / trắng đen Otsu):
    [[(khung theo điểm của trang, chữ)...] cho mỗi ảnh]."""
    import numpy as np
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * 3]
    a = a.reshape(pix.height, pix.width, 3).min(axis=2).astype(np.float32)
    lo, hi = np.percentile(a, 2), np.percentile(a, 98)
    g = np.clip((a - lo) * 255.0 / max(1.0, hi - lo), 0, 255)
    hist = np.bincount(g.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    tot = hist.sum()
    cum, mean = np.cumsum(hist), np.cumsum(hist * np.arange(256))
    w0 = cum / tot
    m0 = mean / np.maximum(cum, 1)
    m1 = (mean[-1] - mean) / np.maximum(tot - cum, 1)
    th = int(np.argmax(w0 * (1 - w0) * (m0 - m1) ** 2))
    out = []
    for img in (g, np.where(g > th, 255, 0)):
        img = img.astype(np.uint8)
        rgb = np.repeat(img[:, :, None], 3, axis=2)
        p2 = pymupdf.Pixmap(pymupdf.csRGB, rgb.shape[1], rgb.shape[0], rgb.tobytes(), 0)
        try:
            one = pymupdf.open("pdf", p2.pdfocr_tobytes(language=lang, tessdata=tools.find_tessdata()))
        except Exception:
            continue
        try:
            k = page.rect.width / max(1.0, one[0].rect.width)
            out.append([(pymupdf.Rect(x0 * k, y0 * k, x1 * k, y1 * k), nfc(s))
                        for x0, y0, x1, y1, s, *_ in one[0].get_text("words")])
        finally:
            one.close()
    return out


def _neighbors(table: dict) -> tuple[dict, dict]:
    """Từ bảng cặp tiếng: {tiếng: Counter(tiếng đứng sau)} và {tiếng: Counter(tiếng đứng trước)}."""
    nxt: dict[str, Counter] = {}
    prv: dict[str, Counter] = {}
    for cnt in table.values():
        for pair, n in cnt.items():
            x, y = pair.split(" ", 1)
            nxt.setdefault(x, Counter())[y] += n
            prv.setdefault(y, Counter())[x] += n
    return nxt, prv


def _word_reads(page, w: Word, lang: str) -> list[str]:
    """Đọc lại riêng một từ trên ảnh màu gốc (không làm trắng đen: dấu nhỏ trên chữ in hoa như "Ủ" của "THỦY" không
    bị mất), ở hai độ phân giải. Trả về phần chữ đọc được mỗi lần."""
    r = w.rect
    h = r.height
    clip = (r + (-h, -0.6 * h, h, 0.4 * h)) & page.rect
    out = []
    lang1 = "vie" if "vie" in lang.split("+") else lang
    for dpi in (300, 500):
        try:
            pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csRGB, alpha=False)
            got = _read_pix(pix, lang1)
        except Exception:
            continue
        k = pix.width / max(1e-6, clip.width)
        a, b = (r.x0 - clip.x0) * k, (r.x1 - clip.x0) * k
        # từ đọc được chồng lên khung của từ nhiều nhất (bỏ mẩu rác của từ bên cạnh)
        best = max(got, key=lambda g: min(g[1], b) - max(g[0], a), default=None)
        if best is not None and min(best[1], b) - max(best[0], a) > 0.5 * (b - a):
            out.append(_split_core(best[2])[1])
    return out


def verify_line(lw: list[Word], reads: list[list], table: dict, nbr: tuple, uni: Counter, skip,
                page=None, lang: str = "vie") -> list[Word]:
    """Soát mọi từ của dòng (kể cả từ trông đúng chính tả) bằng lần đọc lại cả trang và ngữ cảnh.
    Mỗi cách viết được chấm điểm: số lần OCR đọc ra nó (lần đầu + các lần đọc lại) và độ quen của cặp tiếng với từ
    đứng trước / sau. Cách khác thắng rõ thì tự sửa ("đọc lại"); chưa rõ thì đưa vào danh sách soát kèm gợi ý."""
    nxt, prv = nbr
    toks = []
    for w in lw:
        _a, core, _b = _split_core(w.fix if w.fix is not None else w.text)
        parts = [q.lower() for q in re.findall(r"[^\W\d_]+|\d+", tools.vi_fix_spaces(core))] if core else []
        toks.append((parts[0] if parts and parts[0].isalpha() else None,
                     parts[-1] if parts and parts[-1].isalpha() else None, len(parts)))

    def pair_n(x, y):
        if not x or not y:
            return 0
        return table.get(fold(x) + " " + fold(y), Counter()).get(x + " " + y, 0)

    def ctx(i, v):
        a = toks[i - 1][1] if i else None
        b = toks[i + 1][0] if i + 1 < len(toks) else None
        return math.log1p(pair_n(a, v)) + math.log1p(pair_n(v, b)), a, b
    out = []

    def loose(x, y):
        """Số lần cặp tiếng (x, y) gặp, y chỉ cần cùng mặt chữ không dấu (từ bên cạnh có thể cũng đang sai dấu)."""
        if not x or not y:
            return 0
        return sum(n for pr, n in table.get(fold(x) + " " + fold(y), Counter()).items() if pr.split(" ", 1)[0] == x)

    def loose_r(x, y):
        if not x or not y:
            return 0
        return sum(n for pr, n in table.get(fold(x) + " " + fold(y), Counter()).items() if pr.split(" ", 1)[1] == y)
    # từ không thành tiếng Việt đã có gợi ý ("thita" → thửa / thưa): chọn gợi ý theo từ bên cạnh ("thửa đất")
    for i, w in enumerate(lw):
        if w.fix is not None or not w.cands or skip(w):
            continue
        a = toks[i - 1][1] if i else None
        b = toks[i + 1][0] if i + 1 < len(toks) else None
        sc = sorted(((math.log1p(loose_r(a, c.lower())) + math.log1p(loose(c.lower(), b)), c) for c in w.cands
                     if c.isalpha() and syllable_ok(c.lower())), reverse=True)
        if sc and sc[0][0] >= math.log1p(5) and (len(sc) == 1 or sc[0][0] - sc[1][0] >= 1.0):
            pre, core, post = _split_core(w.text)
            w.fix, w.auto = pre + match_case(core, sc[0][1]) + post, "ngữ cảnh"
            toks[i] = (sc[0][1].lower(), sc[0][1].lower(), 1)
    for i, w in enumerate(lw):
        if w.fix is not None or skip(w):
            continue
        pre, core, post = _split_core(w.text)
        cur = core.lower()
        if not core or not core.isalpha() or toks[i][2] != 1 or not syllable_ok(cur):
            continue
        opts: dict[str, float] = {cur: 1.0}            # lần OCR đầu
        caps = core.isascii() and core[:1].isupper() and len(core) >= 2
        for rd in reads:
            parts = [s for r, s in rd if (r & w.rect).get_area() > 0.5 * max(1e-6, min(r.get_area(), w.rect.get_area()))]
            c2 = _split_core(" ".join(parts))[1].lower() if parts else ""
            if c2 and c2.isalpha() and syllable_ok(c2) and (fold(c2) == fold(cur) or _edit1(fold(c2), fold(cur))):
                if caps and c2 == cur:
                    continue        # ảnh trắng đen làm mất dấu nhỏ trên chữ hoa: đọc lại ra không dấu không chứng minh gì
                opts[c2] = opts.get(c2, 0.0) + 1.0
        # tiếng hay đi với từ bên cạnh, mặt chữ gần giống ("bản dé số" → "bản đồ số")
        _c, a, b = ctx(i, cur)
        if len(cur) >= 2:
            for v, n in ((nxt.get(a) or Counter()) + (prv.get(b) or Counter())).items():
                if v not in opts and v != cur and (fold(v) == fold(cur) or (len(fold(cur)) >= 2 and _edit1(fold(v), fold(cur)))) \
                        and ((pair_n(a, v) >= 3 and pair_n(v, b) >= 3) or
                             # đầu / cuối dòng, cạnh dấu câu hay con số ("roàn bộ", "địa chi 172A"): một bên thật quen
                             (a is None and pair_n(v, b) >= 6 and not pair_n(cur, b)) or
                             (b is None and pair_n(a, v) >= 6 and not pair_n(a, cur))):
                    opts[v] = 0.0
        # còn phân vân (các lần đọc khác nhau / chữ bên cạnh gợi ý chữ khác), hoặc chữ hoa không dấu ("THUY"):
        # đọc lại riêng từ đó trên ảnh màu gốc, hai độ phân giải; hai lần cùng ra một chữ thì rất đáng tin
        wr = []
        if page is not None and (len(opts) > 1 or caps):
            wr = [c2.lower() for c2 in _word_reads(page, w, lang)]
            for c2 in set(wr):
                if c2 and c2.isalpha() and syllable_ok(c2) and (fold(c2) == fold(cur) or _edit1(fold(c2), fold(cur))):
                    if caps and c2 == cur:
                        continue
                    opts[c2] = opts.get(c2, 0.0) + (2.5 if wr.count(c2) >= 2 else 1.0)
        if len(opts) == 1:
            continue
        score = {}
        for v, n in opts.items():
            c, a2, b2 = ctx(i, v)
            if v == cur:        # cặp tiếng của chính chữ này trong tài liệu không làm chứng cho chính nó
                c = math.log1p(max(0, pair_n(a2, v) - 1)) + math.log1p(max(0, pair_n(v, b2) - 1))
            score[v] = n + 0.9 * c + 0.3 * min(2.0, math.log1p(uni.get(v, 0))) + (0.3 if v in COMMON else 0.0)
        ranked = sorted(score, key=lambda v: -score[v])
        best = ranked[0]
        if best == cur:
            # cách viết hiện tại vẫn thắng: chỉ đưa vào danh sách soát khi cách khác gần bằng (chưa chắc)
            if score[ranked[1]] < score[cur] - 0.6:
                continue
            w.cands = [match_case(core, v) for v in ranked[1:4]]
            w.why = "OCR đọc lại ra chữ khác"
            out.append(w)
            continue
        w.cands = [match_case(core, v) for v in ranked[:4] if v != cur] + [core]
        margin = score[best] - score.get(cur, 0.0)
        same = [v for v in uni if fold(v) == fold(cur) and v not in (cur, best) and uni[v] >= 2]
        name = core[:1].isupper() and i > 0 and not lw[i - 1].text.rstrip().endswith((".", ":"))
        # hai lần đọc riêng trên ảnh màu cùng ra chữ đó: cần hơn ít hơn
        need = 0.8 if wr.count(best) >= 2 else 1.2
        if not (name and same) and margin >= need and opts[best] + (1 if pair_n(*ctx(i, best)[1:2], best) else 0) >= 1 and word_ok_text(best):
            w.fix, w.auto = pre + match_case(core, best) + post, "đọc lại"
        else:
            w.why = "OCR đọc lại ra chữ khác"
        out.append(w)
    return out


def analyse(doc, pages: list[int], lang: str, memory: dict, reread: bool = True, progress=None, cancel=None) -> list[Word]:
    """Tìm và tự sửa các từ OCR nghi sai trên các trang (chưa ghi vào tài liệu). Trả về danh sách từ nghi sai, mỗi từ có
    .fix (chữ tự sửa, hoặc None) và .cands (gợi ý)."""
    allw: list[Word] = []
    per_page = {}
    for p in pages:
        ws = page_words(doc, p)
        per_page[p] = ws
        allw += ws
    uni, bi = build_vocab(allw)
    pairs = pair_table(allw)
    nbr = _neighbors(pairs)
    memory = {nfc(k).lower(): nfc(v) for k, v in (memory or {}).items()}
    # tài liệu tiếng Việt (nhiều chữ có dấu): soát cả dòng không dấu (tiêu đề in hoa "DIEU 3: GIA THUE...")
    vi_doc = sum(any(ord(c) > 127 for c in w.text) for w in allw) > 0.15 * max(1, len(allw))
    found: list[Word] = []
    for n, p in enumerate(pages):
        if cancel and cancel():
            break
        ws = per_page[p]
        try:                      # chữ viết tay, chữ ký (mực màu hay mực đen) không cần nhận dạng / soát lỗi
            from .docx_exact import _lines, hand_written
            rows = [ss for _r, ss in _lines(doc[p], True)]
            sp = [s for ss in rows for s in ss]
            hw = hand_written(doc[p], rows)
            hand_rects = [pymupdf.Rect(s["bbox"]) for s in sp if id(s) in hw]
        except Exception:
            hand_rects = []

        def by_hand(w) -> bool:
            return sum((w.rect & q).get_area() for q in hand_rects) > 0.5 * max(1e-6, w.rect.get_area())
        try:
            reads = _page_reads(doc[p], lang) if reread else []
        except Exception:
            reads = []
        lines: dict[tuple, list[Word]] = {}
        for w in ws:
            lines.setdefault(w.line, []).append(w)
        for key, lw in lines.items():
            lw.sort(key=lambda w: w.pos)
            text = " ".join(w.text for w in lw)
            vi_line = vi_doc or any(ord(c) > 127 for c in text)      # tài liệu tiếng Anh: chỉ soát dòng có chữ Việt
            sus = [w for w in lw if (vi_line or any(c in _JUNK for c in w.text)) and suspicious(w.text)
                   and not by_hand(w)]
            if not sus:
                if vi_line:
                    found += context_fixes(lw, pairs, by_hand)
                    if reads:
                        found += [w for w in verify_line(lw, reads, pairs, nbr, uni, by_hand, doc[p], lang) if w not in found]
                continue
            votes = reread_line(doc[p], lw, sus, lang) if reread else {}
            for w in sus:
                i = lw.index(w)
                prev_tok = fold_last(lw[i - 1].fix or lw[i - 1].text) if i else ""
                next_tok = fold_first(lw[i + 1].text) if i + 1 < len(lw) else ""
                cands = _candidates(w, votes.get(id(w), Counter()), uni, bi, memory, prev_tok, next_tok)
                w.cands = [c for _p, c, _s in cands][:6]
                pre, core, post = _split_core(w.text)
                if cands:
                    pts, best, src = cands[0]
                    second = cands[1][0] if len(cands) > 1 else 0.0
                    # tự sửa chỉ khi chắc: đã nhớ, chỉ tách từ, hai lần đọc lại cùng ra một chữ và hơn hẳn gợi ý khác,
                    # hoặc chính tả + ngữ cảnh trong tài liệu ("thửa dat" → "thửa đất") hơn hẳn
                    fold_same = [c for c in (set(uni) | COMMON) if fold(c) == fold(core)]
                    sure = ("nhớ" in src) or ("tách từ" in src and pts >= 6) or \
                        ("đọc lại" in src and pts >= 4 and pts - second >= 1 and
                         # chữ khác cùng mặt chữ không dấu hay gặp trong tài liệu (tên riêng "NGUYEN": Nguyên hay
                         # Nguyễn?): để người dùng chọn
                         max((uni.get(c, 0) for c in fold_same if c != best.lower()), default=0) < 2 and
                         # nhiều chữ cùng mặt không dấu (Nguyên / Nguyễn): mọi lần đọc lại phải ra cùng một chữ
                         (len(fold_same) <= 1 or (nvote(votes.get(id(w), Counter()), best) >= 3 and
                                                  not core[:1].isupper()))) or \
                        (pts >= 5 and pts - second >= 2) or \
                        (core.isalpha() and core.isascii() and len(fold_same) == 1 and best.lower() == fold_same[0])
                    if core[:1].isupper() and len(fold_same) > 1 and "nhớ" not in src:
                        sure = False          # tên riêng có nhiều cách viết (NGUYEN: Nguyên / Nguyễn): để người dùng chọn
                    if sure and word_ok_text(best):
                        w.fix = pre + best + post
                        w.auto = ("đã nhớ" if "nhớ" in src else "tách từ" if "tách từ" in src
                                  else "đọc lại" if "đọc lại" in src else "chính tả")
                if w.fix is None and any(c in _JUNK for c in w.text):
                    clean = "".join(c for c in w.text if c not in _JUNK)
                    if sum(c.isalpha() for c in clean) >= 2 and not suspicious(clean):
                        w.fix, w.auto = clean, "bỏ ký tự rác"
                if sum(c.isalnum() for c in w.text) < 2 and w.fix is None:
                    continue                  # mẩu hoa văn / nét lẻ ("6®", "2%"): không đưa vào danh sách soát
                found.append(w)
            if vi_line:                       # sau khi sửa các từ nghi sai: phục hồi dấu theo ngữ cảnh cả dòng
                found += [w for w in context_fixes(lw, pairs, by_hand) if w not in sus]
                if reads:
                    found += [w for w in verify_line(lw, reads, pairs, nbr, uni, by_hand, doc[p], lang) if w not in found]
                found += [w for w in context_fixes(lw, pairs, by_hand) if w not in found]
        if progress:
            progress(n + 1, len(pages))
    return found


def nvote(votes: Counter, best: str) -> int:
    """Số lần đọc lại ra đúng chữ best."""
    return sum(n for txt, n in votes.items() if _split_core(txt)[1].lower() == best.lower())


def word_ok_strict(s: str) -> bool:
    """Mọi cụm chữ cái đều thành tiếng (không miễn chữ viết tắt): dùng để lọc kết quả đọc lại ("CUO" bị loại)."""
    if any(c in _JUNK for c in s):
        return False
    return all(len(t) == 1 or word_ok(t) or (t.isupper() and not re.search(r"[AEIOUY]", fold(t).upper()))
               for t in re.findall(r"[^\W\d_]+", s))


def word_ok_text(s: str) -> bool:
    toks = re.findall(r"[^\W\d_]+", s)
    return all(len(t) == 1 or (t.isupper() and len(t) <= 3 and t.isascii()) or word_ok(t) for t in toks)


def fold_last(word: str) -> str:
    toks = tools.vi_fix_spaces(_split_core(word)[1]).split()
    return toks[-1].lower() if toks else ""


def fold_first(word: str) -> str:
    toks = tools.vi_fix_spaces(_split_core(word)[1]).split()
    return toks[0].lower() if toks else ""


# ------------------------------------------------------------------ ghi chữ đã sửa vào trang
def apply_fixes(doc, words: list[Word]) -> int:
    """Thay chữ ẩn của các từ đã sửa (w.fix) trên trang: xoá chữ ẩn cũ ở đúng chỗ từ đó, đặt chữ ẩn mới. Ảnh giữ nguyên."""
    by_page: dict[int, list[Word]] = {}
    for w in words:
        if w.fix is not None and nfc(w.fix) != w.text:
            by_page.setdefault(w.page, []).append(w)
    n = 0
    for p, ws in by_page.items():
        page = doc[p]
        # đường chân chữ và cỡ chữ của từ cũ: chữ mới đặt đúng hàng đó để vẫn nằm chung dòng với các chữ bên cạnh
        # (chuyển sang Word ra một dòng liền, không bị tách khung)
        spans = [s for b in page.get_text("dict").get("blocks", []) for ln in b.get("lines", [])
                 for s in ln.get("spans", []) if s["text"].strip()]
        orig = [pymupdf.Rect(s["bbox"]) for s in spans]
        try:          # Tesseract gộp hai dòng (khung từ cao gấp đôi): thu khung về đúng dòng trước khi xoá / ghi chữ
            from .docx_exact import _fix_tall_words
            _fix_tall_words(spans)
        except Exception:
            pass
        base, rects = {}, {}
        for w in ws:
            hit = [(s, o) for s, o in zip(spans, orig) if o.intersects(w.rect)
                   and (o & w.rect).get_area() > 0.3 * w.rect.get_area()]
            if hit:
                # đúng chữ của từ đó trước (khung cũ cao gấp đôi có thể chồng lên chữ dòng bên cạnh)
                same = [(s, o) for s, o in hit if nfc(s["text"].strip()) in (w.text, w.text.strip(_PUNCT))
                        or w.text in nfc(s["text"])]
                s, o = max(same or hit, key=lambda so: (pymupdf.Rect(so[0]["bbox"]) & w.rect).get_area())
                base[id(w)] = (s["origin"][1], s["size"])
                nb = pymupdf.Rect(s["bbox"])
                if nb != o:                 # khung đã thu: lấy phần dọc mới, giữ bề ngang của từ
                    rects[id(w)] = pymupdf.Rect(w.rect.x0, nb.y0, w.rect.x1, nb.y1)
        # việc ghi: (khung, chữ mới, (chân chữ, cỡ), có tính là đã sửa)
        jobs = []
        for w in ws:
            r = pymupdf.Rect(rects.get(id(w), w.rect))
            # ký tự rác bỏ đi ở đầu / cuối từ ("{thang" → "tháng": "{" là nét của số viết tay bên cạnh): thu khung lại,
            # không xoá / che phần mực đó
            jl = len(w.text) - len(w.text.lstrip("".join(_JUNK)))
            jr = len(w.text) - len(w.text.rstrip("".join(_JUNK)))
            fx = w.fix or ""
            if w.text and (jl or jr) and not fx.startswith(w.text[:jl] or "\0") and len(w.text) > jl + jr:
                cw = r.width / len(w.text)
                r = pymupdf.Rect(r.x0 + cw * jl, r.y0, r.x1 - cw * (jr if not fx.endswith(w.text[-jr:] if jr else "\0") else 0), r.y1)
            jobs.append((r, " ".join(w.fix.split()),
                         base.get(id(w), (r.y1 - 0.22 * r.height, max(3.0, r.height * 0.78))), True))

        def band_of(r):
            b = pymupdf.Rect(r.x0 + min(0.5, r.width * 0.1), r.y0 + 0.3 * r.height,
                             r.x1 - min(0.5, r.width * 0.1), r.y1 - 0.3 * r.height)
            return b if not b.is_empty else r
        bands = [band_of(r) for r, *_ in jobs]
        # chữ ẩn của từ có khung cao gấp đôi (dòng bị gộp) chạm vùng xoá của từ dòng bên cạnh sẽ bị xoá lây:
        # xoá luôn rồi ghi lại đúng chỗ đã thu
        used = {id(s) for w in ws for s in spans if base.get(id(w)) == (s["origin"][1], s["size"])}
        for s, o in zip(spans, orig):
            nb = pymupdf.Rect(s["bbox"])
            if nb != o and id(s) not in used and any(o.intersects(b) for b in bands) and s["text"].strip():
                jobs.append((nb, " ".join(s["text"].split()), (s["origin"][1], s["size"]), False))
                bands.append(band_of(nb))
        for b in bands:
            page.add_redact_annot(b, fill=False, cross_out=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        fonts: dict[str, str] = {}
        for r, text, (y, size), counted in jobs:
            if not text:
                n += counted                  # để trống: xoá chữ rác
                continue
            try:
                font, path = tools.pick_font_file("Arial", 0, text)
            except Exception:
                font, path = pymupdf.Font("helv"), None
            try:
                tw = font.text_length(text, size) or 1
            except Exception:
                tw = r.width
            pt = pymupdf.Point(r.x0, y)
            kw = {}
            if path:
                kw = {"fontname": fonts.setdefault(path, f"ocrfix{len(fonts)}"), "fontfile": path}
            try:
                page.insert_text(pt, text, fontsize=size, render_mode=3, morph=(pt, pymupdf.Matrix(r.width / tw, 1)), **kw)
                n += counted
            except Exception:
                try:
                    tw2 = pymupdf.get_text_length(text, "helv", size) or r.width
                    page.insert_text(pt, text, fontsize=size, render_mode=3, morph=(pt, pymupdf.Matrix(r.width / tw2, 1)))
                    n += counted
                except Exception:
                    pass
    if by_page:
        tools.finalize_fonts(doc)
    return n


# ------------------------------------------------------------------ 3. Gemini
GEMINI_FIX_PROMPT = (
    "You are proof-reading OCR output of the scanned page in the image. Below is a JSON array of the text lines the OCR "
    "produced, each with an id. Fix ONLY recognition errors by comparing with the image: wrong or missing Vietnamese "
    "diacritics, misread letters or digits, junk characters, words wrongly joined. Do NOT rephrase, translate, reorder, "
    "summarise or complete text, and do not fix spelling mistakes that are really printed on the page. Keep the same "
    "number of words when possible. Handwriting and signatures: keep the OCR text unchanged. "
    "Return ONLY a JSON array of {\"id\": <id>, \"text\": \"<corrected line>\"} for the lines you changed.")


def gemini_fix(engine, doc, pages: list[int], words: list[Word], note=None, offload=None, progress=None,
               cancel=None) -> int:
    """Nhờ Gemini sửa lỗi nhận dạng từng trang. Sửa thẳng vào words (w.fix, w.auto = "Gemini"), trả về số từ sửa."""
    from . import translate as T
    run_it = offload or (lambda fn: fn())
    by_line: dict[tuple, list[Word]] = {}
    for w in words:
        by_line.setdefault(w.line, []).append(w)
    changed = 0
    for n, p in enumerate(pages):
        if cancel and cancel():
            break
        keys = [k for k in by_line if k[0] == p]
        if not keys:
            continue
        keys.sort(key=lambda k: (by_line[k][0].rect.y0, by_line[k][0].rect.x0))
        rows = []
        for i, k in enumerate(keys):
            lw = sorted(by_line[k], key=lambda w: w.pos)
            rows.append({"id": i, "text": " ".join((w.fix if w.fix is not None else w.text) for w in lw)})
        pix = doc[p].get_pixmap(dpi=150, alpha=False)
        img = pix.tobytes("jpeg", jpg_quality=85)
        prompt = GEMINI_FIX_PROMPT + "\n\nOCR lines:\n" + json.dumps(rows, ensure_ascii=False)
        items = run_it(lambda: _gemini_json(engine, img, prompt, note))
        for it in items if isinstance(items, list) else []:
            try:
                i, text = int(it["id"]), nfc(str(it["text"]).strip())
            except Exception:
                continue
            if not 0 <= i < len(keys) or not text or text == rows[i]["text"]:
                continue
            lw = sorted(by_line[keys[i]], key=lambda w: w.pos)
            new = text.split()
            if len(new) != len(lw):
                continue                      # Gemini đổi số từ: không chắc ghép đúng chỗ, bỏ qua dòng này
            for w, t in zip(lw, new):
                cur = w.fix if w.fix is not None else w.text
                if t != cur:
                    w.fix, w.auto = t, "Gemini"
                    if not w.cands or w.cands[0] != t:
                        w.cands = [t] + [c for c in w.cands if c != t]
                    changed += 1
        if progress:
            progress(n + 1, len(pages))
    return changed


def _gemini_json(engine, img: bytes, prompt: str, note=None):
    """Gọi Gemini một lần (ảnh + lời nhắc), trả về JSON đã đọc. Chỉ gọi mạng, chạy được ở luồng phụ."""
    from . import translate as T
    from .ocr import OcrError, parse_items
    waits = 0
    for _ in range(20):
        engine._check()
        model = engine.pick_model()
        cfg = {"temperature": 0, "maxOutputTokens": 32000, "responseMimeType": "application/json"}
        if engine.use_thinking_cfg:
            m = re.search(r"gemini-(\d+)(?:\.(\d+))?", model)
            if m and int(m.group(1)) >= 3:
                cfg["thinkingConfig"] = {"thinkingLevel": "low"}
            elif m and (int(m.group(1)), int(m.group(2) or 0)) >= (2, 5):
                cfg["thinkingConfig"] = {"thinkingBudget": 0}
        body = {"contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode("ascii")}},
            {"text": prompt}]}], "generationConfig": cfg}
        url = f"{engine.base}/models/{urllib.parse.quote(model)}:generateContent"
        try:
            raw = T._http(url, json.dumps(body).encode("utf-8"),
                          {"Content-Type": "application/json", "x-goog-api-key": engine.key}, timeout=120)
            j = json.loads(raw)
            cands = j.get("candidates") or []
            if not cands:
                return []
            text = "".join(p.get("text", "") for p in (cands[0].get("content") or {}).get("parts", []))
            engine.used.add(model)
            engine.main = engine.main or model
            try:
                return json.loads(text)
            except Exception:
                found = re.findall(r'"id"\s*:\s*(\d+)\s*,\s*"text"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
                return [{"id": int(i), "text": json.loads('"' + t + '"')} for i, t in found] or parse_items(text)
        except urllib.error.HTTPError as e:
            msg = T._http_error_text(e)
            low = msg.lower()
            if e.code in (400, 401, 403) and ("api key" in low or "api_key" in low):
                raise OcrError("Google báo API key không hợp lệ.\n" + msg)
            if e.code == 400 and engine.use_thinking_cfg and "thinking" in low:
                engine.use_thinking_cfg = False
                continue
            if (e.code in (403, 404) or (e.code == 429 and "limit: 0" in low)) and not engine.fixed:
                engine._bad[model] = f"lỗi {e.code}"
                engine.model = ""
                continue
            if e.code == 429 or e.code >= 500:
                waits += 1
                if waits > 6:
                    raise OcrError("Gemini báo hết lượt gọi của gói miễn phí hoặc máy chủ đang bận. Thử lại sau ít phút.\n" + msg)
                wait = 20.0 * waits
                m = re.search(r"retry in ([\d.]+)s", msg)
                if m:
                    wait = min(90, float(m.group(1)) + 2)
                engine._sleep(wait, (lambda s: note(f"Hết lượt gọi miễn phí trong phút này, tự chạy tiếp sau {s} giây…"))
                              if note else None)
                continue
            raise OcrError(f"Gemini báo lỗi {e.code} với model {model}: {msg}")
        except urllib.error.URLError as e:
            raise OcrError(f"Không kết nối được tới máy chủ Gemini của Google. Kiểm tra mạng.\nChi tiết: {e.reason}")
    raise OcrError("Gemini không phản hồi.")
