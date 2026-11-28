"""Export model predictions as COCO-keypoints pre-annotations for correction in CVAT.

Correcting predictions is 3-4x faster than annotating from scratch. The corrected export becomes
the ground truth of the pose benchmark. Images go to ``data/`` (never committed).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from sprintlab.io.keypoints import PoseSequence, check_alignment
from sprintlab.io.video import iter_bgr_frames
from sprintlab.pose.skeleton import LINKS

#: Predicted keypoints below this confidence are exported as "not labelled" (v=0).
PREANNOTATION_MIN_CONF = 0.3


def select_frames(poses: PoseSequence, n: int) -> list[int]:
    """``n`` frame indices spread evenly in time over the frames where the athlete is detected."""
    candidates = poses.frame[poses.detected]
    if n <= 0 or candidates.size == 0:
        return []
    if candidates.size <= n:
        return [int(f) for f in candidates]
    picks = np.linspace(0, candidates.size - 1, n).round().astype(int)
    return [int(candidates[i]) for i in np.unique(picks)]


def coco_category(names: tuple[str, ...]) -> dict[str, Any]:
    index = {n: i + 1 for i, n in enumerate(names)}  # COCO skeleton is 1-based
    return {
        "id": 1,
        "name": "person",
        "supercategory": "person",
        "keypoints": list(names),
        "skeleton": [[index[a], index[b]] for a, b in LINKS],
    }


def export_preannotations(
    clips: list[tuple[Path, PoseSequence]],
    out_dir: Path,
    frames_per_clip: int = 30,
) -> Path:
    """Write ``images/*.jpg``, ``annotations/person_keypoints_default.json`` and ``frames.csv``.

    ``clips`` pairs each video with its keypoints. Returns the annotation file path.
    """
    if not clips:
        raise ValueError("no clip to export")
    names = clips[0][1].keypoint_names
    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    images: list[dict[str, Any]] = []
    annotations: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for clip_idx, (video, poses) in enumerate(clips):
        if poses.keypoint_names != names:
            raise ValueError(f"{video.name}: keypoint set differs from the first clip")
        check_alignment(video, poses)
        wanted = set(select_frames(poses, frames_per_clip))
        row_of = {int(f): i for i, f in enumerate(poses.frame)}
        for index, t, image in iter_bgr_frames(video):
            if index not in wanted:
                continue
            # clip index prefix: phone clips often share names (IMG_1234.MOV on two days)
            file_name = f"c{clip_idx:02d}_{video.stem}_f{index:05d}.jpg"
            cv2.imwrite(str(images_dir / file_name), image, [cv2.IMWRITE_JPEG_QUALITY, 95])
            image_id = len(images) + 1
            images.append(
                {
                    "id": image_id,
                    "file_name": file_name,
                    "width": image.shape[1],
                    "height": image.shape[0],
                }
            )
            i = row_of[index]
            visible = poses.conf[i] >= PREANNOTATION_MIN_CONF
            kps: list[float] = []
            for (x, y), v in zip(poses.xy[i], visible, strict=True):
                kps += [round(float(x), 2), round(float(y), 2), 2] if v else [0.0, 0.0, 0]
            x0, y0, x1, y1 = (float(v) for v in poses.bbox[i])
            annotations.append(
                {
                    "id": len(annotations) + 1,
                    "image_id": image_id,
                    "category_id": 1,
                    "bbox": [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)],
                    "area": round((x1 - x0) * (y1 - y0), 2),
                    "iscrowd": 0,
                    "num_keypoints": int(visible.sum()),
                    "keypoints": kps,
                }
            )
            rows.append(
                {"file_name": file_name, "video": video.name, "frame": index, "t": round(t, 6)}
            )

    ann_dir = out_dir / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)
    ann_path = ann_dir / "person_keypoints_default.json"
    coco = {
        "info": {
            "description": "Sprint Lab pre-annotations",
            "model": clips[0][1].meta.get("model"),
        },
        "images": images,
        "annotations": annotations,
        "categories": [coco_category(names)],
    }
    ann_path.write_text(json.dumps(coco, indent=1))
    with (out_dir / "frames.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["file_name", "video", "frame", "t"])
        writer.writeheader()
        writer.writerows(rows)
    return ann_path
