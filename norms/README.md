# Literature norms

Elite target values per metric and phase, one YAML file per source or per phase, added with the
`add-literature-norm` skill. Every value has a full citation (DOI), the exact table/page, population
(level, sex, n), measurement method, mean ± SD, evidence level (A/B/C) and an importance weight with
justification. Values are never entered from memory.

| File | Source | Population |
|---|---|---|
| `bezodis2019_world_indoor_2018.yaml` | Bezodis et al. (2019), Tables 2–3 | 8 men, 2018 World Indoor 60 m final |
| `walker2021_world_indoor_2018.yaml` | Walker et al. (2021), Tables 1–2 | the same 8 athletes |

Both files share `population.cohort: WIC2018-60m-men-final`, so they are never pooled as two samples
(ADR 0007). Generated per-metric pages: `docs/metrics/`.
