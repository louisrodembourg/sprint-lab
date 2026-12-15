# Literature norms

Elite target values per metric and phase, one YAML file per source or per phase, added with the
`add-literature-norm` skill. Every value has a full citation (DOI), the exact table/page, population
(level, sex, n), measurement method, mean ± SD, evidence level (A/B/C) and an importance weight with
justification. Values are never entered from memory.

| File | Source | Population |
|---|---|---|
| `bezodis2019_world_indoor_2018.yaml` | Bezodis et al. (2019), Tables 2–3 | 8 men, 2018 World Indoor 60 m final |
| `walker2021_world_indoor_2018.yaml` | Walker et al. (2021), Tables 1–2 | the same 8 athletes |
| `shinohara2015_crouch_no_blocks.yaml` | Shinohara & Maeda (2015), Tables 2–4, crouch start **without blocks** (`start_type: crouch_no_blocks`) | 9 male university sprinters (100 m 10.89 ± 0.34 s) |
| `dallaire2023_three_point.yaml` | Dallaire (2023) M.Sc. thesis, p. 46, **three-point** set knees (`start_type: three_point`) | 15 university American-football players |
| `slawinski2016_three_point.yaml` | Slawinski et al. (2016), Table 1, **three-point** start duration (`block_time`) | 18 physical-education students, feet parallel |

Both files share `population.cohort: WIC2018-60m-men-final`, so they are never pooled as two samples
(ADR 0007). Generated per-metric pages: `docs/metrics/`.

## Three-point (no-block) starts
Published kinematics of three-point starts by sprinters are rare. Sources examined (2026-11-30):

| Source | Verdict | Why |
|---|---|---|
| Shinohara & Maeda (2015) Japan J Phys Educ Health Sport Sci 60:667-684, doi 10.5432/jjpehss.14078 | **used as a proxy** (`crouch_no_blocks`, `reliability: low`, flagged as from another start) | Sprinters, crouch start without blocks, force plates. Hands not described (likely two hands). Only onset-free durations entered (single-leg push, contacts 1–2): block and double-leg push times start at force onset, earlier than the visible movement we detect. No set-position angles in tables. |
| Bonnechère et al. (2014) J Sports Sci Med 13:423-429 | rejected | American-football players and students, head and trunk only, trunk angle defined ambiguously (89° in Fig. 2 vs 103° in Table 2 for the same position). |
| Lin et al. (2025) Int J Sports Sci Coach, "Start smart" (blocks / three-point / standing) | not read | Not open access: needs the PDF. |
| Slawinski J, Houel N, Bonnefoy-Mazure A, Lissajoux K, Bocquet V, Termoz N (2016) J Sports Sci, doi 10.1080/02640414.2016.1194525 (HAL hal-01467681), read 2026-12-08 | **entered** (`block_time`, `reliability: low`) | 18 physical-education students (2 track athletes), three-point start with the **feet parallel** (Fig. 1d), force plate + 3D capture 200 Hz. Only usable value: start-phase duration T_start 0.507 ± 0.047 s (Table 1, p. 4), from the first marker movement to front-foot toe-off (§2.3) — but the Fig. 1 caption starts it at the signal. Same definition as our `block_time`. Everything else is kinetic (force, ratio of force, power, kinetic energy). Finding: the head–trunk segment gives > 50 % of the forward motion of the CM. |
| Dallaire C (2023) *Analyse de l'influence de différentes positions de départ à trois points d'appui sur la performance au sprint*, M.Sc. thesis, Université Laval (dir. P. Corbeil), read 2026-12-08 | **entered** (set knees, `reliability: low`) | Three-point start **without blocks**, 15 university American-football players < 120 kg (18 tested), cleats on turf, 3D capture 180 Hz (Rizzoli model). Preferred position, set: front knee 72.7 ± 10.1°, rear knee 70.5 ± 14.2° (p. 46), most likely **flexion** angles (≈ 107° / 110° in our convention) — the condition labels disagree between the text (90/70/50) and Table 3-2 (90/110/130), so `reliability: low`. Phase times (Table 3-2) are cut on pelvis-acceleration peaks, not foot events: not comparable. Trunk and shank angles only in bar charts (Fig. 3-3): not entered. Finding: trunk (thorax) inclination at the end of the push is the first predictor of 10-yd time (R² = 0.34, Table 3-3), then first-step length and shank angle at step 1; rear knee angle has no effect on 10-yd time. |

For a three-point clip: the front and rear knee angles in the set position (Dallaire 2023) and the
block time, i.e. first movement to front-foot take-off (Slawinski et al. 2016), have native
three-point references (`reliability: low`); the other set-position angles, reaction time and
double-leg push have **no reference** (measured and shown, never compared); the single-leg push and
contacts 1–2 use the no-block crouch start; the other first-step metrics borrow block-start
references. Every proxy is flagged as a reference from another start and weighs half in the advice
ranking (ADR 0019). The reports and the app say "reference", not "elite": the populations differ
(World-class block starters, university sprinters, football players, PE students).
