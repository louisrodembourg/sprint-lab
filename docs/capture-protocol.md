# Capture protocol — filming a sprint start for Sprint Lab

🇫🇷 French version: [capture-protocol.fr.md](capture-protocol.fr.md)

Analysis quality is decided **at capture time**: no algorithm recovers a foot hidden by motion blur or a
frame that was never recorded. This protocol takes ~5 minutes to set up.

## 1. Phone settings
| Setting | Value | Why |
|---|---|---|
| Resolution / frame rate | **1080p at 60 fps** (not 4K) | 60 fps = 16.7 ms per frame for contact times; 1080p is enough for pose and keeps files small |
| Auto / low-light frame rate | **Off** (iPhone: Settings › Camera › Record Video › *Auto FPS* off) | Otherwise the phone silently drops to 30 fps in low light |
| Exposure & focus | **Locked** on the athlete's position (long-press on iPhone, Pro mode on Android) | Avoids pumping exposure/focus as the athlete moves |
| Shutter speed (Pro mode, if available) | **1/500 s or faster** | Main lever against motion blur of the feet |
| Stabilisation / Action mode | **Off** | It crops and warps the image, which breaks calibration |
| HDR video | Off | Better compatibility and consistent exposure |
| Lens | Main **1×** lens | Ultra-wide distorts distances near the edges |

## 2. Camera placement
- **Tripod**, phone in **landscape**, at **hip height (~1 m)**, **perpendicular** to the lane (look straight across the track).
- Distance: about **7–9 m** from the athlete's lane so the frame covers **from 1 m behind the start line to ~8–10 m**. Frame centre around the 4 m mark.
- Do not touch the phone during the start: use a remote, the timer, or a helper who starts recording beforehand.
- Light: sun **behind** the camera or overcast sky; never film against the sun.
- Clothing: tight-fitting, contrasting with the background (hips, knees and ankles must be visible).

**Hand-held or following the runner?** The analysis measures how much the background moves and
returns *inconclusive* ("the camera moved") if it drifts: every timing assumes a fixed camera.

## 3. Calibration markers (pixel → metre)
- Place **4 cones on the lane line closest to the camera**, at **0 m (start line), 2 m, 5 m and 10 m** (or as far as the frame allows). Measure with a tape.
- Write down the **camera-to-lane-line distance** (tape, or number of lanes × 1.22 m) and which lane the athlete uses.
- Keep the cones in frame for the whole session. In the web app, open one start and use **Calibrate with the cones**: click the base of each cone, type its distance and the camera distance; every start of the session is re-analysed. CLI: `--cones cones.json`. Without cones, distances come from your taped thigh + shank (`data/athlete.yaml`, lower confidence), else only as ratios.

## 4. Each session
1. **Standing reference clip** (3 s): stand still, side-on, at the 2 m cone (used to check scale and segment lengths).
2. **5 to 8 starts**, full recovery between them. One video per start; start recording ~3 s before *set*.
3. **Clap**: a helper claps sharply in place of the gun (in view and audible). This enables push-time measurement from the start signal.
4. Note for each start: block settings (front/rear block distance from the line), how it felt, any hand/gate time, wind, shoes.

**Without blocks (three-point start)?** Same setup and camera position. Analyse with
`sprintlab analyze <video> --start three-point`: metrics without a published three-point reference
are compared with the closest one (crouch start without blocks, else block starts for the first
steps), always flagged as borrowed; set-position angles are not compared.

**Whole session:** `sprintlab session data/raw/own/<date>/ --start three-point` analyses every start
and reports your consistency (SD, minimal real change) — at least 3 conclusive starts are needed.

## 5. Transfer and check
- Transfer the **original files** (AirDrop with *All Photos Data* / USB). **Never via WhatsApp or social apps** — they recompress and change the frame rate.
- Put them in `data/raw/own/<YYYY-MM-DD>/start_<n>.<ext>` (this folder is never committed).
- Check each file: `uv run sprintlab qc data/raw/own/<date>/start_1.mov`. Fix the setup if the verdict is `fail`; `warn` lines tell which metrics will carry lower confidence.

## 6. Athlete profile (once)
Copy `examples/athlete.example.yaml` to `data/athlete.yaml` and fill it in. Segment lengths with a tape, standing:
- **thigh**: greater trochanter (bony point on the side of the hip) → lateral knee joint line
- **shank**: lateral knee joint line → lateral malleolus (outer ankle bone)
- **foot**: heel → tip of the longest toe
- **trunk**: greater trochanter → acromion (tip of the shoulder)
- **leg**: greater trochanter → floor, barefoot

Validate with `uv run sprintlab athlete`.
