"""Second real local provider, used for the provider-swap test (TC-10).

It is a different, smaller model (paraphrase-MiniLM-L3-v2, 3 layers). Switching to it is a
config change (ai.provider: sbert_alt) followed by an index rebuild.
"""

from __future__ import annotations

from kohasearch.ai.providers.sbert_local import SbertLocalProvider


class SbertAltProvider(SbertLocalProvider):
    """Same wrapper, different default model."""

    default_model = "sentence-transformers/paraphrase-MiniLM-L3-v2"
