"""ModelRegistry access: register the provider's model and check what the index was built with."""

from __future__ import annotations

from kohasearch.ai.provider import EmbeddingProvider, ModelInfo
from kohasearch.sidecar.repositories import SidecarRepository


def register_model(sidecar: SidecarRepository, provider: EmbeddingProvider) -> ModelInfo:
    """Record the provider's model (name, version, dimension, checksum) as approved."""
    info = provider.info()
    sidecar.upsert_model(info.version, info.name, info.dimension, provider.checksum())
    return info


def is_registered(sidecar: SidecarRepository, model_version: str) -> bool:
    """True if this model_version has a ModelRegistry row."""
    return sidecar.get_model(model_version) is not None
