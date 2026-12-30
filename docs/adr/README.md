# Architecture Decision Records

Short records of structural choices (context, options, decision, consequences). Created with the
`decision-record` skill; numbered sequentially, never deleted — superseded ADRs are marked as such.

| # | Title | Status |
|---|---|---|
| [0001](0001-pose-model.md) | Pose estimation model | Accepted (provisional) |
| [0002](0002-2d-sagittal-analysis.md) | 2D sagittal analysis | Accepted |
| [0003](0003-app-stack.md) | FastAPI + React | Accepted |
| [0004](0004-storage-and-tooling.md) | Storage, uv, tracking, licence | Accepted |
| [0005](0005-trajectory-cleaning.md) | Trajectory cleaning and cut-off selection | Accepted |
| [0006](0006-event-detection.md) | Event detection | Accepted |
| [0007](0007-comparison-and-advice.md) | Comparison with norms and advice ranking | Accepted |
| [0008](0008-camera-motion-gate.md) | Fixed-camera check | Partially superseded by 0017 |
| [0009](0009-web-api-jobs-and-storage.md) | Web API: in-process analysis worker, SQLite, local storage | Accepted |
| [0010](0010-web-frontend-stack.md) | Web front-end stack and tooling | Accepted |
| [0011](0011-packaging-and-e2e.md) | Packaging (Docker) and end-to-end tests | Accepted |
| [0012](0012-elite-clip-library.md) | Elite clip library: local storage, slow-motion timing, usage verdicts | Accepted |
| [0013](0013-video-elite-profile.md) | Elite profile from videos: aggregation and priority over the literature | Accepted |
| [0014](0014-session-variability.md) | Within-athlete variability over a session and the minimal real change | Accepted |
| [0016](0016-athlete-selection-moving-speed.md) | Athlete selection: limb speed while moving | Accepted |
| [0017](0017-camera-stabilisation.md) | Stabilise the keypoints when the tripod moves | Accepted |
| [0018](0018-start-anchored-on-the-sprint.md) | Start detection anchored on the sprint | Accepted |
| [0019](0019-transferred-references-and-low-fps.md) | Borrowed references weigh less; short times not advised below 50 fps | Accepted |
| [0020](0020-spike-test-and-step-numbering.md) | Spike test that keeps landings, and no numbering without step 1 | Accepted |
| [0021](0021-foot-off-by-toe-speed.md) | Foot-off found by the toe speed, not by the onset of its displacement | Accepted |
| [0022](0022-two-pass-pose.md) | High-speed clips: find the start first, then read only the start in full | Accepted |
