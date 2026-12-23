# Event detection — synthetic benchmark

Reproduce: `uv run sprintlab bench-events --trials 100 --fps 60` (and `--fps 30`; `--glitches 0.02`
for the keypoint jumps). 100 **different** synthetic starts with known event times: random position
of the events between two frames, push, contact and flight durations, running direction, front leg
and keypoint noise (0.5–2 px for a 300 px athlete), on the **realistic** generator. Seeds 5000+ are
the test set; anything that is tuned uses seeds 1000+. Measures the algorithm only: **a lower bound
of real-video error**.

## 60 fps
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 100/100 | +4.0 | 10.8 | 43.0 |
| rear_foot_off | 100/100 | -2.4 | 6.4 | 30.8 |
| front_foot_off | 100/100 | -2.7 | 7.0 | 28.1 |
| touchdown | 400/400 | +0.5 | 2.3 | 7.9 |
| toe_off | 400/400 | +5.7 | 6.4 | 16.5 |

## 60 fps, keypoint jumps on 2 % of leg keypoints and frames
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 100/100 | +4.2 | 10.3 | 27.3 |
| rear_foot_off | 100/100 | -2.7 | 6.7 | 30.8 |
| front_foot_off | 100/100 | -3.5 | 8.0 | 29.1 |
| touchdown | 397/400 | +0.5 | 2.3 | 7.9 |
| toe_off | 397/400 | +5.7 | 6.3 | 16.5 |

## 30 fps
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 100/100 | +3.6 | 12.9 | 36.5 |
| rear_foot_off | 100/100 | -10.2 | 11.4 | 41.9 |
| front_foot_off | 100/100 | -8.1 | 10.9 | 27.6 |
| touchdown | 398/400 | +10.5 | 30.6 | 267.6 |
| toe_off | 398/400 | -9.0 | 28.4 | 236.6 |

## 30 fps, keypoint jumps on 2 % of leg keypoints and frames
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 99/100 | +3.8 | 13.0 | 36.5 |
| rear_foot_off | 99/100 | -10.9 | 13.5 | 72.8 |
| front_foot_off | 99/100 | -8.3 | 11.1 | 42.4 |
| touchdown | 380/400 | +10.6 | 33.5 | 260.8 |
| toe_off | 380/400 | -7.1 | 32.7 | 242.1 |
