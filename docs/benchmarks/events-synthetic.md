# Event detection — synthetic benchmark

Reproduce: `uv run sprintlab bench-events --fps 60` (and `--fps 30`). 20 synthetic block starts with
known event times; random running direction, front leg and keypoint noise (0.5–2 px for a 300 px
athlete). Measures the algorithm only: **a lower bound of real-video error**. Validation on real
videos against hand-labelled events comes with the CVAT annotations.

## 60 fps (target capture)
1 frame = 16.7 ms

| event | n | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 20 | +10.0 | 16.2 | 36.7 |
| rear_foot_off | 20 | -3.2 | 5.4 | 18.3 |
| front_foot_off | 20 | -3.2 | 6.0 | 15.0 |
| touchdown | 80 | +1.1 | 2.5 | 6.8 |
| toe_off | 80 | +5.2 | 6.6 | 15.5 |

## 30 fps
1 frame = 33.3 ms

| event | n | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|---|
| first_movement | 20 | +2.3 | 12.9 | 33.3 |
| rear_foot_off | 20 | -10.5 | 9.4 | 26.7 |
| front_foot_off | 20 | -11.7 | 10.6 | 30.0 |
| touchdown | 80 | +4.0 | 2.9 | 11.4 |
| toe_off | 80 | -7.8 | 5.9 | 20.2 |

## Reading
- Contacts are located within one frame at 60 fps (touchdown ≤ 7 ms, toe-off ≤ 16 ms): contact
  times of ~170–200 ms are measured to about ±5–8 %.
- The **first movement** is the weakest event: at the very start of the push the body moves by less
  than a pixel, so its timing is limited by keypoint noise (±26 ms reported). Push time
  (first movement → front foot off, ~380 ms) therefore carries about ±7 %.
- Going from 60 to 30 fps roughly doubles foot-off and toe-off errors.
- The per-event uncertainties stored in `events.json` come from the 60 fps table (|bias| + sd).
