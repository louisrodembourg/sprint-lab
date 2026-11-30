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

Both files share `population.cohort: WIC2018-60m-men-final`, so they are never pooled as two samples
(ADR 0007). Generated per-metric pages: `docs/metrics/`.

## Three-point (no-block) starts
Published kinematics of three-point starts by sprinters are rare. Sources examined (2026-11-30):

| Source | Verdict | Why |
|---|---|---|
| Shinohara & Maeda (2015) Japan J Phys Educ Health Sport Sci 60:667-684, doi 10.5432/jjpehss.14078 | **used as a proxy** (`crouch_no_blocks`, `reliability: low`, flagged as from another start) | Sprinters, crouch start without blocks, force plates. Hands not described (likely two hands). Only onset-free durations entered (single-leg push, contacts 1–2): block and double-leg push times start at force onset, earlier than the visible movement we detect. No set-position angles in tables. |
| Bonnechère et al. (2014) J Sports Sci Med 13:423-429 | rejected | American-football players and students, head and trunk only, trunk angle defined ambiguously (89° in Fig. 2 vs 103° in Table 2 for the same position). |
| Lin et al. (2025) Int J Sports Sci Coach, "Start smart" (blocks / three-point / standing) | not read | Not open access: needs the PDF. |
| "Mechanics of standing and crouching sprint starts" (HAL hal-01467681) | not read | Repository blocks automated access: needs the PDF. |

For a three-point clip: set-position angles, reaction time, block and double-leg push times have **no
reference** (measured and shown, never compared); the single-leg push and contacts 1–2 use the
no-block crouch start; the other first-step metrics borrow block-start references. Every proxy is
flagged as a reference from another start. The reports and the app say "reference", not "elite":
the populations differ (World-class block starters, university sprinters).
