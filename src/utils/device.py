# src/utils/device.py
"""Utility functions for device selection and reproducibility.
"""

import random
from pathlib import Path
from typing import Any

import numpy as np

try:
    import torch
except ImportError:  # pragma: no cover
    torch = None

def get_device() -> str:
    """Return the best available device for Apple Silicon.

    Uses ``torch.backends.mps`` if available, otherwise falls back to CPU.
    CUDA is never used.
    """
    if torch is not None and getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"

def set_seed(seed: int = 42) -> None:
    """Seed the random number generators of ``random``, ``numpy`` and ``torch``.

    Args:
        seed: The seed value to use for all libraries.
    """
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    # Ensure deterministic behavior on MPS as well
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        torch.backends.mps.manual_seed(seed)
