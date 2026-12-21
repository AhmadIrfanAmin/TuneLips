"""Blend a generated face crop back into the original frame."""

from __future__ import annotations

from functools import lru_cache
from typing import cast

import cv2
import numpy as np
import numpy.typing as npt

from app.media.crop import CropBox
from app.media.ffmpeg import Frame


@lru_cache(maxsize=8)
def feather_mask(size: int, feather_ratio: float = 0.12) -> npt.NDArray[np.float32]:
    """A ``size x size x 1`` weight mask: 1 in the centre, fading to 0 at the edges."""
    feather = max(1.0, size * feather_ratio)
    ramp = np.minimum(np.arange(size, dtype=np.float32) + 0.5, size - np.arange(size) - 0.5)
    edge = np.clip(ramp / feather, 0.0, 1.0)
    mask = np.minimum.outer(edge, edge).astype(np.float32)
    mask.flags.writeable = False
    return cast(npt.NDArray[np.float32], mask[:, :, None])


def composite(base: Frame, generated: Frame, box: CropBox) -> Frame:
    """Return ``base`` with ``generated`` blended into ``box`` (a new array)."""
    if not box.visible:
        return base
    patch = cv2.resize(generated, (box.size, box.size), interpolation=cv2.INTER_LINEAR)
    mask = feather_mask(box.size)
    out = base.copy()
    region = out[box.y : box.y + box.size, box.x : box.x + box.size].astype(np.float32)
    blended = patch.astype(np.float32) * mask + region * (1.0 - mask)
    out[box.y : box.y + box.size, box.x : box.x + box.size] = np.clip(blended, 0, 255).astype(
        np.uint8
    )
    return out
