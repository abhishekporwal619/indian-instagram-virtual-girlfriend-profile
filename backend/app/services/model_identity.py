"""Stable identity string for the diffusion checkpoint used by a render.

The installed ComfyUI exposes only a checkpoint *filename*, not a content hash, and hashing a
multi-gigabyte safetensors file on every API read is wasteful. This digest pins a matrix verdict
to the exact checkpoint name that produced it: changing the filename (the operation that changes
renders in this install) invalidates certification until the matrix is re-run.

If a future ComfyUI build exposes weight digests, extend this function to include them; the stored
format is intentionally versioned with a ``sha256:`` prefix so old files remain identifiable.
"""

from __future__ import annotations

import hashlib


def checkpoint_model_hash(checkpoint_name: str) -> str:
    """Return a stable, non-secret model hash for a checkpoint filename."""
    name = checkpoint_name.strip()
    if not name:
        raise ValueError("checkpoint name must not be empty")
    return "sha256:" + hashlib.sha256(name.encode("utf-8")).hexdigest()
