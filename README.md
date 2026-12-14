# 請求書 PDF → Excel 自動入力ツール（AI 抽出・精度評価つき）

請求書の PDF をフォルダに入れて実行すると、**請求書番号・日付・取引先・登録番号・金額・明細**を AI が読み取り、Excel の一覧表にまとめます。

- **社外にデータを出さずに動かせます**：ローカル LLM（Ollama）に対応。API 料金もかかりません。
- **ChatGPT（OpenAI）・Claude にも切り替えられます**：精度や速度を重視するときに使えます。
- **AI の間違いを自動で見つけて直させます**：「小計＋消費税＝合計」などの整合性を点検し、矛盾があれば理由を添えて AI に読み直させます。それでも直らないものは **「要確認」として黄色く表示**し、人が見るべき行を絞り込みます。
- **精度を数字で示します**：正解データと比べた項目ごとの正答率を、信頼区間つきで出します。

> 掲載している請求書・会社名・番号はすべて架空のものです（[生成スクリプト](invoice_extractor/sample_data.py)）。

---

## 精度評価の結果

<!-- RESULTS -->

評価に使ったのは、書式の違う 3 種類の請求書です。わざと「ゆれ」を入れてあります。

| 書式 | 内容 |
|---|---|
| A | 標準的な書式（ラベルが「請求書番号」「発行日」「合計」など） |
| B | 和暦（令和8年…）、10% と 8%（軽減税率）が混在、発行元が下に書かれている |
| C | 発行元が上に書かれている、見積番号や口座番号など紛らわしい数字がある、支払期限・登録番号がないことがある |

**比べたもの**

- **正規表現（ルールベース）**：AI を使わない従来の方法。よくある書式を想定して素直にルールを書いたもの（[baseline.py](invoice_extractor/baseline.py)）
- **ローカル LLM**：Ollama で動かした Qwen3.5 9B（GPU なしのノート PC で実行）

詳しい結果（誤りの例を含む）は [results/report.md](results/report.md) にあります。

---

## 仕組み

```mermaid
flowchart LR
    A[請求書 PDF] --> B[テキスト化<br/>pdfplumber]
    B --> C[LLM で項目抽出<br/>出力は JSON スキーマで固定]
    C --> D{整合性チェック<br/>小計+税=合計 など}
    D -- 矛盾あり --> E[矛盾の内容を伝えて<br/>読み直させる<br/>最大2回]
    E --> C
    D -- 矛盾なし --> F[Excel 出力]
    E -- 直らない --> G[「要確認」として<br/>黄色で表示]
    G --> F
```

### 工夫した点

| 工夫 | 理由 |
|---|---|
| 出力を JSON スキーマで固定（structured outputs） | AI の返答の形式が崩れて処理が止まるのを防ぐ。Ollama・Claude・OpenAI のどれでも同じデータ構造で受け取れる |
| 正解なしで使える整合性チェック | 本番では正解データがない。金額の足し算・日付の形式・登録番号の桁数など「矛盾」なら正解なしで見つけられる |
| 矛盾を伝えて読み直させる（自己修正） | 1 回目の読み違いの多くは、指摘すれば自分で直せる |
| 直らないものは「要確認」にする | AI を 100% 信じるのではなく、人が確認すべき行を絞る。全件を目で見るより大幅に楽になる |
| 表記ゆれを正規化してから採点 | 「2026/1/5」と「2026-01-05」のような見た目の違いで不正解にしない。公平に比べるため |
| 95% 信頼区間を出す | 30 件程度の評価では、正答率の差が偶然の可能性がある。区間が重なるかで判断できる |
| 途中から再開できる | 1 件ずつ結果を保存するので、大量処理の途中で止まっても続きから実行できる |

---

## 使い方

### 1. 準備

```bash
pip install -r requirements.txt
```

使う AI に合わせて、どれか 1 つを準備します。

| 使う AI | 準備 |
|---|---|
| ローカル LLM（Ollama） | [Ollama](https://ollama.com/) を入れて `ollama pull qwen3.5:9b` |
| Claude | `ant auth login` でログイン（または環境変数 `ANTHROPIC_API_KEY` を設定） |
| OpenAI | 環境変数 `OPENAI_API_KEY` を設定 |

### 2. 請求書を読み取って Excel に出力

```bash
# ローカル LLM（データを外に出さない）
python -m invoice_extractor extract 請求書フォルダ --provider ollama --out results/請求書一覧.xlsx

# Claude
python -m invoice_extractor extract 請求書フォルダ --provider claude --out results/claude.xlsx

# OpenAI（モデル名を指定）
python -m invoice_extractor extract 請求書フォルダ --provider openai --model <モデル名> --out results/openai.xlsx
```

出力される Excel には 2 つのシートがあります。

- **請求書一覧**：1 行 = 請求書 1 枚。要確認の行は黄色になり、「確認理由」の列に矛盾の内容が入ります
- **明細**：品名・数量・単価・金額

### 3. 精度を測る（正解データがある場合）

```bash
# 評価用のダミー請求書と正解データを作る
python -m invoice_extractor generate --out data/sample --n 60

# 複数の方式を並べて比べる
python -m invoice_extractor evaluate results/ollama_qwen3.5-9b.jsonl results/regex_baseline.jsonl --out results/report.md
```

### テスト

```bash
pytest
```

---

## 費用の目安

| 方式 | 1 枚あたり |
|---|---|
| ローカル LLM | API 料金 0 円（電気代のみ）。GPU なしのノート PC で約 3 分、GPU があれば数秒〜十数秒 |
| Claude / OpenAI | 1 枚あたりの入力は約 800〜1,000 トークン、出力は数百トークン。モデルにより 1 枚 数円程度（概算） |

※ API の料金は実測ではなく、ローカル LLM で計測したトークン数からの概算です。

---

## 制限事項

- **スキャンした画像の PDF**（文字情報がない PDF）は読めません。OCR の追加か、画像を直接読める AI モデル（Claude・GPT など）での対応が必要です
- 評価は架空データ 30 件で行っています。実際の請求書で使う前に、数十件の正解データを作って精度を確認することをおすすめします（このツールの評価機能がそのまま使えます）

---

## ファイル構成

```
invoice_extractor/
  schema.py        抽出する項目の定義（AI の出力形式）
  pdf_text.py      PDF → テキスト
  providers.py     Ollama / Claude / OpenAI の呼び出し
  extractor.py     抽出・整合性チェック・自己修正ループ
  baseline.py      比較用の正規表現版
  normalize.py     表記ゆれの正規化
  evaluate.py      精度評価（正答率・信頼区間）
  export.py        Excel 出力
  sample_data.py   評価用ダミー請求書の生成
  cli.py           コマンドライン
tests/             自動テスト
data/sample/       ダミー請求書 PDF と正解データ（labels.jsonl）
results/           抽出結果と評価レポート
```
