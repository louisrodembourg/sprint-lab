"""Write the video uploaded by the web end-to-end tests (``web/e2e``).

Usage: ``uv run python -m tests.e2e_video <out.mp4>``. Its picture is a checkerboard: the
analysis comes from the synthetic pose model (``SPRINTLAB_POSE_MODEL=synthetic``), which replays
the synthetic block start, so the video only needs its frame count and timing (60 fps, 2.5 s).
"""

import sys
from pathlib import Path

from tests.synthetic_video import checkerboard, constant, write_video

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    write_video(out, constant(60, 150), frame=checkerboard(720, 1280, 16), audio=True)
    print(out)
