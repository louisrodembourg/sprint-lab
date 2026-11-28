"""Per-frame keypoints of one athlete in one clip, stored as long-format Parquet.

Columns: ``frame, t, kp, x, y, conf, bx0, by0, bx1, by1``. Frames where the athlete was not
detected keep their rows with NaN coordinates, so the time base is never broken. Provenance
(model, weights hashes, video, image size) is stored as JSON in the Parquet schema metadata.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.parquet as pq

from sprintlab import __version__

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]
_META_KEY = b"sprintlab"
SCHEMA_VERSION = 1


@dataclass
class PoseSequence:
    """``frame (N,)``, ``t (N,)`` seconds, ``xy (N, K, 2)`` px, ``conf (N, K)``, ``bbox (N, 4)``."""

    frame: IntArray
    t: FloatArray
    xy: FloatArray
    conf: FloatArray
    bbox: FloatArray
    keypoint_names: tuple[str, ...]
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        n, k = self.frame.shape[0], len(self.keypoint_names)
        expected = {"t": (n,), "xy": (n, k, 2), "conf": (n, k), "bbox": (n, 4)}
        for name, shape in expected.items():
            actual = getattr(self, name).shape
            if actual != shape:
                raise ValueError(f"{name} has shape {actual}, expected {shape}")

    def __len__(self) -> int:
        return int(self.frame.shape[0])

    @property
    def detected(self) -> npt.NDArray[np.bool_]:
        """Frames where the athlete was detected."""
        mask: npt.NDArray[np.bool_] = ~np.isnan(self.bbox[:, 0])
        return mask

    def keypoint(self, name: str) -> FloatArray:
        """``(N, 2)`` trajectory of one keypoint."""
        out: FloatArray = self.xy[:, self.keypoint_names.index(name), :]
        return out

    def to_parquet(self, path: Path) -> Path:
        n, k = len(self), len(self.keypoint_names)
        table = pa.table(
            {
                "frame": np.repeat(self.frame, k),
                "t": np.repeat(self.t, k),
                "kp": pa.array(np.tile(np.array(self.keypoint_names), n)).dictionary_encode(),
                "x": self.xy[:, :, 0].ravel(),
                "y": self.xy[:, :, 1].ravel(),
                "conf": self.conf.ravel(),
                **{
                    c: np.repeat(self.bbox[:, i], k)
                    for i, c in enumerate(("bx0", "by0", "bx1", "by1"))
                },
            }
        )
        meta = {
            "schema_version": SCHEMA_VERSION,
            "sprintlab": __version__,
            "keypoint_names": list(self.keypoint_names),
            **self.meta,
        }
        table = table.replace_schema_metadata({_META_KEY: json.dumps(meta).encode()})
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, path, compression="zstd")
        return path

    @classmethod
    def from_parquet(cls, path: Path) -> PoseSequence:
        table = pq.read_table(path)
        raw = (table.schema.metadata or {}).get(_META_KEY)
        if raw is None:
            raise ValueError(f"{path} is not a Sprint Lab keypoints file")
        meta: dict[str, Any] = json.loads(raw)
        names = tuple(meta.pop("keypoint_names"))
        k = len(names)
        n = table.num_rows // k

        def col(name: str) -> FloatArray:
            arr: FloatArray = table.column(name).to_numpy().astype(np.float64)
            return arr

        kp = table.column("kp").to_pylist()
        if tuple(kp[:k]) != names:
            raise ValueError(f"{path}: unexpected keypoint order")
        bbox = np.stack([col(c).reshape(n, k)[:, 0] for c in ("bx0", "by0", "bx1", "by1")], 1)
        return cls(
            frame=table.column("frame").to_numpy().reshape(n, k)[:, 0].astype(np.int64),
            t=col("t").reshape(n, k)[:, 0],
            xy=np.stack([col("x").reshape(n, k), col("y").reshape(n, k)], axis=-1),
            conf=col("conf").reshape(n, k),
            bbox=bbox,
            keypoint_names=names,
            meta=meta,
        )
