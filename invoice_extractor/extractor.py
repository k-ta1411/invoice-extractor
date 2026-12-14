"""LLM による抽出と、矛盾を見つけて直させる自己修正ループ。

正解データの無い本番運用でも使える「整合性チェック」（小計 + 税 = 合計 など）で
出力を点検し、矛盾があれば理由を添えて LLM に再抽出させる。
それでも直らなければ「要確認」として人の確認に回す。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from pydantic import ValidationError

from .providers import Provider, Usage
from .schema import Invoice

SYSTEM_PROMPT = """\
あなたは経理担当者のアシスタントです。請求書 PDF から取り出したテキストを読み、指定の項目を抜き出してください。

# ルール
- 日付は YYYY-MM-DD 形式にする。和暦は西暦に直す（令和N年 = 2018+N 年、令和8年 = 2026年）。
- 金額は「円」単位の整数にする（¥ や カンマ、「円」「-」は付けない）。
- vendor_name は請求書を発行した側（請求する側）。登録番号・住所・振込先が書かれている側の会社。
- client_name は請求先（支払う側）。「御中」「様」が付いている側の会社。敬称は付けない。
- invoice_number は請求書の番号。見積番号・注文番号・口座番号と取り違えない。
- subtotal は税抜の合計、tax は消費税の合計（10% と 8% が混在するときは合算）、total は税込の請求合計。
- 書かれていない項目は推測せず null にする。
- テキストは PDF から機械的に取り出したもので、2 段組みの左右の文字が同じ行に混ざっていることがある。
"""


@dataclass
class ExtractionResult:
    invoice: Invoice | None
    attempts: int
    issues: list[str]  # 最終結果に残っている矛盾（空なら問題なし）
    history: list[list[str]] = field(default_factory=list)  # 各回で見つかった矛盾
    usage: Usage = field(default_factory=Usage)
    seconds: float = 0.0
    error: str | None = None

    @property
    def needs_review(self) -> bool:
        return self.invoice is None or bool(self.issues)


def check_consistency(inv: Invoice) -> list[str]:
    """正解を見ずに検出できる矛盾を列挙する。"""
    issues: list[str] = []
    if None not in (inv.subtotal, inv.tax, inv.total) and inv.subtotal + inv.tax != inv.total:
        issues.append(f"小計 {inv.subtotal} + 消費税 {inv.tax} が合計 {inv.total} と一致しません。")
    if inv.line_items and inv.subtotal is not None:
        s = sum(it.amount for it in inv.line_items)
        if s != inv.subtotal:
            issues.append(f"明細の金額の合計 {s} が小計 {inv.subtotal} と一致しません。")
    for it in inv.line_items:
        if abs(it.quantity * it.unit_price - it.amount) > 1:
            issues.append(f"明細「{it.description}」で 数量×単価 が金額と一致しません。")
    for name in ("issue_date", "due_date"):
        v = getattr(inv, name)
        if v is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            issues.append(f"{name} が YYYY-MM-DD 形式ではありません: {v}")
    if inv.issue_date and inv.due_date and inv.due_date < inv.issue_date:
        issues.append("支払期限が発行日より前になっています。")
    reg = inv.vendor_registration_number
    if reg is not None and not re.fullmatch(r"T\d{13}", reg):
        issues.append(f"登録番号が「T + 13 桁」の形式ではありません: {reg}")
    if inv.vendor_name and inv.vendor_name == inv.client_name:
        issues.append("発行元と請求先が同じ会社になっています。")
    if inv.issue_date is None or inv.total is None or inv.vendor_name is None:
        issues.append("発行日・合計・発行元のいずれかが空です。請求書には通常必ず書かれています。")
    return issues


def _user_message(text: str) -> str:
    return f"以下は請求書 PDF から取り出したテキストです。\n\n<document>\n{text}\n</document>"


def extract(text: str, provider: Provider, max_retries: int = 2) -> ExtractionResult:
    """テキストから請求書項目を抽出する。矛盾があれば最大 max_retries 回やり直させる。"""
    t0 = time.perf_counter()
    messages = [{"role": "user", "content": _user_message(text)}]
    usage = Usage()
    history: list[list[str]] = []
    best: Invoice | None = None
    best_issues: list[str] = ["抽出結果がありません。"]

    for attempt in range(1, max_retries + 2):
        try:
            raw, u = provider.chat(SYSTEM_PROMPT, messages)
        except Exception as e:  # ネットワーク・API エラーは記録して打ち切る
            return ExtractionResult(best, attempt, best_issues, history, usage,
                                    time.perf_counter() - t0, error=f"{type(e).__name__}: {e}")
        usage += u
        try:
            inv = Invoice.model_validate(json.loads(raw))
            issues = check_consistency(inv)
        except (json.JSONDecodeError, ValidationError) as e:
            inv, issues = None, [f"出力が指定の JSON 形式になっていません: {str(e)[:300]}"]
        history.append(issues)

        # 矛盾がいちばん少なかった回の結果を残す
        if inv is not None and (best is None or len(issues) < len(best_issues)):
            best, best_issues = inv, issues
        if inv is not None and not issues:
            break

        messages += [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": "次の矛盾が見つかりました。元のテキストを読み直して、"
                                        "すべての項目を抽出し直してください。\n- " + "\n- ".join(issues)},
        ]

    return ExtractionResult(best, len(history), best_issues, history, usage, time.perf_counter() - t0)
