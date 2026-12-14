"""コマンドライン。

  python -m invoice_extractor generate --out data/sample --n 60
  python -m invoice_extractor extract data/sample --provider ollama --out results/ollama.xlsx
  python -m invoice_extractor evaluate --labels data/sample/labels.jsonl results/ollama.jsonl results/regex.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .export import read_jsonl, to_excel


def cmd_generate(a) -> None:
    from .sample_data import generate

    path = generate(Path(a.out), n=a.n, seed=a.seed)
    print(f"{a.n} 枚の請求書と正解データを作成しました: {path}")


def _pdf_list(target: Path, limit: int | None) -> list[Path]:
    pdfs = [target] if target.is_file() else sorted(target.glob("*.pdf"))
    return pdfs[:limit] if limit else pdfs


def cmd_extract(a) -> None:
    from .extractor import check_consistency, extract
    from .pdf_text import pdf_to_text

    out_xlsx = Path(a.out)
    out_jsonl = out_xlsx.with_suffix(".jsonl")
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    done = {r["file"] for r in read_jsonl(out_jsonl)}  # 途中で止まっても続きから再開できる
    pdfs = [p for p in _pdf_list(Path(a.target), a.limit) if p.name not in done]
    if done:
        print(f"処理済み {len(done)} 件をスキップします。")

    provider = None
    if a.provider != "regex":
        from .providers import make_provider

        provider = make_provider(a.provider, a.model)

    for i, pdf in enumerate(pdfs, 1):
        text = pdf_to_text(pdf)
        if provider is None:
            from .baseline import extract_regex

            inv = extract_regex(text)
            row = {"file": pdf.name, "provider": "regex", "model": None, "invoice": inv.model_dump(),
                   "issues": check_consistency(inv), "attempts": 1, "seconds": 0.0,
                   "input_tokens": 0, "output_tokens": 0, "error": None}
        else:
            r = extract(text, provider, max_retries=a.max_retries)
            row = {"file": pdf.name, "provider": provider.name, "model": provider.model,
                   "invoice": r.invoice.model_dump() if r.invoice else None, "issues": r.issues,
                   "history": r.history, "attempts": r.attempts, "seconds": round(r.seconds, 2),
                   "input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
                   "error": r.error}
        with out_jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        flag = "要確認" if (row["issues"] or row["error"]) else "OK"
        print(f"[{i}/{len(pdfs)}] {pdf.name}  {flag}  {row['seconds']}秒  試行{row['attempts']}回", flush=True)

    rows = read_jsonl(out_jsonl)
    to_excel(rows, out_xlsx)
    print(f"Excel を出力しました: {out_xlsx}（{len(rows)} 件）")


def cmd_evaluate(a) -> None:
    from .evaluate import evaluate_runs

    report = evaluate_runs(Path(a.labels), [Path(p) for p in a.predictions], Path(a.out))
    print(report)
    print(f"\nレポートを保存しました: {a.out}")


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="invoice_extractor", description="請求書 PDF の項目抽出ツール")
    sub = ap.add_subparsers(required=True)

    g = sub.add_parser("generate", help="評価用のダミー請求書と正解データを作る")
    g.add_argument("--out", default="data/sample")
    g.add_argument("--n", type=int, default=60)
    g.add_argument("--seed", type=int, default=42)
    g.set_defaults(func=cmd_generate)

    e = sub.add_parser("extract", help="PDF から項目を抜き出して Excel に出力する")
    e.add_argument("target", help="PDF ファイルか、PDF の入ったフォルダ")
    e.add_argument("--provider", choices=["ollama", "claude", "openai", "regex"], default="ollama")
    e.add_argument("--model", help="モデル名（省略時: ollama=qwen3.5:9b, claude=claude-opus-5-5）")
    e.add_argument("--out", default="results/output.xlsx", help="出力先 Excel（同名の .jsonl も作る）")
    e.add_argument("--max-retries", type=int, default=2, help="矛盾があったときのやり直し回数")
    e.add_argument("--limit", type=int, help="先頭から何件処理するか")
    e.set_defaults(func=cmd_extract)

    v = sub.add_parser("evaluate", help="正解データと比べて精度を測る")
    v.add_argument("predictions", nargs="+", help="extract が出力した .jsonl（複数指定で比較）")
    v.add_argument("--labels", default="data/sample/labels.jsonl")
    v.add_argument("--out", default="results/report.md")
    v.set_defaults(func=cmd_evaluate)

    a = ap.parse_args(argv)
    a.func(a)
