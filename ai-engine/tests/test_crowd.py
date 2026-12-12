"""Synthetic crowd data and the density engine. Tests run with the network blocked."""
import copy
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import isfinite

import pytest

from sentra_ai.api.routes import router
from sentra_ai.crowd import synthetic
from sentra_ai.crowd.density import (
    MAX_PEOPLE, DensitySettings, Observation, analyze_zone, analyze_zones, congestion_level,
)

START = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def obs(count, minute=0, *, area=100.0, capacity=200, zone="z", scenario="s",
        source="staff_observation"):
    return Observation(scenario, zone, START + timedelta(minutes=minute), count, area,
                       capacity, source)


@pytest.fixture(scope="module")
def rows():
    return synthetic.generate()


def series(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["scenario_id"], row["zone_id"]].append(row)
    return grouped


# --- dataset -------------------------------------------------------------------

def test_same_seed_same_data_and_committed_files_match(rows):
    assert synthetic.to_csv(synthetic.generate()) == synthetic.to_csv(rows)
    assert synthetic.to_csv(synthetic.generate(seed=1)) != synthetic.to_csv(rows)
    assert synthetic.main(["--check"]) == 0
    assert synthetic.load() == rows


def test_dataset_is_compact_valid_and_covers_the_scenarios(rows):
    synthetic.validate(rows)
    assert len(rows) == 5 * 2 * 6 * 300 <= 20_000
    assert {r["scenario_type"] for r in rows} == set(synthetic.SCENARIOS)
    keys = {(r["scenario_id"], r["zone_id"], r["observed_at"]) for r in rows}
    assert len(keys) == len(rows)
    for group in series(rows).values():
        assert [r["observed_at"] for r in group] == sorted(r["observed_at"] for r in group)


def test_flows_explain_every_count(rows):
    for group in series(rows).values():
        for before, after in zip(group, group[1:]):
            assert after["people_count"] == (
                before["people_count"] + after["arrivals"] - after["departures"])
            assert 0 <= after["departures"] <= before["people_count"]
    assert any(r["internal_arrivals"] for r in rows)


def test_overcrowding_and_empty_zones_occur_and_are_not_clamped(rows):
    peaks = defaultdict(float)
    for r in rows:
        kind = r["scenario_type"]
        peaks[kind] = max(peaks[kind], r["people_count"] / r["capacity"])
    assert peaks["temporary_congestion"] > 1.15 and peaks["post_event_dispersal"] > 1.0
    assert peaks["normal_day"] < 1.0
    ends = [g[-1]["people_count"] for (scenario, _), g in series(rows).items()
            if "dispersal" in scenario]
    assert ends and max(ends) == 0


@pytest.mark.parametrize("damage", [
    lambda r: r[7].update(people_count=-1),
    lambda r: r[7].update(people_count=r[7]["people_count"] + 5),
    lambda r: r[7].update(capacity=0),
    lambda r: r[7].update(area_m2=float("nan")),
    lambda r: r[7].update(source="authorized_sensor"),
    lambda r: r[7].update(observed_at=r[1]["observed_at"]),
    lambda r: r[7].update(capacity=r[7]["capacity"] + 1),
    lambda r: r[7].update(internal_arrivals=r[7]["internal_arrivals"] + 1,
                          arrivals=r[7]["arrivals"] + 1,
                          people_count=r[7]["people_count"] + 1),
    lambda r: r[7].pop("departures"),
])
def test_broken_datasets_are_rejected(damage):
    small = synthetic.generate(minutes=3, replicates=1)
    damaged = copy.deepcopy(small)
    damage(damaged)
    with pytest.raises(ValueError):
        synthetic.validate(damaged)


def test_zones_are_configurable():
    zones = (synthetic.Zone("a", 10.0, 20),)
    rows = synthetic.generate(zones=zones, minutes=5, replicates=1)
    synthetic.validate(rows)
    assert {r["zone_id"] for r in rows} == {"a"}
    with pytest.raises(ValueError):
        synthetic.generate(zones=())


# --- density engine ------------------------------------------------------------

