"""Provider factory: the only place that maps a config name to a concrete class."""

from __future__ import annotations

from kohasearch.ai.provider import EmbeddingProvider
from kohasearch.config import Settings, get_secret
from kohasearch.rules.privacy import PrivacyGuard

PROVIDER_NAMES = ("sbert_local", "sbert_alt", "fake", "remote_stub")


def create_provider(settings: Settings) -> EmbeddingProvider:
    """Build the provider named by ai.provider. Imports are local so unused models never load."""
    name = settings.get("ai.provider")
    if name == "sbert_local":
        from kohasearch.ai.providers.sbert_local import SbertLocalProvider

        return SbertLocalProvider(
            settings.get("ai.model_name"),
            settings.get("ai.model_revision"),
            int(settings.get("ai.torch_threads")),
            int(settings.get("ai.batch_size")),
        )
    if name == "sbert_alt":
        from kohasearch.ai.providers.sbert_alt import SbertAltProvider

        return SbertAltProvider(
            settings.get("ai.alt_model_name"),
            settings.get("ai.alt_model_revision"),
            int(settings.get("ai.torch_threads")),
            int(settings.get("ai.batch_size")),
        )
    if name == "fake":
        from kohasearch.ai.providers.fake import FakeEmbeddingProvider

        return FakeEmbeddingProvider(dimension=int(settings.get("ai.fake_dimension")))
    if name == "remote_stub":
        from kohasearch.ai.providers.remote_stub import RemoteStubProvider

        guard = PrivacyGuard(list(settings.get("privacy.sensitive_fields")))
        return RemoteStubProvider(
            get_secret("AI_API_KEY", required=False), guard, int(settings.get("ai.fake_dimension"))
        )
    raise ValueError(f"Unknown ai.provider '{name}'. Choose one of {', '.join(PROVIDER_NAMES)}")
