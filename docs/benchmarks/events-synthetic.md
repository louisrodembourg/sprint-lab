# Event detection — synthetic benchmark

Reproduce: `uv run sprintlab bench-events --fps 60` (and `--fps 30`). 20 synthetic block starts with
known event times; random running direction, front leg and keypoint noise (0.5–2 px for a 300 px
athlete), on the **realistic** generator: anthropometric skeleton with IK knees, posture-dependent
bounding box, hands/far arm dropping out in the set position, heel lift during the push, pedals
raised above the track. Measures the algorithm only: **a lower bound of real-video error**.
Validation on real videos against hand-labelled events comes with the CVAT annotations.

## 60 fps (target capture)
1 frame = 16.7 ms

| event | n | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 20 | +7.0 | 13.0 | 41.7 |
| rear_foot_off | 20 | -1.8 | 4.5 | 15.0 |
| front_foot_off | 20 | -2.7 | 5.3 | 13.3 |
| touchdown | 80 | +0.9 | 2.0 | 5.7 |
| toe_off | 80 | +5.5 | 6.4 | 15.1 |

## 30 fps
1 frame = 33.3 ms

| event | n | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 20 | +4.0 | 17.2 | 56.7 |
| rear_foot_off | 20 | -11.5 | 9.5 | 33.3 |
| front_foot_off | 20 | -14.5 | 10.5 | 40.0 |
| touchdown | 68 | +8.5 | 7.3 | 23.3 |
| toe_off | 68 | -21.9 | 6.2 | 38.4 |

## Reading
- At 60 fps contacts are located within one frame (touchdown ≤ 6 ms, toe-off ≤ 15 ms): contact
  times of ~170–200 ms are measured to about ±5–8 %.
- The **first movement** is the weakest event (±20 ms): at the very start of the push the body
  moves by less than a pixel. Push time (first movement → front foot off, ~380 ms) carries ~±6 %.
- At 30 fps errors roughly double to triple and **12 of 80 contacts are missed** (detection stops
  with a warning rather than mis-numbering steps): 60 fps is required for contact metrics.
- The per-event uncertainties stored in `events.json` are |bias| + sd of these tables (nearest
  frame rate), never less than half a frame.
