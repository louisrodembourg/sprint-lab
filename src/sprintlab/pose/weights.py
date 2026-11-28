"""Download, verify (SHA-256) and cache model weights outside the repository.

Weights are pinned to a specific commit of the rtmlib author's Hugging Face mirror
(``Tau-J/RTMPose``, Apache-2.0): the OpenMMLab download server has been unreliable, and pinning
by commit + hash makes every result reproducible.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

HF_REPO = "Tau-J/RTMPose"
HF_COMMIT = "cd4d7095f5cfc9cfc4f46289bee91ea4a1e1d9fd"
_HF_BASE = f"https://huggingface.co/{HF_REPO}/resolve/{HF_COMMIT}/rtmposev1/onnx_sdk"


class WeightsError(RuntimeError):
    """Weights could not be downloaded, verified or extracted."""


@dataclass(frozen=True, slots=True)
class ModelWeights:
    name: str
    filename: str
    sha256: str
    url: str

    @classmethod
    def from_hf(cls, name: str, filename: str, sha256: str) -> ModelWeights:
        return cls(name=name, filename=filename, sha256=sha256, url=f"{_HF_BASE}/{filename}")


WEIGHTS: dict[str, ModelWeights] = {
    w.name: w
    for w in (
        ModelWeights.from_hf(
            "rtmpose-m-halpe26",
            "rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.zip",
            "55b81170e236040b59fc792ad0a8315301ac4c079a3bdb1095d838aad3088d18",
        ),
        ModelWeights.from_hf(
            "rtmpose-x-halpe26",
            "rtmpose-x_simcc-body7_pt-body7-halpe26_700e-384x288-7fb6e239_20230606.zip",
            "0c33d9ba030e7011686e6a7f48fd85df383378216f2f5765ae389c1828685e68",
        ),
        ModelWeights.from_hf(
            "yolox-m-humanart",
            "yolox_m_8xb8-300e_humanart-c2c7a14a.zip",
            "a000224fd8ba283202bc62d4a5fcdfe353adb9f468777dbac1ea2ada2093adde",
        ),
        ModelWeights.from_hf(
            "yolox-x-humanart",
            "yolox_x_8xb8-300e_humanart-a39d44ed.zip",
            "1c6fccc5cd450eb563b1fe4eba13c9bdf9ea8263b6ae1cb3ada765aa4ebea2c7",
        ),
    )
}


def cache_dir() -> Path:
    """``$SPRINTLAB_CACHE`` or ``~/.cache/sprintlab/models``."""
    env = os.environ.get("SPRINTLAB_CACHE")
    return Path(env) if env else Path.home() / ".cache" / "sprintlab" / "models"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dst: Path) -> None:
    fd, name = tempfile.mkstemp(dir=dst.parent, suffix=".part")
    os.close(fd)
    tmp = Path(name)
    try:
        with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response, out)
        tmp.replace(dst)
    except (OSError, http.client.HTTPException) as exc:  # HTTPException: e.g. IncompleteRead
        raise WeightsError(f"download failed for {url}: {exc}") from exc
    finally:
        tmp.unlink(missing_ok=True)


def ensure_weights(weights: ModelWeights, root: Path | None = None) -> Path:
    """Return the path of the verified ``.onnx`` file, downloading and extracting it if needed."""
    root = root or cache_dir()
    target_dir = root / weights.name
    onnx = target_dir / "end2end.onnx"
    stamp = target_dir / "SHA256"
    if onnx.exists() and stamp.exists() and stamp.read_text().strip() == weights.sha256:
        return onnx

    target_dir.mkdir(parents=True, exist_ok=True)
    archive = target_dir / weights.filename
    if not archive.exists() or sha256_of(archive) != weights.sha256:
        _download(weights.url, archive)
    actual = sha256_of(archive)
    if actual != weights.sha256:
        archive.unlink(missing_ok=True)
        raise WeightsError(
            f"SHA-256 mismatch for {weights.name}: expected {weights.sha256}, got {actual}"
        )
    with zipfile.ZipFile(archive) as zf:
        members = [m for m in zf.namelist() if m.endswith(".onnx")]
        if len(members) != 1:
            raise WeightsError(f"expected one .onnx file in {weights.filename}, found {members}")
        with zf.open(members[0]) as src, onnx.open("wb") as dst:
            shutil.copyfileobj(src, dst)
    stamp.write_text(weights.sha256)
    archive.unlink()
    return onnx