def test_density_and_occupancy_formulas():
    result = analyze_zone([obs(150)])
    assert result.density_per_m2 == 1.5
    assert (result.occupancy_ratio, result.occupancy_percent) == (0.75, 75.0)
    assert (result.remaining_capacity, result.over_capacity_by) == (50, 0)
    over = analyze_zone([obs(260)])
    assert (over.occupancy_ratio, over.remaining_capacity, over.over_capacity_by) == (1.3, 0, 60)
    assert over.level == "over_capacity"
    assert (result.count_basis, result.quality, result.uncertainty) == ("observed", "known", None)


def test_zero_attendance_is_known_and_low():
    result = analyze_zone([obs(0, source="synthetic")])
    assert (result.density_per_m2, result.occupancy_ratio, result.level) == (0, 0, "low")
    assert result.count_basis == "synthetic"


@pytest.mark.parametrize("count,level", [
    (0, "low"), (99, "low"), (100, "moderate"), (159, "moderate"), (160, "high"),
    (200, "high"), (201, "over_capacity"),
])
def test_level_boundaries(count, level):
    assert congestion_level(count, 200) == level


def test_missing_area_or_capacity_is_unavailable_not_invented():
    no_area = analyze_zone([obs(150, area=None)])
    assert (no_area.density_per_m2, no_area.occupancy_ratio, no_area.level) == (
        None, 0.75, "moderate")
    no_capacity = analyze_zone([obs(150, capacity=None)])
    assert no_capacity.density_per_m2 == 1.5 and no_capacity.level == "unknown"
    assert (no_capacity.occupancy_ratio, no_capacity.remaining_capacity,
            no_capacity.over_capacity_by) == (None, None, None)


@pytest.mark.parametrize("fields", [
    {"count": -1}, {"count": 1.5}, {"count": True}, {"count": float("nan")},
    {"area": 0}, {"area": -3.0}, {"area": float("inf")},
    {"capacity": 0}, {"capacity": -1}, {"capacity": 10.0}, {"source": "estimate"},
    {"zone": " "},
])
def test_invalid_inputs_are_rejected(fields):
    values = {"count": 10, **fields}
    with pytest.raises(ValueError):
        obs(values.pop("count"), **values)


@pytest.mark.parametrize(("changes", "message"), [
    ({"people_count": 10**400}, "people_count"),
    ({"capacity": MAX_PEOPLE + 1}, "capacity"),
    ({"area_m2": 5e-324}, "finite density"),
    ({"area_m2": 10**400}, "finite density"),
    ({"area_m2": float("nan")}, "finite density"),
    ({"area_m2": float("inf")}, "finite density"),
    ({"people_count": float("inf")}, "people_count"),
])
def test_unrepresentable_observation_is_rejected(changes, message):
    fields = dict(scenario_id="s", zone_id="z", observed_at=START, people_count=20,
                  area_m2=25.0, capacity=100, source="synthetic")
    with pytest.raises(ValueError, match=message):
        Observation(**{**fields, **changes})


@pytest.mark.parametrize("at", [
    datetime.min.replace(tzinfo=timezone.utc),
    datetime.max.replace(tzinfo=timezone.utc),
])
def test_density_at_utc_boundary_is_finite_and_over_capacity(at):
    reading = Observation("s", "z", at, MAX_PEOPLE, 1e-292, 100, "synthetic")
    result = analyze_zone([reading], at)
    assert result.observed_at == at
    assert result.level == "over_capacity"
    assert result.people_count == MAX_PEOPLE and result.over_capacity_by == MAX_PEOPLE - 100
    assert result.trend == "unknown"
    assert all(map(isfinite, (result.density_per_m2, result.occupancy_percent)))


@pytest.mark.parametrize("at", [
    datetime.min.replace(tzinfo=timezone(timedelta(hours=1))),
    datetime.max.replace(tzinfo=timezone(timedelta(hours=-1))),
])
def test_unrepresentable_utc_conversion_is_rejected(at):
    with pytest.raises(ValueError, match="UTC range"):
        Observation("s", "z", at, 20, None, None, "synthetic")
    with pytest.raises(ValueError, match="UTC range"):
        analyze_zone([obs(20)], at)


