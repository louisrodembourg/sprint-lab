# 0020 — Spike test that keeps landings, and no numbering without step 1

- **Status:** Accepted (amends 0005, outliers row, and 0006, contacts)
- **Date:** 2026-12-23

## Context
The event benchmark simulated one start 20 times and dropped missed events from its count. With 100
different starts and missed events counted, contacts at 30 fps were wrong by up to 268 ms, and with
keypoint jumps 20 of 400 contacts were missed. Three causes:

1. The spike test (ADR 0005) compared each sample with a line fitted over ±4 frames. At 30 fps that
   is ±133 ms: a toe swinging forward and landing is not a line, and 10 % of the genuine leg samples
   were removed, among them whole landings.
2. When step 1 was missed, the first stance found was the other foot's and was reported as step 1.
   The docstring promised that a missing contact stops the numbering; only later steps were checked.
3. The low-pass filter resampled each run on a grid of step `median(dt)`. With timestamps rounded to
   the millisecond the grid could end one frame early, which froze the last position of the run:
   seen on the real clip, where the athlete leaves the image right after the fourth toe-off.

## Options considered
| Option | Verdict |
|---|---|
| Shorter window for the same linear fit | Two valid neighbours on each side are needed, and a 2-frame spike contaminates them at 30 fps |
| Speed limit on keypoints | A swinging toe is as fast as a jump |
| **Jump away and back**: a run of ≤ 55 ms whose samples are all far from the line between the two samples flanking it, largest first | Kept: a landing does not come back |

On 40 development starts (seeds 1000–1039, noise 1.5 px, leg keypoints):

| | jumps caught | genuine samples removed |
|---|---|---|
| 30 fps, before → after | 93.6 % → 95.8 % | 10.26 % → 0.13 % |
| 60 fps, before → after | 97.6 % → 98.9 % | 0.57 % → 0.05 % |

## Decision
- `reject_spikes` uses the "away and back" test. The threshold stays 0.15 body height, now measured on
  the 95th percentile of the box height (the median box is a crouched athlete), and rises to 5 noise
  standard deviations on very noisy trajectories.
- The foot that left its block first must land first; otherwise no step is numbered and a warning says
  that step 1 was not detected.
- The resampling grid ends exactly on the last sample.

## Consequences
- Test seeds, 30 fps: touchdown sd 30.6 → 3.4 ms, largest error 268 → 16 ms
  ([benchmark](../benchmarks/events-synthetic.md)). 60 fps without jumps is unchanged.
- On the author's 30 fps clip the same events are found, moved by 23 ms at most (less than one frame),
  and 32 keypoint samples are removed instead of 200. There is no hand-labelled truth to say which is
  closer.
- Jumps longer than 55 ms (more than 3 frames at 60 fps, 2 at 30) are not caught by this test, as before
  for more than 3 frames.
- With 4 px of jitter on a 150 px athlete (2.7 % of stature), beyond the benchmark, 2 starts out of 60
  are rejected where the former test rejected none.
