"""Default provider: a local sentence-transformers model on CPU (no network after download)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from kohasearch.ai.provider import EmbeddingProvider, ModelInfo, ProviderUnavailable


class SbertLocalProvider(EmbeddingProvider):
    """Wraps sentence-transformers. Default model: all-MiniLM-L6-v2 (384 dimensions)."""

    default_model = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(
        self,
        model_name: str | None = None,
        revision: str | None = None,
        torch_threads: int = 0,
        batch_size: int = 64,
    ) -> None:
        self.model_name = model_name or self.default_model
        self.revision = revision or None
        self.torch_threads = torch_threads
        self.batch_size = batch_size
        self._model = None

    def _load(self):
        """Load the model on first use. Raises ProviderUnavailable if it cannot load."""
        if self._model is not None:
            return self._model
        try:
            import torch
            from sentence_transformers import SentenceTransformer

            if self.torch_threads > 0:
                torch.set_num_threads(self.torch_threads)
            self._model = SentenceTransformer(self.model_name, revision=self.revision, device="cpu")
        except (OSError, ValueError, ImportError, RuntimeError) as exc:
            raise ProviderUnavailable(f"could not load model {self.model_name}: {exc}") from exc
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Encode texts to L2-normalised vectors."""
        model = self._load()
        vectors = model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return vectors.tolist()

    def info(self) -> ModelInfo:
        """Name, version (name@revision prefix) and dimension."""
        model = self._load()
        dimension = int(model.get_embedding_dimension())
        short_rev = (self.revision or "unpinned")[:12]
        return ModelInfo(self.model_name, f"{self.model_name}@{short_rev}", dimension)

    def checksum(self) -> str:
        """SHA-256 over the model's weight and config files in the local HF cache."""
        try:
            from huggingface_hub import snapshot_download

            folder = Path(
                snapshot_download(self.model_name, revision=self.revision, local_files_only=True)
            )
        except (OSError, ValueError) as exc:
            return f"unavailable: {type(exc).__name__}"
        digest = hashlib.sha256()
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix in {".safetensors", ".json", ".txt"}:
                digest.update(path.relative_to(folder).as_posix().encode())
                digest.update(path.read_bytes())
        return digest.hexdigest()
