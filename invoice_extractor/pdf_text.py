"""PDF からテキストを取り出す。"""

from __future__ import annotations

from pathlib import Path

import pdfplumber


def pdf_to_text(path: Path) -> str:
    """レイアウト（左右の位置関係）をある程度保ったままテキスト化する。

    スキャン画像の PDF は文字が取れないので、空文字を返す（OCR は対象外）。
    """
    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text(layout=True) or "")
    # layout=True は右寄せのために空白が多く入るので、行末の空白と空行を詰める
    lines = [ln.rstrip() for p in pages for ln in p.splitlines()]
    return "\n".join(ln for ln in lines if ln.strip())
