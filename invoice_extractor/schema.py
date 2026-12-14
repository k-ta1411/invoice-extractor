"""抽出結果のデータ構造（LLM の出力形式もこれで固定する）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(description="品名・作業内容")
    quantity: float = Field(description="数量")
    unit_price: int = Field(description="単価（円・整数）")
    amount: int = Field(description="金額（円・整数、税抜）")


class Invoice(BaseModel):
    """請求書 1 枚分の抽出結果。

    全項目を必須にしている（値がない項目は null）。OpenAI / Claude の
    structured outputs（strict モード）の制約に合わせるため。
    """

    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = Field(description="請求書番号（見積番号などとは区別する）")
    issue_date: str | None = Field(description="発行日・請求日。YYYY-MM-DD 形式（和暦は西暦に直す）")
    due_date: str | None = Field(description="支払期限・振込期限。YYYY-MM-DD 形式。記載がなければ null")
    vendor_name: str | None = Field(description="請求書の発行元（請求する側）の会社名")
    vendor_registration_number: str | None = Field(
        description="発行元の適格請求書発行事業者登録番号（T + 13 桁）。なければ null"
    )
    client_name: str | None = Field(description="請求先（支払う側）の会社名。御中・様は付けない")
    subtotal: int | None = Field(description="税抜の小計（円・整数）")
    tax: int | None = Field(description="消費税額の合計（円・整数）")
    total: int | None = Field(description="税込の請求合計（円・整数）")
    line_items: list[LineItem] = Field(description="明細行")


# 精度評価の対象にする項目（明細行は件数・金額の整合でのみ確認する）
EVAL_FIELDS: list[str] = [
    "invoice_number",
    "issue_date",
    "due_date",
    "vendor_name",
    "vendor_registration_number",
    "client_name",
    "subtotal",
    "tax",
    "total",
]

FIELD_LABELS_JA: dict[str, str] = {
    "invoice_number": "請求書番号",
    "issue_date": "発行日",
    "due_date": "支払期限",
    "vendor_name": "発行元",
    "vendor_registration_number": "登録番号",
    "client_name": "請求先",
    "subtotal": "小計",
    "tax": "消費税",
    "total": "合計",
}
