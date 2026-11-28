import hashlib
import zipfile
from pathlib import Path

import pytest

from sprintlab.pose import weights as w
from sprintlab.pose.skeleton import HALPE26, INDEX, LINKS, LOWER_LIMB, side_of


def test_halpe26_definition_is_consistent() -> None:
    assert len(HALPE26) == 26
    assert len(set(HALPE26)) == 26
    assert all(a in INDEX and b in INDEX for a, b in LINKS)
    assert set(LOWER_LIMB) <= set(HALPE26)
    assert {"left_heel", "right_big_toe"} <= set(LOWER_LIMB)
    assert [side_of(n) for n in ("left_knee", "right_heel", "neck")] == ["left", "right", "center"]


def test_registry_pins_hashes_and_commit() -> None:
    for weights in w.WEIGHTS.values():
        assert len(weights.sha256) == 64
        assert w.HF_COMMIT in weights.url


def _zip_with(tmp_path: Path, members: dict[str, bytes]) -> tuple[Path, str]:
    archive = tmp_path / "src" / "model.zip"
    archive.parent.mkdir()
    with zipfile.ZipFile(archive, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return archive, hashlib.sha256(archive.read_bytes()).hexdigest()


def test_ensure_weights_downloads_verifies_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive, sha = _zip_with(tmp_path, {"20230101/model/end2end.onnx": b"onnx-bytes"})
    spec = w.ModelWeights("test", "model.zip", sha, archive.as_uri())
    onnx = w.ensure_weights(spec, root=tmp_path / "cache")
    assert onnx.read_bytes() == b"onnx-bytes"
    assert not (onnx.parent / "model.zip").exists()  # archive removed after extraction

    def no_download(url: str, dst: Path) -> None:
        raise AssertionError("cache hit expected")

    monkeypatch.setattr(w, "_download", no_download)
    assert w.ensure_weights(spec, root=tmp_path / "cache") == onnx


def test_ensure_weights_rejects_hash_mismatch(tmp_path: Path) -> None:
    archive, _ = _zip_with(tmp_path, {"m/end2end.onnx": b"x"})
    spec = w.ModelWeights("bad", "model.zip", "0" * 64, archive.as_uri())
    with pytest.raises(w.WeightsError, match="SHA-256 mismatch"):
        w.ensure_weights(spec, root=tmp_path / "cache")
    assert not (tmp_path / "cache" / "bad" / "model.zip").exists()


def test_ensure_weights_requires_exactly_one_onnx(tmp_path: Path) -> None:
    archive, sha = _zip_with(tmp_path, {"a.onnx": b"1", "b.onnx": b"2"})
    spec = w.ModelWeights("two", "model.zip", sha, archive.as_uri())
    with pytest.raises(w.WeightsError, match=r"one \.onnx"):
        w.ensure_weights(spec, root=tmp_path / "cache")


def test_download_failure_is_reported(tmp_path: Path) -> None:
    spec = w.ModelWeights("missing", "model.zip", "0" * 64, (tmp_path / "nope.zip").as_uri())
    with pytest.raises(w.WeightsError, match="download failed"):
        w.ensure_weights(spec, root=tmp_path / "cache")


def test_cache_dir_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SPRINTLAB_CACHE", str(tmp_path))
    assert w.cache_dir() == tmp_path
