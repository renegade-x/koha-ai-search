"""FakeEmbeddingProvider: deterministic hash-based vectors for automated tests.

Each word is hashed (SHA-256) to a few positions of the vector, so texts that share
words get a positive cosine similarity. The same text always gives the same vector.
Switches simulate failures on purpose (failure injection):

    mode="ok"           normal answers
    mode="slow"         sleeps delay_ms before answering
    mode="timeout"      sleeps delay_ms and then raises ProviderTimeout
    mode="malformed"    returns a broken response (see malformed_kind)
    mode="error"        raises a generic ProviderError
    mode="unavailable"  raises ProviderUnavailable
    mode="auth"         raises AuthError

fixed_vectors maps an exact text to a vector, used to force an exact similarity.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time

from kohasearch.ai.provider import (
    AuthError,
    EmbeddingProvider,
    ModelInfo,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
)

_WORD = re.compile(r"[a-z0-9]+")


class FakeEmbeddingProvider(EmbeddingProvider):
    """Deterministic test double for EmbeddingProvider."""

    def __init__(
        self,
        dimension: int = 64,
        version: str = "fake-v1",
        mode: str = "ok",
        delay_ms: int = 0,
        malformed_kind: str = "wrong_count",
        fixed_vectors: dict[str, list[float]] | None = None,
    ) -> None:
        self.dimension = dimension
        self.version = version
        self.mode = mode
        self.delay_ms = delay_ms
        self.malformed_kind = malformed_kind
        self.fixed_vectors = fixed_vectors or {}
        self.calls: list[list[str]] = []  # every texts list received (for spy assertions)
        self._lock = threading.Lock()

    def _vector(self, text: str) -> list[float]:
        if text in self.fixed_vectors:
            return list(self.fixed_vectors[text])
        vector = [0.0] * self.dimension
        words = _WORD.findall(text.lower()) or ["empty"]
        for word in words:
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            for i in range(3):
                position = digest[i] % self.dimension
                sign = 1.0 if digest[i + 3] % 2 == 0 else -1.0
                vector[position] += sign
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return vectors, or misbehave according to mode."""
        with self._lock:
            self.calls.append(list(texts))
        if self.mode in ("slow", "timeout") and self.delay_ms:
            time.sleep(self.delay_ms / 1000.0)
        if self.mode == "timeout":
            raise ProviderTimeout("fake provider timed out")
        if self.mode == "unavailable":
            raise ProviderUnavailable("fake provider is switched off")
        if self.mode == "auth":
            raise AuthError("fake provider rejected the credentials")
        if self.mode == "error":
            raise ProviderError("fake provider internal error")
        if self.mode == "malformed":
            return self._malformed(texts)
        return [self._vector(text) for text in texts]

    def _malformed(self, texts: list[str]) -> list:
        kind = self.malformed_kind
        if kind == "empty":
            return []
        if kind == "not_a_list":
            return {"error": "unexpected"}  # type: ignore[return-value]
        if kind == "nan":
            return [[float("nan")] * self.dimension for _ in texts]
        if kind == "wrong_dimension":
            return [[0.1] * (self.dimension - 1) for _ in texts]
        if kind == "strings":
            return [["x"] * self.dimension for _ in texts]
        return [self._vector(t) for t in texts] + [[0.1] * self.dimension]  # wrong_count

    def info(self) -> ModelInfo:
        """Fake model identity."""
        return ModelInfo("fake-hash-embedding", self.version, self.dimension)

    def checksum(self) -> str:
        """Checksum of the fake's configuration."""
        return hashlib.sha256(f"{self.version}:{self.dimension}".encode()).hexdigest()

    @property
    def call_count(self) -> int:
        """Number of embed() calls so far."""
        return len(self.calls)
