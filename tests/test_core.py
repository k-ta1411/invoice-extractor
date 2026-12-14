import json
from pathlib import Path

import pytest

from invoice_extractor.baseline import extract_regex
from invoice_extractor.evaluate import clopper_pearson, evaluate_runs
from invoice_extractor.export import read_jsonl, to_excel
from invoice_extractor.extractor import check_consistency, extract
from invoice_extractor.normalize import norm_amount, norm_code, norm_date, norm_name
from invoice_extractor.pdf_text import pdf_to_text
from invoice_extractor.providers import Provider, Usage
from invoice_extractor.sample_data import generate
from invoice_extractor.schema import Invoice, LineItem


def make_invoice(**kw) -> Invoice:
    base = dict(
        invoice_number="INV-1", issue_date="2026-01-05", due_date="2026-02-28",
        vendor_name="株式会社A", vendor_registration_number="T1234567890123", client_name="B合同会社",
        subtotal=1000, tax=100, total=1100,
        line_items=[LineItem(description="作業", quantity=2, unit_price=500, amount=1000)],
    )
    base.update(kw)
    return Invoice(**base)


# ---------------------------------------------------------------- 正規化

@pytest.mark.parametrize("raw,expected", [
    ("2026年1月5日", "2026-01-05"),
    ("2026/1/5", "2026-01-05"),
    ("令和8年1月5日", "2026-01-05"),
    ("令和元年5月1日", "2019-05-01"),
    ("２０２６年１月５日", "2026-01-05"),
    ("2026-01-05", "2026-01-05"),
    (None, None),
])
def test_norm_date(raw, expected):
    assert norm_date(raw) == expected


@pytest.mark.parametrize("raw,expected", [("¥705,397-", 705397), ("379,027円", 379027), (1100, 1100), ("abc", None)])
def test_norm_amount(raw, expected):
    assert norm_amount(raw) == expected


def test_norm_name_and_code():
    assert norm_name("株式会社 さくら商事 御中") == "株式会社さくら商事"
    assert norm_name("ＡＢＣ合同会社様") == "ABC合同会社"
    assert norm_code("No. 2026-b-700") == "2026-B-700"


# ---------------------------------------------------------------- 整合性チェック

def test_consistent_invoice_has_no_issues():
    assert check_consistency(make_invoice()) == []


def test_detects_total_mismatch_and_bad_formats():
    issues = check_consistency(make_invoice(total=1200, issue_date="2026/01/05", vendor_registration_number="123"))
    joined = "\n".join(issues)
    assert "合計" in joined and "YYYY-MM-DD" in joined and "登録番号" in joined


# ---------------------------------------------------------------- 自己修正ループ

class FakeProvider(Provider):
    """1 回目は合計を間違え、指摘されると直す LLM の代わり。"""

    name = "fake"

    def __init__(self, outputs):
        super().__init__("fake-model")
        self.outputs = list(outputs)
        self.calls: list[list[dict]] = []

    def chat(self, system, messages):
        self.calls.append(list(messages))
        return self.outputs.pop(0), Usage(10, 5)


def test_retry_fixes_inconsistency():
    bad = make_invoice(total=9999).model_dump_json()
    good = make_invoice().model_dump_json()
    p = FakeProvider([bad, good])
    r = extract("dummy", p, max_retries=2)
    assert r.attempts == 2 and r.issues == [] and r.invoice.total == 1100
    assert "合計" in p.calls[1][-1]["content"]  # 2 回目には矛盾の内容が伝わっている
    assert r.usage.input_tokens == 20


def test_invalid_json_then_gives_up_and_flags():
    p = FakeProvider(["not json", make_invoice(total=1).model_dump_json(), make_invoice(total=2).model_dump_json()])
    r = extract("dummy", p, max_retries=2)
    assert r.attempts == 3 and r.needs_review and r.invoice is not None


# ---------------------------------------------------------------- 生成・PDF・ベースライン・評価・Excel

@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    d = tmp_path_factory.mktemp("sample")
    generate(d, n=6, seed=1)
    return d


def test_generated_labels_are_consistent(sample):
    rows = read_jsonl(sample / "labels.jsonl")
    assert len(rows) == 6 and {r["template"] for r in rows} == {"A", "B", "C"}
    for r in rows:
        assert check_consistency(Invoice(**r["invoice"])) == [] or r["invoice"]["due_date"] is None


def test_pdf_text_contains_key_values(sample):
    row = read_jsonl(sample / "labels.jsonl")[0]
    text = pdf_to_text(sample / row["file"])
    assert row["invoice"]["vendor_name"] in text
    assert f"{row['invoice']['total']:,}" in text


def test_regex_baseline_handles_standard_template(sample):
    row = read_jsonl(sample / "labels.jsonl")[0]  # 書式 A
    inv = extract_regex(pdf_to_text(sample / row["file"]))
    assert inv.total == row["invoice"]["total"]
    assert inv.client_name == row["invoice"]["client_name"]


def test_clopper_pearson():
    lo, hi = clopper_pearson(30, 30)
    assert hi == 1.0 and 0.88 < lo < 0.89
    lo, hi = clopper_pearson(0, 10)
    assert lo == 0.0 and 0.30 < hi < 0.31


def test_evaluate_and_excel(sample, tmp_path):
    labels = read_jsonl(sample / "labels.jsonl")
    perfect = tmp_path / "perfect.jsonl"
    with perfect.open("w", encoding="utf-8") as f:
        for r in labels:
            f.write(json.dumps({"file": r["file"], "provider": "oracle", "invoice": r["invoice"], "issues": []},
                               ensure_ascii=False) + "\n")
    report = evaluate_runs(sample / "labels.jsonl", [perfect], tmp_path / "report.md")
    assert "**100.0%" in report

    out = tmp_path / "out.xlsx"
    to_excel(read_jsonl(perfect), out)
    import openpyxl

    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["請求書一覧", "明細"]
    assert wb["請求書一覧"].max_row == 7
