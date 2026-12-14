"""表記ゆれをそろえる関数。採点と Excel 出力の両方で使う。

採点では、正解と予測の両方をここで正規化してから比べる。
「2026/1/5」と「2026-01-05」のような見た目の違いで不正解にしないため。
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

ERA_OFFSET = {"令和": 2018, "平成": 1988}


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def norm_date(value) -> str | None:
    """各種の日付表記を YYYY-MM-DD にする。解釈できなければ元の文字列を返す。"""
    if value is None:
        return None
    s = _nfkc(str(value)).replace(" ", "")
    if not s:
        return None
    m = re.fullmatch(r"(令和|平成)(元|\d{1,2})年(\d{1,2})月(\d{1,2})日", s)
    if m:
        y = 1 if m.group(2) == "元" else int(m.group(2))
        return _safe_date(ERA_OFFSET[m.group(1)] + y, int(m.group(3)), int(m.group(4)), s)
    m = re.fullmatch(r"(\d{4})[年/\-.](\d{1,2})[月/\-.](\d{1,2})日?", s)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)), s)
    return s


def _safe_date(y: int, m: int, d: int, fallback: str) -> str:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return fallback


def norm_amount(value) -> int | None:
    """「¥1,234-」「1,234円」などを整数にする。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    s = re.sub(r"[¥￥,円\-\s]", "", _nfkc(str(value)))
    try:
        return int(round(float(s)))
    except ValueError:
        return None


_HONORIFICS = re.compile(r"(御中|様|殿)$")


def norm_name(value) -> str | None:
    """会社名：全角半角・空白・敬称の違いを吸収する。"""
    if value is None:
        return None
    s = re.sub(r"\s+", "", _nfkc(str(value)))
    s = _HONORIFICS.sub("", s)
    return s or None


def norm_code(value) -> str | None:
    """請求書番号・登録番号：全角半角、空白、大文字小文字をそろえる。"""
    if value is None:
        return None
    s = re.sub(r"\s+", "", _nfkc(str(value))).upper()
    s = re.sub(r"^(NO\.?|№)", "", s)
    return s or None


NORMALIZERS = {
    "invoice_number": norm_code,
    "issue_date": norm_date,
    "due_date": norm_date,
    "vendor_name": norm_name,
    "vendor_registration_number": norm_code,
    "client_name": norm_name,
    "subtotal": norm_amount,
    "tax": norm_amount,
    "total": norm_amount,
}


def normalize_field(field: str, value):
    return NORMALIZERS[field](value)
