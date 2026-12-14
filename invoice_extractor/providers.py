"""LLM の呼び出し口。Ollama（ローカル）・Claude・OpenAI を同じ形で扱う。

どのプロバイダでも「Invoice の JSON スキーマに沿った JSON 文字列」を返す。
"""

from __future__ import annotations

from dataclasses import dataclass

from .schema import Invoice


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __iadd__(self, other: "Usage") -> "Usage":
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        return self


class Provider:
    name = "base"

    def __init__(self, model: str):
        self.model = model

    def chat(self, system: str, messages: list[dict]) -> tuple[str, Usage]:
        """messages は {"role": "user"|"assistant", "content": str} のリスト。"""
        raise NotImplementedError


class OllamaProvider(Provider):
    """ローカル LLM。データを外部に送らない。API 料金はかからない。"""

    name = "ollama"

    def __init__(self, model: str = "qwen3.5:9b", host: str | None = None):
        super().__init__(model)
        import ollama

        self.client = ollama.Client(host=host) if host else ollama.Client()

    def chat(self, system, messages):
        res = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system}, *messages],
            format=Invoice.model_json_schema(),  # 出力をスキーマに固定
            options={"temperature": 0, "seed": 0},  # 再現性のため固定
            think=False,  # 抽出は推論を長く回す必要がないので速度優先
        )
        usage = Usage(res.prompt_eval_count or 0, res.eval_count or 0)
        return res.message.content, usage


class ClaudeProvider(Provider):
    """Anthropic Claude。structured outputs で Invoice 形式に固定する。"""

    name = "claude"

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "low"):
        super().__init__(model)
        import anthropic

        self.client = anthropic.Anthropic()  # ANTHROPIC_API_KEY か `ant auth login` の認証を使う
        self.effort = effort

    def chat(self, system, messages):
        res = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=messages,
            output_format=Invoice,
            output_config={"effort": self.effort},  # 抽出は単純な作業なので low で十分
            # 安全判定で断られたときにサーバ側で別モデルに切り替える
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage = Usage(res.usage.input_tokens, res.usage.output_tokens)
        if res.stop_reason == "refusal" or res.parsed_output is None:
            raise RuntimeError(f"Claude から抽出結果が返りませんでした (stop_reason={res.stop_reason})")
        return res.parsed_output.model_dump_json(), usage


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, model: str):
        super().__init__(model)
        import openai

        self.client = openai.OpenAI()  # OPENAI_API_KEY を使う

    def chat(self, system, messages):
        res = self.client.responses.parse(
            model=self.model,
            instructions=system,
            input=messages,
            text_format=Invoice,
        )
        usage = Usage(res.usage.input_tokens, res.usage.output_tokens)
        if res.output_parsed is None:
            raise RuntimeError("OpenAI から抽出結果が返りませんでした")
        return res.output_parsed.model_dump_json(), usage


def make_provider(name: str, model: str | None) -> Provider:
    if name == "ollama":
        return OllamaProvider(model or "qwen3.5:9b")
    if name == "claude":
        return ClaudeProvider(model or "claude-opus-5-5")
    if name == "openai":
        if not model:
            raise SystemExit("OpenAI を使うときは --model でモデル名を指定してください")
        return OpenAIProvider(model)
    raise SystemExit(f"未対応のプロバイダです: {name}")
