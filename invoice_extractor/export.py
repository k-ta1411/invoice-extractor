"""抽出結果（JSONL）を Excel にする。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .schema import EVAL_FIELDS, FIELD_LABELS_JA

REVIEW_FILL = PatternFill("solid", fgColor="FFF2CC")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def to_excel(rows: list[dict], out: Path) -> None:
    head, items = [], []
    for r in rows:
        inv = r.get("invoice") or {}
        rec = {"ファイル": r["file"]}
        rec.update({FIELD_LABELS_JA[f]: inv.get(f) for f in EVAL_FIELDS})
        rec["要確認"] = "要確認" if (r.get("issues") or r.get("error") or not inv) else ""
        rec["確認理由"] = " / ".join(r.get("issues") or []) or (r.get("error") or "")
        head.append(rec)
        for i, it in enumerate(inv.get("line_items") or [], 1):
            items.append({"ファイル": r["file"], "行": i, "品名": it["description"], "数量": it["quantity"],
                          "単価": it["unit_price"], "金額": it["amount"]})

    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        pd.DataFrame(head).to_excel(xw, sheet_name="請求書一覧", index=False)
        pd.DataFrame(items, columns=["ファイル", "行", "品名", "数量", "単価", "金額"]).to_excel(
            xw, sheet_name="明細", index=False)
        for ws in xw.book.worksheets:
            ws.freeze_panes = "B2"
            for cell in ws[1]:
                cell.font = Font(bold=True)
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col) * 1.6 + 2
                ws.column_dimensions[get_column_letter(col[0].column)].width = min(width, 60)
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    if isinstance(c.value, int):
                        c.number_format = "#,##0"
        ws = xw.book["請求書一覧"]
        review_col = list(head[0]).index("要確認") + 1 if head else None
        if review_col:
            for row in ws.iter_rows(min_row=2):
                if row[review_col - 1].value:
                    for c in row:
                        c.fill = REVIEW_FILL
