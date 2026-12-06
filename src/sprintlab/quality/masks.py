"""Background masks: the athlete's box (with a margin) is excluded from camera-motion estimates."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

#: Margin added around the athlete bounding box, as a fraction of its size (limbs, blur, shadow).
MASK_MARGIN = 0.25


def athlete_mask(
    shape: tuple[int, ...], box: FloatArray | None, scale: float
) -> npt.NDArray[np.uint8]:
    """255 on the background, 0 on the athlete's box (+ margin) of an image of ``shape``.

    ``box`` is in full-resolution pixels, ``scale`` the image's downscaling factor.
    """
    mask = np.full(shape[:2], 255, dtype=np.uint8)
    if box is None or np.isnan(box).any():
        return mask
    x0, y0, x1, y1 = box * scale
    mx, my = MASK_MARGIN * (x1 - x0), MASK_MARGIN * (y1 - y0)
    r0, r1 = max(0, int(y0 - my)), min(mask.shape[0], int(np.ceil(y1 + my)))
    c0, c1 = max(0, int(x0 - mx)), min(mask.shape[1], int(np.ceil(x1 + mx)))
    mask[r0:r1, c0:c1] = 0
    return mask
