import pytest

from sentra_ai.dispatch.scoring import (
    ScoringSettings, distance_score, geometric_distance_m, suitability_score,
)
from sentra_ai.schemas import Coordinates


def test_geometric_distance_handles_same_position_and_antimeridian():
    west = Coordinates(latitude=0.0, longitude=-179.999)
    east = Coordinates(latitude=0.0, longitude=179.999)
    assert geometric_distance_m(west, west) == 0
    assert geometric_distance_m(west, east) == pytest.approx(222.390, abs=0.002)
    assert geometric_distance_m(east, west) == geometric_distance_m(west, east)


def test_workload_affects_internal_score_and_weights_are_configurable():
    assert distance_score(500) == 0.5
    assert suitability_score(500, 2) == pytest.approx(0.5)
    assert suitability_score(500, 0) == pytest.approx(0.65)
    assert suitability_score(1000, 0) < suitability_score(500, 0)
    assert suitability_score(500, 0, ScoringSettings(distance_weight=0.5)) == pytest.approx(0.75)


@pytest.mark.parametrize("distance,workload", [
    (None, 0), (500, None), (-1, 0), (float("nan"), 0), (0, -1), (0, False),
])
def test_unknown_or_invalid_inputs_produce_no_composite_score(distance, workload):
    assert suitability_score(distance, workload) is None
