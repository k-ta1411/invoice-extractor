"""評価用のダミー請求書 PDF と正解データを生成する。

会社名・住所・番号はすべて架空。書式の異なる 3 種類のテンプレートを使い、
実務で起きがちな「ゆれ」（和暦、ラベルの違い、見積番号などの紛らわしい
数字、2 段組みのレイアウト、軽減税率の混在、項目の欠落）を入れている。
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .schema import Invoice, LineItem

FONT = "JP"
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/msgothic.ttc", 0),
    ("C:/Windows/Fonts/YuGothM.ttc", 0),
    ("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
]


def _register_font() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    for path, index in _FONT_CANDIDATES:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(FONT, path, subfontIndex=index))
            return
    # フォントファイルが無い環境では reportlab 内蔵の CID フォントを使う
    pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
    global FONT_NAME
    FONT_NAME = "HeiseiKakuGo-W5"


FONT_NAME = FONT

CORES = ["みどり", "あおば", "ひかり", "つばさ", "こだま", "さくら", "はるか", "いろは", "やまびこ", "ほしぞら", "かなで", "しずく"]
SUFFIXES = ["システムズ", "デザイン", "商事", "ラボ", "ソリューションズ", "企画", "工房", "物流", "テクノロジー", "コンサルティング"]
FORMS = ["株式会社", "合同会社", "有限会社"]
CITIES = ["東京都千代田区架空町1-2-3", "大阪府大阪市北区見本町4-5-6", "愛知県名古屋市中区試験町7-8-9", "福岡県福岡市博多区仮町2-4-6"]

ITEMS_STANDARD = [
    ("Webサイト保守費（月額）", 1, 50000),
    ("システム開発費", 1, 300000),
    ("データ入力作業", 120, 150),
    ("デザイン制作費", 3, 25000),
    ("サーバー利用料", 1, 12000),
    ("コンサルティング費", 4, 30000),
    ("翻訳作業（1ページ）", 15, 3500),
    ("撮影費", 2, 40000),
    ("交通費", 1, 4820),
]
ITEMS_REDUCED = [  # 軽減税率（8%）対象
    ("会議用弁当", 12, 980),
    ("ペットボトル飲料", 24, 140),
    ("菓子詰め合わせ", 3, 2500),
]


def company_name(rng: random.Random) -> str:
    form = rng.choice(FORMS)
    core = rng.choice(CORES) + rng.choice(SUFFIXES)
    return f"{form}{core}" if rng.random() < 0.6 else f"{core}{form}"


def reg_number(rng: random.Random) -> str:
    return "T" + "".join(str(rng.randint(0, 9)) for _ in range(13))


def wareki(d: date) -> str:
    return f"令和{d.year - 2018}年{d.month}月{d.day}日"


def yen_a(n: int) -> str:
    return f"¥{n:,}"


@dataclass
class Generated:
    invoice: Invoice
    template: str
    tax_rates: list[int]  # 各明細の税率（10 or 8）
    extras: dict


def _make_invoice(rng: random.Random, template: str) -> Generated:
    vendor = company_name(rng)
    client = company_name(rng)
    while client == vendor:
        client = company_name(rng)

    issue = date(2025, 10, 1) + timedelta(days=rng.randint(0, 240))
    due = (issue.replace(day=1) + timedelta(days=62)).replace(day=1) - timedelta(days=1)  # 翌月末

    n_items = rng.randint(1, 5)
    picked = rng.sample(ITEMS_STANDARD, n_items)
    rates = [10] * n_items
    if template == "B" and rng.random() < 0.7:
        extra = rng.sample(ITEMS_REDUCED, rng.randint(1, 2))
        picked += extra
        rates += [8] * len(extra)

    items = []
    for desc, qty, price in picked:
        q = qty if qty > 1 else rng.choice([1, 1, 2])
        p = int(round(price * rng.uniform(0.8, 1.3), -1))
        items.append(LineItem(description=desc, quantity=q, unit_price=p, amount=int(q * p)))

    sub10 = sum(it.amount for it, r in zip(items, rates) if r == 10)
    sub8 = sum(it.amount for it, r in zip(items, rates) if r == 8)
    tax = int(sub10 * 0.10) + int(sub8 * 0.08)
    subtotal = sub10 + sub8

    has_reg = not (template == "C" and rng.random() < 0.3)
    has_due = not (template == "C" and rng.random() < 0.5)

    if template == "A":
        number = f"INV-{issue.year}-{rng.randint(1, 9999):04d}"
    elif template == "B":
        number = f"{issue.year}-B-{rng.randint(1, 999):03d}"
    else:
        number = f"{rng.randint(1, 99999):07d}"

    inv = Invoice(
        invoice_number=number,
        issue_date=issue.isoformat(),
        due_date=due.isoformat() if has_due else None,
        vendor_name=vendor,
        vendor_registration_number=reg_number(rng) if has_reg else None,
        client_name=client,
        subtotal=subtotal,
        tax=tax,
        total=subtotal + tax,
        line_items=items,
    )
    extras = {
        "sub10": sub10,
        "sub8": sub8,
        "tax10": int(sub10 * 0.10),
        "tax8": int(sub8 * 0.08),
        "city": rng.choice(CITIES),
        "tel": f"0{rng.randint(3, 9)}-{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}",
        "account": f"{rng.randint(1000000, 9999999)}",
        "quote": f"Q-{issue.year - 1}-{rng.randint(100, 999)}",
        "subject": rng.choice(["Web運用支援業務", "システム改修業務", "販促物制作", "データ整備業務"]),
    }
    return Generated(inv, template, rates, extras)


# ---------------------------------------------------------------- 描画


def _txt(c: canvas.Canvas, x: float, y: float, s: str, size: int = 10, right: bool = False) -> None:
    c.setFont(FONT_NAME, size)
    if right:
        c.drawRightString(x, y, s)
    else:
        c.drawString(x, y, s)


def _draw_items(c, g: Generated, y: float, money, mark_reduced: bool = False) -> float:
    _txt(c, 50, y, "品名")
    _txt(c, 330, y, "数量", right=True)
    _txt(c, 430, y, "単価", right=True)
    _txt(c, 540, y, "金額", right=True)
    c.line(50, y - 4, 545, y - 4)
    y -= 20
    for it, rate in zip(g.invoice.line_items, g.tax_rates):
        name = it.description + (" ※" if mark_reduced and rate == 8 else "")
        _txt(c, 50, y, name)
        _txt(c, 330, y, f"{it.quantity:g}", right=True)
        _txt(c, 430, y, money(it.unit_price), right=True)
        _txt(c, 540, y, money(it.amount), right=True)
        y -= 18
    c.line(50, y + 10, 545, y + 10)
    return y - 10


def _draw_a(c, g: Generated) -> None:
    inv, ex = g.invoice, g.extras
    issue = date.fromisoformat(inv.issue_date)
    due = date.fromisoformat(inv.due_date)
    _txt(c, 297, 790, "請 求 書", 20)
    _txt(c, 545, 760, f"請求書番号: {inv.invoice_number}", right=True)
    _txt(c, 545, 745, f"発行日: {issue.year}年{issue.month}月{issue.day}日", right=True)
    _txt(c, 50, 715, f"{inv.client_name} 御中", 13)
    _txt(c, 350, 700, inv.vendor_name, 11)
    _txt(c, 350, 686, ex["city"], 9)
    _txt(c, 350, 672, f"TEL {ex['tel']}", 9)
    _txt(c, 350, 658, f"登録番号: {inv.vendor_registration_number}", 9)
    _txt(c, 50, 685, "下記のとおりご請求申し上げます。")
    _txt(c, 50, 655, f"ご請求金額  {yen_a(inv.total)}-", 14)
    _txt(c, 50, 630, f"お支払期限: {due.year}年{due.month}月{due.day}日")
    y = _draw_items(c, g, 600, yen_a)
    _txt(c, 430, y, "小計", right=True)
    _txt(c, 540, y, yen_a(inv.subtotal), right=True)
    _txt(c, 430, y - 18, "消費税(10%)", right=True)
    _txt(c, 540, y - 18, yen_a(inv.tax), right=True)
    _txt(c, 430, y - 36, "合計", right=True)
    _txt(c, 540, y - 36, yen_a(inv.total), right=True)
    _txt(c, 50, y - 80, f"振込先: 架空銀行 本店営業部 普通 {ex['account']}")


def _draw_b(c, g: Generated) -> None:
    inv, ex = g.invoice, g.extras
    yen = lambda n: f"{n:,}円"  # noqa: E731
    _txt(c, 50, 790, "ご請求書", 18)
    _txt(c, 545, 790, f"No. {inv.invoice_number}", right=True)
    _txt(c, 545, 775, f"請求日 {wareki(date.fromisoformat(inv.issue_date))}", right=True)
    _txt(c, 50, 745, f"{inv.client_name} 御中", 13)
    _txt(c, 50, 715, "平素は格別のお引き立てを賜り、厚く御礼申し上げます。", 9)
    _txt(c, 50, 690, f"ご請求金額（税込）  {yen(inv.total)}", 14)
    _txt(c, 50, 670, f"お振込期限  {wareki(date.fromisoformat(inv.due_date))}")
    y = _draw_items(c, g, 640, yen, mark_reduced=True)
    rows = [("10%対象（税抜）", ex["sub10"]), ("　消費税（10%）", ex["tax10"])]
    if ex["sub8"]:
        rows += [("8%対象（税抜）", ex["sub8"]), ("　消費税（8%）", ex["tax8"])]
    rows += [("小計（税抜）", inv.subtotal), ("消費税合計", inv.tax), ("合計（税込）", inv.total)]
    for label, val in rows:
        _txt(c, 430, y, label, right=True)
        _txt(c, 540, y, yen(val), right=True)
        y -= 16
    if ex["sub8"]:
        _txt(c, 50, y, "※は軽減税率（8%）対象品目です。", 9)
    y -= 50
    _txt(c, 50, y, "【発行元】", 9)
    _txt(c, 50, y - 16, inv.vendor_name, 11)
    _txt(c, 50, y - 32, ex["city"] + f"  TEL {ex['tel']}", 9)
    _txt(c, 50, y - 48, f"適格請求書発行事業者登録番号 {inv.vendor_registration_number}", 9)


def _draw_c(c, g: Generated) -> None:
    inv, ex = g.invoice, g.extras
    money = lambda n: f"{n:,}"  # noqa: E731
    slash = lambda d: f"{d.year}/{d.month}/{d.day}"  # noqa: E731
    _txt(c, 50, 800, inv.vendor_name, 14)
    _txt(c, 50, 785, ex["city"], 9)
    _txt(c, 50, 772, f"TEL {ex['tel']}", 9)
    if inv.vendor_registration_number:
        _txt(c, 50, 759, f"登録番号 {inv.vendor_registration_number}", 9)
    _txt(c, 545, 800, "INVOICE / 請求書", 16, right=True)
    _txt(c, 545, 780, f"見積番号: {ex['quote']}", 9, right=True)
    _txt(c, 545, 767, f"請求番号: {inv.invoice_number}", 9, right=True)
    _txt(c, 545, 754, f"請求日 {slash(date.fromisoformat(inv.issue_date))}", 9, right=True)
    _txt(c, 50, 715, f"{inv.client_name} 様", 13)
    _txt(c, 50, 695, f"件名: {ex['subject']}")
    y = _draw_items(c, g, 665, money)
    _txt(c, 430, y, "税抜金額", right=True)
    _txt(c, 540, y, money(inv.subtotal), right=True)
    _txt(c, 430, y - 18, "消費税", right=True)
    _txt(c, 540, y - 18, money(inv.tax), right=True)
    _txt(c, 430, y - 36, "税込合計", right=True)
    _txt(c, 540, y - 36, money(inv.total), right=True)
    y -= 80
    if inv.due_date:
        _txt(c, 50, y, f"お支払期日 {slash(date.fromisoformat(inv.due_date))}")
        y -= 18
    _txt(c, 50, y, f"お振込先 架空信用金庫 中央支店 口座番号 {ex['account']}（金額単位: 円）")


DRAWERS = {"A": _draw_a, "B": _draw_b, "C": _draw_c}


def generate(out_dir: Path, n: int = 60, seed: int = 42) -> Path:
    """n 枚の請求書 PDF と labels.jsonl（正解データ）を out_dir に作る。"""
    _register_font()
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_path = out_dir / "labels.jsonl"
    with labels_path.open("w", encoding="utf-8") as f:
        for i in range(n):
            template = "ABC"[i % 3]
            g = _make_invoice(rng, template)
            name = f"invoice_{i + 1:03d}.pdf"
            c = canvas.Canvas(str(out_dir / name), pagesize=A4)
            DRAWERS[template](c, g)
            c.showPage()
            c.save()
            row = {"file": name, "template": template, "invoice": g.invoice.model_dump()}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return labels_path
