"""Thin, lazily-initialised OpenAI wrapper (lets modules import without an API key)."""

from __future__ import annotations

from functools import lru_cache

from openai import OpenAI

from src.config import OPENAI_API_KEY, OPENAI_MODEL


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env and add your key.")
    return OpenAI(api_key=OPENAI_API_KEY)


def chat(system_prompt: str, user_prompt: str, temperature: float = 0, json_mode: bool = False) -> str:
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    response = get_client().chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        **kwargs,
    )
    return response.choices[0].message.content.strip()
