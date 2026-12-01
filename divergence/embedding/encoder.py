"""Sentence-BERT load + encode wrapper (pipeline step 3).

Used directly as the pretrained-only safety net, and later with the
SetFit-fine-tuned model from models/finetuned_embedding/.
"""

from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

from divergence.config import PRETRAINED_EMBEDDING_MODEL


def load_sentence_model(name_or_path: str, device: str | None = None) -> SentenceTransformer:
    """Load a sentence-transformers model, from the local copy when there is one.

    Even with the model cached, a plain load first asks huggingface.co for updates; on a
    slow connection every load then stalls on timeouts and retries (notebook 05 once took
    8 h instead of minutes). So the local copy is tried first, with no network at all, and
    the Hub is used only for a model that is not cached yet (downloaded once). This used
    to be a process-wide HF_HUB_OFFLINE=1 set on `import divergence`, which also blocked
    that first download and every other library's Hub access.

    A cached Hub model is loaded from its snapshot FOLDER, found with no network call.
    (SentenceTransformer(..., local_files_only=True) is not enough: with transformers
    4.57 it still asks the Hub for processor_config.json; checked 2026-12-01.)
    """
    path = name_or_path
    if not Path(name_or_path).exists():
        try:
            from huggingface_hub import snapshot_download
            path = snapshot_download(name_or_path, local_files_only=True)
        except Exception:  # not cached yet (or not a Hub id): load by name, downloading it once
            path = name_or_path
    return SentenceTransformer(str(path), device=device)


class Encoder:
    """Thin wrapper around a sentence-transformers model.

    Loads either the pretrained base model or the fine-tuned model saved in
    models/finetuned_embedding/, and exposes a single encode() method used
    for both descriptions and enriched trace texts.
    """

    def __init__(self, model_name_or_path: str = PRETRAINED_EMBEDDING_MODEL):
        self.name = str(model_name_or_path)
        self.model = load_sentence_model(self.name)

    @property
    def max_tokens(self) -> int:
        """Longer inputs are truncated by the model, so later text is unseen."""
        return self.model.max_seq_length

    def n_tokens(self, texts: list[str]) -> list[int]:
        return [len(self.model.tokenizer(t)["input_ids"]) for t in texts]

    def encode(self, texts: list[str]) -> np.ndarray:
        """One unit-length vector per text, so a dot product is the cosine."""
        return self.model.encode(texts, batch_size=32, normalize_embeddings=True,
                                 convert_to_numpy=True, show_progress_bar=False)
