from pathlib import Path

import pytest
from pydantic import ValidationError

from sprintlab.norms import load_norms

GOOD = """
_c: &c
  population: {level: elite, sex: M, n: 8, cohort: X}
  start_type: blocks
  method: video
  source: {citation: A, doi: "10.1/x", location: "Table 1", accessed_via: pdf}
  definition_match: same
  evidence_level: B
  reliability: medium
norms:
  - <<: *c
    norm_id: a__x
    metric_id: block_time
    mean: 0.34
    sd: 0.02
    unit: s
    better: target
    importance: 0.3
    importance_rationale: descriptive
"""


def test_repository_norms_load_and_are_sourced() -> None:
    norms = load_norms()
    assert len(norms) >= 20
    for ns in norms.values():
        for n in ns:
            # An exact table, figure or page (a value printed in the text, e.g. a thesis).
            assert n.source.location.startswith(("Table", "Fig", "p. ")), n.norm_id
            # A DOI, or a thesis without one with the repository identifier that locates the PDF.
            assert n.source.doi.startswith(("10.", "none (thesis): ")), n.norm_id


def test_overlapping_cohorts_are_identifiable() -> None:
    by_cohort: dict[str, set[str]] = {}
    for ns in load_norms().values():
        for n in ns:
            by_cohort.setdefault(n.population.cohort, set()).add(n.source.citation.split(" (")[0])
    # Bezodis 2019 and Walker 2021 studied the same 8 athletes: one cohort, never pooled.
    assert by_cohort["WIC2018-60m-men-final"] == {"Bezodis IN et al.", "Walker J et al."}
    assert by_cohort["Kobe-univ-sprinters-2015"] == {"Shinohara Y, Maeda M"}
    assert by_cohort["ULaval-football-2023"] == {"Dallaire C"}
    assert by_cohort["Nanterre-PE-students-2016"] == {"Slawinski J et al."}


def test_schema_rejects_bad_entries(tmp_path: Path) -> None:
    (tmp_path / "ok.yaml").write_text(GOOD)
    assert "block_time" in load_norms(tmp_path)

    (tmp_path / "ok.yaml").write_text(GOOD.replace("better: target", "better: lower"))
    with pytest.raises(ValidationError, match="justified importance"):
        load_norms(tmp_path)

    (tmp_path / "ok.yaml").write_text(GOOD.replace("sd: 0.02", "sd: 0"))
    with pytest.raises(ValidationError):
        load_norms(tmp_path)


def test_duplicate_norm_ids_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(GOOD)
    (tmp_path / "b.yaml").write_text(GOOD)
    with pytest.raises(ValueError, match="duplicate"):
        load_norms(tmp_path)
