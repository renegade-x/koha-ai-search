"""EmbeddingProvider interface, its result type and typed errors.

Everything outside ai/providers/ depends only on this module, never on a concrete
model class, so a provider can be swapped by changing ai.provider in the config.
No patron identity is ever passed to a provider: embed() receives plain texts only.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelInfo:
    """Identity of the model behind a provider. version is what CatalogVector rows record."""

    name: str
    version: str
    dimension: int


class ProviderError(RuntimeError):
    """Base class for every provider failure. reason_code is used in logs and results."""

    reason_code = "provider_error"


class ProviderUnavailable(ProviderError):
    """The model or service cannot be reached or loaded."""

    reason_code = "provider_unavailable"


class ProviderTimeout(ProviderError):
    """The provider did not answer within the time budget."""

    reason_code = "timeout"


class MalformedResponse(ProviderError):
    """The provider answered with something that is not a valid list of vectors."""

    reason_code = "malformed_response"


class AuthError(ProviderError):
    """The provider rejected the credentials. Messages never contain the key."""

    reason_code = "auth_error"


class EmbeddingProvider(ABC):
    """Turns texts into fixed-length vectors."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per input text, in the same order."""

    @abstractmethod
    def info(self) -> ModelInfo:
        """Return the model name, version and vector dimension."""

    def checksum(self) -> str:
        """A fingerprint of the model files, recorded in ModelRegistry. Override if possible."""
        return "not-computed"

    def warm_up(self) -> float:
        """Load the model and run one tiny call. Returns elapsed milliseconds."""
        import time

        start = time.perf_counter()
        self.embed(["warm up"])
        return (time.perf_counter() - start) * 1000.0


def validate_embeddings(vectors: object, expected_count: int, dimension: int) -> list[list[float]]:
    """Output validation for any provider response. Raises MalformedResponse on problems.

    Checks: a list, one vector per input, each a list of `dimension` finite numbers,
    and not all zeros.
    """
    if not isinstance(vectors, list):
        raise MalformedResponse("response is not a list")
    if len(vectors) != expected_count:
        raise MalformedResponse(f"expected {expected_count} vectors, got {len(vectors)}")
    clean: list[list[float]] = []
    for index, vector in enumerate(vectors):
        if not isinstance(vector, list | tuple) or len(vector) != dimension:
            raise MalformedResponse(f"vector {index} has wrong shape")
        values: list[float] = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise MalformedResponse(f"vector {index} contains a non-number")
            if not math.isfinite(value):
                raise MalformedResponse(f"vector {index} contains NaN or infinity")
            values.append(float(value))
        if not any(values):
            raise MalformedResponse(f"vector {index} is all zeros")
        clean.append(values)
    return clean
