"""正解データとの比較で精度を測り、Markdown のレポートにまとめる。

- 項目ごとの正答率と 95% 信頼区間（Clopper-Pearson 法）
- 書式（テンプレート）ごとの正答率
- 全項目が正しかった請求書の割合
- 「要確認」フラグが誤りをどれだけ拾えたか（人が見るべき行を絞れるか）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scipy.stats import beta

from .export import read_jsonl
from .normalize import normalize_field
from .schema import EVAL_FIELDS, FIELD_LABELS_JA


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    lo = 0.0 if k == 0 else beta.ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - alpha / 2, k + 1, n - k)
    return float(lo), float(hi)


def fmt_rate(k: int, n: int) -> str:
    if n == 0:
        return "-"
    lo, hi = clopper_pearson(k, n)
    return f"{k / n:.1%} [{lo:.0%}–{hi:.0%}]"


@dataclass
class DocScore:
    file: str
    template: str
    correct: dict[str, bool]
    flagged: bool
    seconds: float
    tokens: int
    attempts: int
    pred: dict
    truth: dict

    @property
    def all_correct(self) -> bool:
        return all(self.correct.values())


def score_run(labels: dict[str, dict], preds: list[dict]) -> list[DocScore]:
    scores = []
    for p in preds:
        lab = labels.get(p["file"])
        if lab is None:
            continue
        truth, pred = lab["invoice"], p.get("invoice") or {}
        correct = {f: normalize_field(f, pred.get(f)) == normalize_field(f, truth.get(f)) for f in EVAL_FIELDS}
        scores.append(DocScore(
            file=p["file"], template=lab["template"], correct=correct,
            flagged=bool(p.get("issues") or p.get("error") or not pred),
            seconds=p.get("seconds", 0.0), tokens=p.get("input_tokens", 0) + p.get("output_tokens", 0),
            attempts=p.get("attempts", 1), pred=pred, truth=truth,
        ))
    return scores


def _run_name(path: Path, preds: list[dict]) -> str:
    if preds and preds[0].get("model"):
        return f"{preds[0]['provider']} ({preds[0]['model']})"
    return preds[0]["provider"] if preds else path.stem


def evaluate_runs(labels_path: Path, pred_paths: list[Path], out: Path) -> str:
    labels = {r["file"]: r for r in read_jsonl(labels_path)}
    runs = []
    for p in pred_paths:
        preds = read_jsonl(p)
        runs.append((_run_name(p, preds), score_run(labels, preds)))

    md: list[str] = ["# 請求書抽出 精度評価レポート", ""]
    md.append("正答率の [ ] 内は 95% 信頼区間（Clopper-Pearson 法）。値は表記ゆれ（日付形式・カンマ・敬称など）を正規化してから完全一致で比較。")
    md.append("")

    header = "| 項目 | " + " | ".join(name for name, _ in runs) + " |"
    sep = "|---|" + "---|" * len(runs)
    md += ["## 項目ごとの正答率", "", header, sep]
    for f in EVAL_FIELDS:
        cells = [fmt_rate(sum(s.correct[f] for s in sc), len(sc)) for _, sc in runs]
        md.append(f"| {FIELD_LABELS_JA[f]} | " + " | ".join(cells) + " |")
    cells = [fmt_rate(sum(s.all_correct for s in sc), len(sc)) for _, sc in runs]
    md.append("| **全項目正解の請求書** | " + " | ".join(f"**{c}**" for c in cells) + " |")
    md.append("")

    md += ["## 書式（テンプレート）ごとの正答率（全項目の平均）", "", header.replace("項目", "書式"), sep]
    desc = {"A": "A: 標準的な書式", "B": "B: 和暦・軽減税率・発行元が下", "C": "C: 発行元が上・見積番号あり・項目欠落あり"}
    for t in "ABC":
        cells = []
        for _, sc in runs:
            sub = [s for s in sc if s.template == t]
            k = sum(sum(s.correct.values()) for s in sub)
            cells.append(fmt_rate(k, len(sub) * len(EVAL_FIELDS)))
        md.append(f"| {desc[t]} | " + " | ".join(cells) + " |")
    md.append("")

    md += ["## 処理量と「要確認」フラグの効き目", "", "| 指標 | " + " | ".join(n for n, _ in runs) + " |", sep]
    rows = {
        "評価した請求書の数": lambda sc: str(len(sc)),
        "1 枚あたりの平均処理時間": lambda sc: f"{sum(s.seconds for s in sc) / max(len(sc), 1):.1f} 秒",
        "1 枚あたりの平均トークン数": lambda sc: f"{sum(s.tokens for s in sc) / max(len(sc), 1):,.0f}",
        "やり直しが発生した割合": lambda sc: fmt_rate(sum(s.attempts > 1 for s in sc), len(sc)),
        "要確認になった割合": lambda sc: fmt_rate(sum(s.flagged for s in sc), len(sc)),
        "誤りを含む請求書のうち要確認で拾えた割合": lambda sc: fmt_rate(
            sum(s.flagged and not s.all_correct for s in sc), sum(not s.all_correct for s in sc)),
        "要確認なしの請求書の全項目正解率": lambda sc: fmt_rate(
            sum(s.all_correct and not s.flagged for s in sc), sum(not s.flagged for s in sc)),
    }
    for label, fn in rows.items():
        md.append(f"| {label} | " + " | ".join(fn(sc) for _, sc in runs) + " |")
    md.append("")

    md += ["## 誤りの例（各方式 最大 10 件）", ""]
    for name, sc in runs:
        errs = [(s, f) for s in sc for f in EVAL_FIELDS if not s.correct[f]]
        md.append(f"### {name}（誤り {len(errs)} 件）")
        md.append("")
        if not errs:
            md += ["誤りはありませんでした。", ""]
            continue
        md += ["| ファイル | 書式 | 項目 | 正解 | 抽出結果 |", "|---|---|---|---|---|"]
        for s, f in errs[:10]:
            md.append(f"| {s.file} | {s.template} | {FIELD_LABELS_JA[f]} | {s.truth.get(f)} | {s.pred.get(f)} |")
        md.append("")

    text = "\n".join(md)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return text
