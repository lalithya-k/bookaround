import json
import os
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError


SARVAM_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
SARVAM_CHAT_MODEL = "sarvam-105b"


class LLMConfigurationError(RuntimeError):
    pass


@dataclass
class LLMAPIError(RuntimeError):
    message: str
    status_code: int = 502
    retryable: bool = False

    def __str__(self):
        return self.message


@dataclass
class StructuredCompletion:
    value: BaseModel
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class SarvamChatService:
    def __init__(self, api_key=None, timeout_seconds=60.0, transport=None):
        self.api_key = (api_key or os.getenv("SARVAM_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def complete_structured(self, *, messages, response_model, schema_name, max_tokens=1200):
        if not self.api_key or self.api_key.startswith("replace_"):
            raise LLMConfigurationError("Sarvam conversational discovery is not configured")
        payload = {
            "model": SARVAM_CHAT_MODEL,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "reasoning_effort": "none",
            "response_format": {"type": "json_schema", "json_schema": {
                "name": schema_name, "description": "Validated BookAround discovery data",
                "strict": True, "schema": response_model.model_json_schema(),
            }},
        }
        last_error = None
        for attempt in range(2):
            try:
                with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                    response = client.post(SARVAM_CHAT_URL,
                        headers={"api-subscription-key": self.api_key}, json=payload)
            except httpx.TimeoutException as exc:
                raise LLMAPIError("Sarvam conversational discovery timed out", 504, True) from exc
            except httpx.HTTPError as exc:
                raise LLMAPIError("Unable to reach Sarvam conversational discovery", 502, True) from exc
            if response.status_code == 429 or response.status_code >= 500:
                raise LLMAPIError("Sarvam conversational discovery is temporarily unavailable",
                                  response.status_code, True)
            if response.status_code >= 400:
                raise LLMAPIError("Sarvam rejected the conversational discovery request",
                                  response.status_code)
            try:
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                value = response_model.model_validate_json(content)
                usage = body.get("usage") or {}
                prompt = int(usage.get("prompt_tokens") or 0)
                completion = int(usage.get("completion_tokens") or 0)
                total = int(usage.get("total_tokens") or prompt + completion)
                return StructuredCompletion(value, prompt, completion, total)
            except (KeyError, TypeError, ValueError, ValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt == 0:
                    payload["messages"] = [*messages, {"role": "system",
                        "content": "Your previous response was invalid. Return only data matching the supplied schema."}]
        raise LLMAPIError("Sarvam returned malformed structured discovery data") from last_error
