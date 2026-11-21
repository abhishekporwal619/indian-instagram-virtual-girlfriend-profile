"""Local text generation client (llama.cpp / OpenAI-compatible, loopback only)."""

from __future__ import annotations

import httpx

from ..config import get_settings
from ..netguard import EgressBlocked, async_client, sync_client


class TextError(RuntimeError):
    pass


class TextClient:
    """Calls the local llama.cpp server. Never a cloud endpoint (netguard enforces loopback)."""

    def __init__(self, base_url: str | None = None, model: str | None = None, api_key: str | None = None):
        s = get_settings()
        self.base_url = (base_url or s.llm_base_url).rstrip("/")
        self.model = model or s.llm_model
        self.api_key = api_key if api_key is not None else s.llm_api_key
        self.timeout = s.llm_timeout_s

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def generate(
        self,
        system: str,
        prompt: str,
        *,
        max_tokens: int = 512,
        temperature: float = 0.7,
    ) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            # the local Qwen models are reasoning models; disable the thinking trace so
            # short creative generations return the answer instead of a long rationale.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        with sync_client(timeout=self.timeout) as client:
            try:
                r = client.post(f"{self.base_url}/chat/completions", json=body, headers=self._headers())
            except EgressBlocked as exc:
                raise TextError(f"refused non-loopback text endpoint: {exc}") from exc
        if r.status_code != 200:
            raise TextError(f"local LLM returned {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise TextError(f"malformed local LLM response: {data!r}") from exc

    async def agenerate(self, system: str, prompt: str, **kwargs) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": kwargs.get("max_tokens", 512),
            "temperature": kwargs.get("temperature", 0.7),
            "chat_template_kwargs": {"enable_thinking": False},
        }
        async with async_client(timeout=self.timeout) as client:
            r = await client.post(
                f"{self.base_url}/chat/completions", json=body, headers=self._headers()
            )
        if r.status_code != 200:
            raise TextError(f"local LLM returned {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"]
