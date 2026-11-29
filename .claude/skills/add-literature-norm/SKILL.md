---
name: add-literature-norm
description: Add or update an elite reference value (target norm) from the sprint biomechanics literature in norms/*.yaml — block start, set position, first steps, acceleration. Use this whenever a target value, threshold, "elite average", importance weight or performance determinant is introduced, even if the user casually quotes a number ("les élites ont le genou à 90°") — no number enters the project without a verified citation.
---

# Add a literature norm

Norms drive the comparison and the ranking of cues, so a wrong or invented norm silently produces wrong
coaching advice. The goal of this skill is to make every number traceable to a specific table in a
specific paper, with enough context to judge whether it applies to our 2D 60 fps measurement.

## 1. Identify the source
- Full reference + DOI. Prefer peer-reviewed studies and reviews (e.g. Bezodis et al. 2019 block-start review; Nagahara step-by-step acceleration studies; Slawinski 2010; Debaere 2013; Ciacci 2017; Mero 1992).
- **Read the value in the paper itself** (abstract, table, figure). If you cannot access the text, stop and ask the user for the PDF instead of relying on memory — recalled numbers are the main risk here.

## 2. Record the context
- Population: level (world-class / national / trained), sex, n, age if given, and a `cohort` id
  (same athletes in two papers = same cohort, never pooled)
- Start type: `blocks` or `three_point` (what the reference athletes performed)
- Measurement method: 3D motion capture, force plates, high-speed video (fps), 2D video
- Exact definition used by the authors (angles can be defined differently — e.g. knee angle 180° = extended vs 0° = extended). Map it to our metric definition and note any conversion.

## 3. Write the entry
Append to `norms/<phase>.yaml`, validated by the pydantic schema in `sprintlab.norms`:
```yaml
- norm_id: front_knee_angle_set__ref_author_year
  metric_id: front_knee_angle_set
  phase: set
  mean: <value>
  sd: <value>
  unit: deg
  population: {level: "...", sex: "M", n: 0, cohort: "..."}
  start_type: blocks
  method: "3D motion capture, 250 Hz"
  source: {citation: "Author et al. (Year). Title. Journal.", doi: "10.xxxx/...", location: "Table 2, p. 5"}
  evidence_level: A   # A: several studies agree / review; B: single good study; C: weak, expert opinion
  importance: 0.0     # 0-1 weight for advice ranking
  importance_rationale: "why this matters for performance, with the reference that shows it"
  reliability: high   # high | medium | low (low = applicability doubtful for 2D 60 fps or definition mismatch)
  notes: "definition conversion, caveats"
```
- `importance` partly involves judgement: say so in `importance_rationale` and tie it to evidence such as associations with performance (e.g. normalised average horizontal external power).
- If several studies give different values, add one entry per source; aggregation is done in code, not by hand.

## Done when
- The schema validation test passes (`uv run pytest tests/norms`).
- Every field above is filled; `location` points to an exact table/figure/page.
- Any doubt about applicability is reflected in `reliability` and `notes`, and mentioned to the user.
