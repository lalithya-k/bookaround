import json
import os
import logging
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
    code: str = "provider_failure"

    def __str__(self):
        return self.message


@dataclass
class StructuredCompletion:
    value: BaseModel
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    provider_calls: int = 1


def structured_schema(model):
    """Require explicit provider decisions; keep Pydantic defaults for older API clients only."""
    schema = model.model_json_schema()
    def visit(node):
        if isinstance(node, dict):
            node.pop("default", None)
            if "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            for value in node.values(): visit(value)
        elif isinstance(node, list):
            for value in node: visit(value)
    visit(schema)
    return schema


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
                "strict": True, "schema": structured_schema(response_model),
            }},
        }
        last_error = None
        totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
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
                                  502)
            content, finish_reason = None, None
            try:
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                finish_reason = body["choices"][0].get("finish_reason")
                usage = body.get("usage") or {}
                prompt = int(usage.get("prompt_tokens") or 0)
                completion = int(usage.get("completion_tokens") or 0)
                total = int(usage.get("total_tokens") or prompt + completion)
                totals["prompt_tokens"] += prompt
                totals["completion_tokens"] += completion
                totals["total_tokens"] += total
                value = response_model.model_validate_json(content)
                return StructuredCompletion(value, totals["prompt_tokens"], totals["completion_tokens"],
                                            totals["total_tokens"], attempt + 1)
            except (KeyError, IndexError, TypeError, ValueError, ValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                issues = ([{"field": ".".join(map(str, issue["loc"])), "type": issue["type"]}
                           for issue in exc.errors()] if isinstance(exc, ValidationError) else type(exc).__name__)
                logging.getLogger(__name__).warning("Invalid %s response, attempt %s: %s; finish=%s chars=%s fenced=%s",
                    schema_name, attempt + 1, issues,
                    finish_reason,
                    len(content) if isinstance(content, str) else None,
                    content.lstrip().startswith("```") if isinstance(content, str) else False)
                if attempt == 0:
                    if finish_reason == "length":
                        payload["max_tokens"] = min(max_tokens * 2, 4400)
                    # Recover from provider grammar/truncation failures with its
                    # documented JSON mode, retaining the same local schema validation.
                    payload["response_format"] = {"type": "json_object"}
                    payload["messages"] = [*messages, {"role": "system",
                        "content": "Your previous response was invalid or truncated. Return one concise JSON object matching this schema. Keep text short and use few array entries. Schema: " +
                        json.dumps(structured_schema(response_model), ensure_ascii=False)}]
        raise LLMAPIError("Sarvam returned malformed structured discovery data", code="invalid_model_response") from last_error