@pytest.mark.parametrize("settings", [
    {"max_age_s": 1e100},
    {"trend_window_s": 10**400},
    {"stable_share_per_min": 1e308},
    {"stable_share_per_min": 10**300},
])
def test_unrepresentable_density_settings_are_rejected(settings):
    with pytest.raises(ValueError):
        DensitySettings(**settings)


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError):
        Observation("s", "z", datetime(2030, 1, 1), 1, None, None, "synthetic")
    with pytest.raises(ValueError):
        analyze_zone([obs(1)], as_of=datetime(2030, 1, 1))


@pytest.mark.parametrize("history", [
    [obs(1, 1), obs(2, 1)], [obs(1, 2), obs(2, 1)], [obs(1), obs(2, 1, zone="y")],
    [obs(1), obs(2, 1, scenario="t")], [obs(1), obs(2, 1, capacity=300)],
    [obs(1), obs(2, 1, area=None)], [obs(1), obs(2, 1, source="synthetic")],
])
def test_inconsistent_histories_are_rejected(history):
    with pytest.raises(ValueError):
        analyze_zone(history)


@pytest.mark.parametrize("counts,trend,slope", [
    ([10, 20, 30, 40], "increasing", 10.0), ([40, 30, 20, 10], "decreasing", -10.0),
    ([50, 51, 50, 51], "stable", None), ([50, 51, 52, 53], "stable", 1.0),
])
def test_trend(counts, trend, slope):
    result = analyze_zone([obs(c, m) for m, c in enumerate(counts)])
    assert result.trend == trend
    if slope is not None:
        assert result.trend_people_per_min == pytest.approx(slope)


def test_trend_uses_only_the_window_and_never_the_future():
    history = [obs(c, m) for m, c in enumerate([200, 150, 20, 20, 20, 20, 20, 20, 190])]
    at = START + timedelta(minutes=7)
    result = analyze_zone(history, as_of=at)
    assert (result.people_count, result.trend) == (20, "stable")
    assert result == analyze_zone(history[:8], as_of=at)
    assert analyze_zone([obs(5)]).trend == "unknown"


def test_counts_seconds_apart_give_no_trend():
    pair = [obs(10), Observation("s", "z", START + timedelta(seconds=1), 15, 100.0, 200,
                                 "staff_observation")]
    assert analyze_zone(pair).trend == "unknown"


def test_stale_and_absent_data_are_not_read_as_calm():
    stale = analyze_zone([obs(10), obs(10, 1)], as_of=START + timedelta(minutes=7))
    assert (stale.quality, stale.level, stale.trend) == ("stale", "unknown", "unknown")
    assert stale.people_count == 10
    assert analyze_zone([]) is None
    assert analyze_zone([obs(10, 5)], as_of=START) is None


def test_all_zones_of_a_scenario_at_one_instant(rows):
    chosen = [synthetic.to_observation(r) for r in rows
              if r["scenario_id"] == "syn-temporary_congestion-1"]
    at = chosen[0].observed_at + timedelta(minutes=165)
    results = analyze_zones(chosen, at)
    assert [r.zone_id for r in results] == sorted(z.id for z in synthetic.ZONES)
    assert all(r.observed_at == at and r.count_basis == "synthetic" for r in results)
    assert any(r.level == "over_capacity" for r in results)
    with pytest.raises(ValueError):
        analyze_zones([obs(1), obs(1, scenario="t")])


def test_settings_are_validated_and_configurable():
    strict = DensitySettings(moderate_from=0.2, high_from=0.4)
    assert congestion_level(100, 200, strict) == "high"
    for bad in ({"moderate_from": 0.9}, {"high_from": float("nan")}, {"max_age_s": -1}):
        with pytest.raises(ValueError):
            DensitySettings(**bad)


def test_no_public_crowd_endpoint_was_added():
    # Contract 0.3.0 adds /summary, /simulate and /crowd; no other path may appear.
    assert {route.path for route in router.routes} == {
        "/health", "/analyze", "/dispatch", "/summary", "/simulate", "/crowd"}
