# Annotation guide: building the pose ground truth with CVAT

The pose benchmark (`benchmark-pose-model` skill) needs **hand-corrected keypoints** on our own sprint
frames. Instead of clicking 26 points from scratch, you **correct the model's predictions**: it is about
3–4× faster. Target: ~150 frames (≈ 30 per video over 5 videos), mixing set position, block exit and
first steps, including blurred frames.

Everything stays local: images and annotations live in `data/annotations/` (gitignored).

## 1. Generate pre-annotations
```bash
uv run sprintlab pose  data/raw/own/<date>/start_1.mov      # → data/derived/start_1.keypoints.parquet
uv run sprintlab render data/raw/own/<date>/start_1.mov     # optional visual check
uv run sprintlab annotate-export data/raw/own/<date>/start_*.mov --frames 30 --out data/annotations/v1
```
Output: `data/annotations/v1/images/*.jpg`, `annotations/person_keypoints_default.json` (COCO Keypoints)
and `frames.csv` (image → video, frame index, timestamp).

## 2. Run CVAT locally
Prerequisites: Docker Desktop running. Follow the official
[installation guide](https://docs.cvat.ai/docs/administration/community/basics/installation/); in short:
```bash
git clone https://github.com/cvat-ai/cvat ~/cvat && cd ~/cvat
docker compose up -d
docker exec -it cvat_server bash -ic 'python3 ~/manage.py createsuperuser'
```
Open http://localhost:8080 (Chrome recommended) and log in.

## 3. Create the task and import the predictions
1. **Create a task** named `sprintlab-v1`, upload all images of `data/annotations/v1/images/`.
2. **Label**: one *skeleton* label named `person` whose 26 points are named exactly like the Halpe26
   keypoints in `person_keypoints_default.json` (`categories[0].keypoints`). CVAT's
   [COCO Keypoints format](https://docs.cvat.ai/docs/dataset_management/formats/format-coco-keypoints/)
   only supports skeletons.
3. **Import**: *Actions › Upload annotations › COCO Keypoints 1.0*, select
   `annotations/person_keypoints_default.json`.

> The exact CVAT screens change between versions: if the import complains about labels, check the
> skeleton point names first. We will validate this step together on the first dataset.

## 4. Correction rules (consistency matters more than speed)
- **Left/right are the athlete's sides**, not the image's. Check them on every frame: side views make
  the model swap legs.
- Place points at the **joint centre** as seen from the side (hip = greater trochanter, knee = lateral
  joint line, ankle = lateral malleolus), heel = back of the shoe at sole level, big toe = front tip of
  the shoe.
- **Occluded but inferable** (far-side leg behind the near leg): place it and mark it *occluded*.
- **Not visible at all** (out of frame, hidden by an object): delete the point (outside).
- Motion blur: place the point at the centre of the blurred limb.
- Fix the bounding box only if it cuts the athlete.

## 5. Export
*Actions › Export task dataset › COCO Keypoints 1.0*, **without images**, and save it as
`data/annotations/v1/ground_truth.json`. Keep `frames.csv` next to it: the benchmark uses it to
link each image back to its video and timestamp.

## Contact events (for the event-detection benchmark)
For each start video, write in `data/annotations/v1/events.csv`:
`video,event,side,frame` with events `first_movement`, `rear_foot_off`, `front_foot_off`,
`touchdown`, `toe_off` (steps 1–4). Frame numbers are those shown by `sprintlab render` overlays
(decoded frame index, the same index used everywhere in the pipeline).
