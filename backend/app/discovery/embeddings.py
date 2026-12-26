import math
import os
from dataclasses import dataclass

import httpx


SARVAM_EMBEDDINGS_URL = "https://api.sarvam.ai/v2/embeddings"
MODEL_ID = "embeddinggemma-2"
MODEL_VERSION = "embeddinggemma-2:768:v1"
INPUT_VERSION = "book-discovery-v1"
DIMENSIONS = 768
DOCUMENT_PREFIX = "title: {title} | text: "
QUERY_PREFIX = "task: search result | query: "


class EmbeddingConfigurationError(RuntimeError):
    pass


@dataclass
class EmbeddingAPIError(RuntimeError):
    message: str
    retryable: bool = False
    status_code: int = 502

    def __str__(self):
        return self.message


@dataclass
class EmbeddingBatch:
    vectors: list[list[float]]
    prompt_tokens: int | None


def validate_vector(raw) -> list[float]:
    if not isinstance(raw, list) or len(raw) != DIMENSIONS:
        raise EmbeddingAPIError(f"Embedding response must contain {DIMENSIONS} values")
    vector = [float(value) for value in raw]
    if not all(math.isfinite(value) for value in vector):
        raise EmbeddingAPIError("Embedding response contains non-finite values")
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        raise EmbeddingAPIError("Embedding response contains a zero vector")
    return [value / norm for value in vector]


class SarvamEmbeddingService:
    def __init__(self, api_key=None, timeout_seconds=60.0, transport=None):
        self.api_key = (api_key or os.getenv("SARVAM_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def embed(self, texts: list[str]) -> EmbeddingBatch:
        if not self.api_key or self.api_key.startswith("replace_"):
            raise EmbeddingConfigurationError("SARVAM_API_KEY is not configured")
        if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty strings")
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                response = client.post(
                    SARVAM_EMBEDDINGS_URL,
                    headers={"api-subscription-key": self.api_key},
                    json={"model": MODEL_ID, "input": texts, "encoding_format": "float"},
                )
        except httpx.TimeoutException as exc:
            raise EmbeddingAPIError("Sarvam embeddings timed out", True, 504) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingAPIError("Unable to reach Sarvam embeddings", True) from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise EmbeddingAPIError("Sarvam embeddings temporarily unavailable", True, response.status_code)
        if response.status_code >= 400:
            raise EmbeddingAPIError("Sarvam rejected the embedding request", False, response.status_code)
        try:
            payload = response.json()
            data = sorted(payload["data"], key=lambda item: item["index"])
            vectors = [validate_vector(item["embedding"]) for item in data]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingAPIError("Sarvam returned an invalid embedding response") from exc
        if len(vectors) != len(texts):
            raise EmbeddingAPIError("Sarvam returned the wrong number of embeddings")
        usage = payload.get("usage") or {}
        tokens = usage.get("prompt_tokens")
        return EmbeddingBatch(vectors, tokens if isinstance(tokens, int) else None)

    def embed_query(self, query: str) -> list[float]:
        return self.embed([QUERY_PREFIX + query.strip()]).vectors[0]

