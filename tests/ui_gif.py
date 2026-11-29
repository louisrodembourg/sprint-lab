"""Assemble the README animation of the web app from the frames of ``web/e2e/capture.spec.ts``.

Usage: ``CAPTURE=1 npm run e2e`` in ``web/``, then ``uv run python -m tests.ui_gif``.
"""

from pathlib import Path

import av
import cv2
import numpy as np

FRAMES = Path("web/test-results/ui-gif")
OUT = Path("docs/assets/ui.gif")
WIDTH = 720
FPS = 5
#: README budget (the repo refuses files over 2 MB)
MAX_KB = 1900

if __name__ == "__main__":
    files = sorted(FRAMES.glob("*.png"))[::2]
    if not files:
        raise SystemExit(f"no frames in {FRAMES}: run CAPTURE=1 npm run e2e in web/ first")
    first = cv2.imread(str(files[0]))
    h = round(first.shape[0] * WIDTH / first.shape[1]) // 2 * 2
    with av.open(str(OUT), "w", format="gif") as out:
        stream = out.add_stream("gif", rate=FPS)
        stream.width, stream.height, stream.pix_fmt = WIDTH, h, "rgb8"
        for f in files:
            bgr = cv2.resize(cv2.imread(str(f)), (WIDTH, h), interpolation=cv2.INTER_AREA)
            rgb = np.ascontiguousarray(bgr[:, :, ::-1])
            frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    size = OUT.stat().st_size // 1024
    print(f"{OUT} · {len(files)} frames · {size} KB")
    if size > MAX_KB:
        raise SystemExit(f"{OUT} is {size} KB, over {MAX_KB} KB: capture fewer frames")
