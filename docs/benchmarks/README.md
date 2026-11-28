# Benchmarks

Pose-model and event-detection benchmarks against hand-annotated ground truth, produced by the
`benchmark-pose-model` skill. Each run writes `results/<date>-<model>.json` (git hash, model + weights
version, dataset version) and the table below is regenerated from all result files.

| benchmark | status |
|---|---|
| [Event detection, synthetic](events-synthetic.md) | done (algorithm lower bound) |
| Event detection, real videos vs hand labels | waiting for annotated sessions |
| Pose models (RTMPose / MediaPipe / YOLO26) | waiting for annotated frames |
