"""One-hot encoding of DNA sequences."""

import numpy as np

PAD = 4  # index used for padding and for N/other bases
_TABLE = np.full(256, PAD, dtype=np.uint8)
for _i, _c in enumerate("ACGT"):
    _TABLE[ord(_c)] = _i


def to_index(seq: str, length: int = 220) -> np.ndarray:
    """uint8 array (length,) with A,C,G,T = 0..3 and 4 for N/other/padding.

    Longer sequences are centre-cropped, shorter ones are right-padded.
    """
    raw = np.frombuffer(seq.upper().encode(), dtype=np.uint8)
    if len(raw) > length:
        start = (len(raw) - length) // 2
        raw = raw[start:start + length]
    out = np.full(length, PAD, dtype=np.uint8)
    out[:len(raw)] = _TABLE[raw]
    return out


def one_hot(seq: str, length: int = 220) -> np.ndarray:
    """float32 array (4, length); N/other bases and padding are all zeros."""
    idx = to_index(seq, length)
    x = np.zeros((4, length), dtype=np.float32)
    ok = idx < PAD
    x[idx[ok], np.nonzero(ok)[0]] = 1.0
    return x
