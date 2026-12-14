"""比較用：正規表現（ルールベース）による抽出。

「よくある書式」を想定して素直に書いたルール。LLM を使わない従来のやり方が
書式のゆれにどこまで耐えられるかを測るための基準（ベースライン）として使う。
"""

from __future__ import annotations

import re

from .normalize import norm_amount, norm_date
from .schema import Invoice

AMOUNT = r"[¥￥]?\s*([\d,]+)\s*円?"
DATE = r"(\d{4}年\d{1,2}月\d{1,2}日|\d{4}/\d{1,2}/\d{1,2}|令和\d{1,2}年\d{1,2}月\d{1,2}日)"


def _search(pattern: str, text: str, group: int = 1) -> str | None:
    m = re.search(pattern, text)
    return m.group(group).strip() if m else None


def _company(line: str) -> str | None:
    m = re.search(r"(\S*(?:株式会社|合同会社|有限会社)\S*)", line)
    return m.group(1) if m else None


def extract_regex(text: str) -> Invoice:
    lines = text.splitlines()

    client = None
    for ln in lines:
        if "御中" in ln:
            client = _company(ln.split("御中")[0])
            break

    vendor = None
    for i, ln in enumerate(lines):
        if "登録番号" in ln:
            # 登録番号の数行上にある会社名を発行元とみなす
            for back in range(i, max(i - 4, -1), -1):
                c = _company(lines[back])
                if c and c != client:
                    vendor = c
                    break
            break

    return Invoice(
        invoice_number=_search(r"請求書番号[:：]?\s*(\S+)", text),
        issue_date=norm_date(_search(r"(?:発行日|請求日)[:：]?\s*" + DATE, text)),
        due_date=norm_date(_search(r"(?:支払期限|振込期限)[:：]?\s*" + DATE, text)),
        vendor_name=vendor,
        vendor_registration_number=_search(r"(T\d{13})", text),
        client_name=client,
        subtotal=norm_amount(_search(r"小計\s*" + AMOUNT, text)),
        tax=norm_amount(_search(r"消費税(?:\(10%\))?\s*" + AMOUNT, text)),
        total=norm_amount(_search(r"(?<!ご請求金額)合計\s*" + AMOUNT, text)),
        line_items=[],
    )
