"""Stub of a remote (out-of-process) embedding service. NO real network call is made.

Why it exists: the default local model needs no key, but the assignment asks us to show
how a remote provider would handle credentials (TC-25) and sensitive data (TC-24).

* The key comes from the AI_API_KEY environment variable only (never config or code).
* Keys starting with "stub-valid-" are accepted; anything else (or no key) raises AuthError.
  The error message never contains the key.
* Before "sending", every payload goes through PrivacyGuard.guard_payload().
* The "transport" is a local function that returns hash vectors; tests can replace it
  to inspect exactly what would have been sent.
"""

from __future__ import annotations

from collections.abc import Callable

from kohasearch.ai.provider import AuthError, EmbeddingProvider, ModelInfo
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.rules.privacy import PrivacyGuard

VALID_KEY_PREFIX = "stub-valid-"

Transport = Callable[[dict[str, object]], list[list[float]]]


class RemoteStubProvider(EmbeddingProvider):
    """Pretends to call a remote API. Used only for auth and privacy failure tests."""

    def __init__(
        self,
        api_key: str,
        guard: PrivacyGuard,
        dimension: int = 64,
        transport: Transport | None = None,
    ) -> None:
        self._api_key = api_key  # kept private; never logged or put in messages
        self._guard = guard
        self._local = FakeEmbeddingProvider(dimension=dimension, version="remote-stub-v1")
        self._transport = transport or self._default_transport
        self.sent_payloads: list[dict[str, object]] = []

    def _default_transport(self, payload: dict[str, object]) -> list[list[float]]:
        texts = payload.get("texts", [])
        return self._local.embed([str(t) for t in texts])  # type: ignore[union-attr]

    def embed(self, texts: list[str], extra: dict[str, object] | None = None) -> list[list[float]]:
        """Authenticate, guard the payload, then 'send' it through the transport."""
        if not self._api_key.startswith(VALID_KEY_PREFIX):
            raise AuthError("remote provider rejected the credentials (key not shown)")
        payload: dict[str, object] = {"texts": list(texts), **(extra or {})}
        payload = self._guard.guard_payload(payload, context="remote_stub.embed")
        self.sent_payloads.append(payload)
        return self._transport(payload)

    def info(self) -> ModelInfo:
        """Stub identity."""
        return ModelInfo("remote-stub", "remote-stub-v1", self._local.dimension)
