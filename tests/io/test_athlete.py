from pathlib import Path

import pytest
from pydantic import ValidationError

from sprintlab.io.athlete import AthleteProfile, load_athlete

EXAMPLE = Path(__file__).parents[2] / "examples" / "athlete.example.yaml"


def test_example_profile_is_valid() -> None:
    profile = load_athlete(EXAMPLE)
    assert profile.height == pytest.approx(1.80)
    assert profile.segments.shank == pytest.approx(0.43)
    assert profile.performance.best_30m_start == "blocks"


def test_minimal_profile_defaults_optional_sections() -> None:
    profile = AthleteProfile(name="A", sex="F", height=1.70, mass_kg=60)
    assert profile.segments.thigh is None
    assert profile.performance.pb_100m is None


@pytest.mark.parametrize(
    "override",
    [{"height": 180}, {"mass_kg": 5}, {"sex": "X"}, {"unknown_field": 1}],
)
def test_invalid_profiles_are_rejected(override: dict[str, object]) -> None:
    data: dict[str, object] = {"name": "A", "sex": "M", "height": 1.8, "mass_kg": 75, **override}
    with pytest.raises(ValidationError):
        AthleteProfile.model_validate(data)
