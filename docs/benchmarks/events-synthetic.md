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
| touchdown | 400/400 | +0.5 | 2.3 | 7.9 |
| toe_off | 400/400 | +5.7 | 6.4 | 16.5 |

## 30 fps
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 100/100 | +3.6 | 12.9 | 36.5 |
| rear_foot_off | 100/100 | -7.9 | 10.3 | 37.5 |
| front_foot_off | 100/100 | -8.1 | 10.9 | 27.6 |
| touchdown | 400/400 | +2.6 | 3.4 | 15.5 |
| toe_off | 400/400 | +0.7 | 4.4 | 10.6 |

## 30 fps, keypoint jumps on 2 % of leg keypoints and frames
| event | found | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 100/100 | +3.8 | 13.0 | 36.5 |
| rear_foot_off | 100/100 | -9.1 | 11.3 | 43.2 |
| front_foot_off | 100/100 | -8.3 | 11.0 | 27.6 |
| touchdown | 400/400 | +2.6 | 3.5 | 15.3 |
| toe_off | 400/400 | +0.5 | 4.6 | 13.9 |

## What ADR 0020 changed
Same 100 test starts, before → after the new spike test, the numbering rule and the filter fix
([ADR 0020](../adr/0020-spike-test-and-step-numbering.md)). Rules and constants were chosen on
seeds 1000–1099 and on the walk-in test clips.

| condition | event | found | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| 30 fps | touchdown | 398/400 → 400/400 | 30.6 → 3.4 | 267.6 → 15.5 |
| 30 fps | toe_off | 398/400 → 400/400 | 28.4 → 4.4 | 236.6 → 10.6 |
| 30 fps, keypoint jumps | touchdown | 380/400 → 400/400 | 33.5 → 3.5 | 260.8 → 15.3 |
| 30 fps, keypoint jumps | toe_off | 380/400 → 400/400 | 32.7 → 4.6 | 242.1 → 13.9 |
| 60 fps | touchdown | 400/400 → 400/400 | 2.3 → 2.3 | 7.9 → 7.9 |
| 60 fps | toe_off | 400/400 → 400/400 | 6.4 → 6.4 | 16.5 → 16.5 |
| 60 fps, keypoint jumps | touchdown | 397/400 → 400/400 | 2.3 → 2.3 | 7.9 → 7.9 |
| 60 fps, keypoint jumps | toe_off | 397/400 → 400/400 | 6.3 → 6.4 | 16.5 → 16.5 |

The former maximum of ~260 ms was a whole step: the first contact was missed and the second one
was silently reported as step 1.

## Reading
- Contacts are located within half a frame to one frame at both rates (touchdown ≤ 8 ms at 60 fps,
  ≤ 16 ms at 30 fps).
- The **first movement** is the weakest event (sd 11–13 ms, up to 43 ms): at the very start of the
  push the body moves by less than a pixel.
- 30 fps is no longer much worse than 60 fps **here**, because the simulated toes stop dead on the
  ground and have no motion blur. That says nothing about real 30 fps video: the capture protocol
  still asks for 60 fps.
- The uncertainties stored in `events.json` (`EVENT_UNCERTAINTY_S`) are |bias| + sd of the worse of
  the two conditions, never less than half a frame. Where the new values are smaller, the former,
  larger ones are kept until errors are measured on hand-labelled real videos.
