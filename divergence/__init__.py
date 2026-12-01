"""Divergence pipeline package."""

import logging

__version__ = "0.2.1"

# On macOS, importing PyTorch (via sentence-transformers) prints "NOTE: Redirects are
# currently not supported in MacOs." from torch.distributed's elastic launcher, which
# Divergence never uses. Silence that one logger only; nothing else is affected.
logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").setLevel(logging.ERROR)

# Models load from the local copy first, without asking huggingface.co for updates:
# divergence.embedding.encoder.load_sentence_model.
