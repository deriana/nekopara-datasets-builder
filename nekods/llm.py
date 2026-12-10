"""Klien LLM minimal (stdlib): Ollama native atau endpoint OpenAI-compatible (llama-server, cloud)."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request


class LLM:
    def __init__(self, url: str = "http://localhost:11434", model: str = "qwen3:8b", api: str = "ollama",
                 api_key_env: str = "OPENAI_API_KEY", temperature: float = 0.2, timeout: float = 300,
                 num_ctx: int = 8192, retries: int = 2):
        self.url, self.model, self.api = url.rstrip("/"), model, api
        self.key = os.environ.get(api_key_env, "")
        self.temperature, self.timeout, self.num_ctx, self.retries = temperature, timeout, num_ctx, retries

    def _post(self, path: str, payload: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.key and self.api == "openai":
            headers["Authorization"] = f"Bearer {self.key}"
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def chat(self, messages: list[dict], json_mode: bool = True) -> str:
        last = None
        for attempt in range(self.retries + 1):
            try:
                if self.api == "ollama":
                    p = {"model": self.model, "messages": messages, "stream": False, "think": False,
                         "options": {"temperature": self.temperature, "num_ctx": self.num_ctx}}
                    if json_mode:
                        p["format"] = "json"
                    return self._post("/api/chat", p)["message"]["content"]
                p = {"model": self.model, "messages": messages, "temperature": self.temperature}
                if json_mode:
                    p["response_format"] = {"type": "json_object"}
                return self._post("/v1/chat/completions", p)["choices"][0]["message"]["content"]
            except Exception as e:  # noqa: BLE001 — jaringan / server sibuk
                last = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"LLM gagal setelah {self.retries + 1} percobaan: {last}")

    def chat_json(self, messages: list[dict]) -> dict:
        return parse_json(self.chat(messages, json_mode=True))


def parse_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if not m:
            raise
        return json.loads(m.group(0))
