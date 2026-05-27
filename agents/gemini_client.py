"""Gemini API client wrapper with Google Search grounding support.

Provides a clean interface for all Gemini calls in the pipeline:
- Standard text generation
- Grounded generation (with Google Search)
- Structured JSON output
- Cost tracking and retry logic

Uses the `google-genai` SDK (the recommended package as of 2025+).
"""
from __future__ import annotations

import inspect
import json
import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel

# Load .env from project root
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path)

from google import genai
from google.genai import types


# ── Model defaults ──
MODEL_FLASH = "gemini-2.5-flash"
MODEL_PRO = "gemini-2.5-pro"

# Rough cost estimates (USD per 1M tokens) for logging purposes.
# These are approximate and may change — used only for user cost tracking.
_COST_PER_1M = {
    MODEL_FLASH: {"input": 0.15, "output": 0.60},
    MODEL_PRO:   {"input": 1.25, "output": 5.00},
}

MAX_RETRIES = 3
RETRY_DELAY = 2.0  # seconds


class GeminiClient:
    """Wrapper around the google-genai SDK for Gemini API calls.

    Usage:
        client = GeminiClient()
        text = client.call("Summarise the Mughal Empire", model=MODEL_PRO)
        grounded = client.call_with_search("Latest news on AI", model=MODEL_FLASH)
        data = client.call_json("Return scene analysis as JSON", schema={...})
    """

    def __init__(self, api_key: str | None = None, cost_log: Path | None = None):
        key = api_key or os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise ValueError(
                "GEMINI_API_KEY not set. "
                "Copy .env.example to .env and add your key."
            )
        self._client = genai.Client(api_key=key)
        self._total_cost = 0.0
        self._cost_log = cost_log  # Optional path to append cost entries

    # ──────────────────────────────────────────────── public API

    def call(
        self,
        prompt: str,
        *,
        system: str | None = None,
        model: str = MODEL_PRO,
        temperature: float = 0.7,
        max_tokens: int = 8192,
        response_mime_type: str | None = None,
    ) -> str:
        """Standard text generation (no grounding)."""
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type=response_mime_type,
        )
        return self._generate(model, prompt, config)

    def call_with_search(
        self,
        prompt: str,
        *,
        system: str | None = None,
        model: str = MODEL_PRO,
        temperature: float = 0.4,
        max_tokens: int = 8192,
    ) -> tuple[str, list[str]]:
        """Text generation with Google Search grounding.

        Returns (response_text, list_of_source_urls).
        """
        search_tool = types.Tool(google_search=types.GoogleSearch())
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            tools=[search_tool],
        )
        response = self._generate_raw(model, prompt, config)
        text = response.text or ""

        # Extract grounding source URLs
        sources: list[str] = []
        if response.candidates:
            candidate = response.candidates[0]
            meta = getattr(candidate, "grounding_metadata", None)
            if meta:
                chunks = getattr(meta, "grounding_chunks", None) or []
                for chunk in chunks:
                    web = getattr(chunk, "web", None)
                    if web and getattr(web, "uri", None):
                        sources.append(web.uri)

        self._log_cost(model, prompt, text)
        return text, sources

    def call_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        model: str = MODEL_PRO,
        temperature: float = 0.3,
        max_tokens: int = 8192,
        response_schema: Any | None = None,
    ) -> Any:
        """Generate and parse a JSON response.

        Behavior depends on `response_schema`:
          - **Pydantic class** (subclass of `BaseModel`): Gemini constrains
            output to the model's JSON schema; this method returns a parsed
            instance of that class. Call sites use attribute access and
            should convert to dict via `.model_dump(mode="json")` when
            writing to state or files.
          - **dict / Schema object**: passed straight through; method
            returns a parsed dict.
          - **None**: system prompt is augmented with a JSON-only nudge and
            the response is parsed leniently into a dict.
        """
        is_pydantic = (
            response_schema is not None
            and inspect.isclass(response_schema)
            and issubclass(response_schema, BaseModel)
        )

        if response_schema is None and system:
            system = system + "\n\nIMPORTANT: Return ONLY valid JSON. No markdown, no explanation."
        elif response_schema is None:
            system = "Return ONLY valid JSON. No markdown, no explanation."

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            response_schema=response_schema,
        )

        response = self._generate_raw(model, prompt, config)
        raw = response.text or ""
        self._log_cost(model, prompt, raw)

        if is_pydantic:
            parsed = getattr(response, "parsed", None)
            if parsed is not None:
                return parsed
            try:
                return response_schema.model_validate_json(raw)
            except Exception as e:
                preview = raw[:500].replace("\n", " ")
                raise RuntimeError(
                    f"Gemini response did not match {response_schema.__name__} schema: {e}. "
                    f"First 500 chars: {preview!r}"
                ) from e

        try:
            return _parse_json(raw)
        except json.JSONDecodeError as e:
            preview = raw[:500].replace("\n", " ")
            raise RuntimeError(
                f"Gemini returned malformed JSON ({e.msg} at pos {e.pos}). "
                f"First 500 chars: {preview!r}"
            ) from e

    @property
    def total_cost_usd(self) -> float:
        """Running total of estimated API cost in USD."""
        return self._total_cost

    # ──────────────────────────────────────────────── internals

    def _generate(self, model: str, prompt: str, config: types.GenerateContentConfig) -> str:
        """Generate text with retry logic."""
        response = self._generate_raw(model, prompt, config)
        text = response.text or ""
        self._log_cost(model, prompt, text)
        return text

    def _generate_raw(
        self, model: str, prompt: str, config: types.GenerateContentConfig
    ) -> Any:
        """Raw generate_content call with retries."""
        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                response = self._client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=config,
                )
                return response
            except Exception as e:
                last_error = e
                if attempt < MAX_RETRIES - 1:
                    wait = RETRY_DELAY * (2 ** attempt)
                    print(f"  ⚠ Gemini API error (attempt {attempt + 1}): {e}")
                    print(f"    Retrying in {wait:.0f}s...")
                    time.sleep(wait)
        raise RuntimeError(
            f"Gemini API failed after {MAX_RETRIES} attempts: {last_error}"
        ) from last_error

    def _log_cost(self, model: str, prompt: str, response: str) -> None:
        """Estimate and log API cost.

        Blends two char/token ratios based on script:
          - Devanagari (U+0900..U+097F): ~1.5 chars/token
          - Everything else: ~4.0 chars/token
        Hindi-heavy outputs (scriptwriter) were undercounted by ~40%
        when using a flat 3 chars/token average.
        """
        input_tokens = _estimate_tokens(prompt)
        output_tokens = _estimate_tokens(response)

        rates = _COST_PER_1M.get(model, _COST_PER_1M[MODEL_PRO])
        cost = (input_tokens * rates["input"] + output_tokens * rates["output"]) / 1_000_000
        self._total_cost += cost

        if self._cost_log:
            try:
                with open(self._cost_log, "a", encoding="utf-8") as f:
                    f.write(
                        f"{model} | in≈{input_tokens:.0f}tok | out≈{output_tokens:.0f}tok | "
                        f"≈${cost:.4f} | total≈${self._total_cost:.4f}\n"
                    )
            except Exception:
                pass  # Non-critical


def _estimate_tokens(text: str) -> float:
    if not text:
        return 0.0
    devanagari = sum(1 for ch in text if "ऀ" <= ch <= "ॿ")
    other = len(text) - devanagari
    return devanagari / 1.5 + other / 4.0


def _parse_json(text: str) -> Any:
    """Extract and parse JSON from model output, handling code fences."""
    cleaned = text.strip()

    # Strip markdown code fences if present
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        # Remove first line (```json or ```) and last line (```)
        if lines[-1].strip() == "```":
            lines = lines[1:-1]
        else:
            lines = lines[1:]
        cleaned = "\n".join(lines).strip()

    return json.loads(cleaned)
