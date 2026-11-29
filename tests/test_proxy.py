from pathlib import Path

import av
import numpy as np

from sprintlab.io.video import probe_video, read_timestamps
from sprintlab.render import make_proxy
from tests.synthetic_video import checkerboard, constant, write_video


def test_proxy_keeps_variable_frame_times_from_zero(tmp_path: Path) -> None:
    """The browser's currentTime must equal the report's t: same times, first frame at 0."""
    intervals = [1 / 60] * 5 + [1 / 30] + [1 / 60] * 3
    video = write_video(tmp_path / "v.mp4", intervals, start_s=0.5)
    out = make_proxy(video, tmp_path / "proxy.mp4")
    np.testing.assert_allclose(read_timestamps(out), read_timestamps(video), atol=1e-4)
    with av.open(str(out)) as container:
        stream = container.streams.video[0]
        assert stream.codec_context.name == "h264"
        first = next(container.decode(stream))
        assert first.pts is not None
        assert first.time_base is not None
        assert float(first.pts * first.time_base) < 1e-3
    assert not (tmp_path / "proxy.mp4.part").exists()


def test_proxy_is_upright_and_downscaled(tmp_path: Path) -> None:
    portrait = write_video(tmp_path / "p.mp4", constant(60, 3), rotation_deg=90)
    assert probe_video(make_proxy(portrait, tmp_path / "a.mp4")).display_size == (180, 320)
    assert probe_video(tmp_path / "a.mp4").rotation_deg == 0
    big = write_video(tmp_path / "b.mp4", constant(60, 3), frame=checkerboard(720, 1280, 16))
    small = probe_video(make_proxy(big, tmp_path / "s.mp4", max_height=360))
    assert (small.width, small.height) == (640, 360)  # aspect kept
