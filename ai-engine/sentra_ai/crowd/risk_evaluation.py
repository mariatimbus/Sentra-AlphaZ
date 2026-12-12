"""One bounded, synthetic advisory-policy comparison. No estimator fitting."""
import argparse
import hashlib
import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median

from sentra_ai.crowd.density import Observation
from sentra_ai.crowd.forecast import CONFIG_PATH, HORIZONS, load_forecaster
from sentra_ai.crowd.risk import POLICIES, PREDICTIVE_STATES, apply_policy, collect_evidence

ROOT = CONFIG_PATH.parents[1]
DATA = ROOT / "data" / "crowd_risk"
REPORTS = ROOT / "reports" / "crowd_risk"
MINUTES = 90
SEED = 36064
RECALL_TARGETS = (0.95, 0.90, 0.80)
MIN_PRECISION = 0.50
MAX_FALSE_EPISODES = 2.0
PROTOCOL = {
    "seed": SEED, "minutes_per_group": MINUTES, "policies": POLICIES,
    "horizons_minutes": HORIZONS, "recall_research_targets": RECALL_TARGETS,
    "precision_floor_per_horizon": MIN_PRECISION,
    "false_signal_episodes_per_zone_hour_ceiling_per_horizon": MAX_FALSE_EPISODES,
    "selection": "Qualify on development noise limits at all horizons, then maximize mean F2 "
                 "and break ties by declared policy order. No qualifying policy means no selection.",
    "noise_rationale": "Require at least one correct signal per false signal and at most two "
                       "false signal runs per monitored zone-hour at each horizon to limit review load.",
    "case": "Issue minute with true occupancy at or below capacity, scored against true "
            "occupancy strictly above capacity at issue + horizon. Unknown/stale is no warning.",
    "episode": "A warning detects an episode only from before its onset and with its target "
               "inside that episode. Lead time uses the earliest such warning. False episodes "
               "are consecutive false-positive issue minutes per scenario and horizon.",
    "exposure": "All issue minutes with an in-range target, including unavailable and already-over "
                "minutes; each group is one synthetic zone.",
    "timing": "Forecasts stay anchored to the last observable sample. The validation target is "
              "anchored to issue time; delays can shorten effective forecast lead.",
}

# Separate fictional scenarios, specified before scoring, with distinct profiles and dates.
# Entries supply a name, scenario kind, capacity, and time/occupancy-percentage knots.
DEVELOPMENT = (
    ("approach", "gradual", 200, ((0, 35), (22, 68), (48, 117), (69, 108), (89, 46))),
    ("short-burst", "abrupt", 180, ((0, 40), (32, 63), (37, 127), (48, 117), (59, 71), (89, 50))),
    ("delayed-ramp", "delayed", 240, ((0, 35), (23, 48), (35, 83), (44, 115), (60, 109), (89, 42))),
    ("long-peak", "sustained", 220, ((0, 78), (15, 111), (69, 126), (89, 112))),
    ("exit-wave", "dispersal", 260, ((0, 133), (18, 115), (34, 71), (68, 32), (89, 20))),
    ("quiet-ramp", "non_congestion", 160, ((0, 36), (30, 75), (53, 89), (68, 75), (89, 56))),
)
FINAL = (
    ("two-arrivals", "gradual", 230, ((0, 36), (27, 74), (41, 65), (65, 119), (89, 88))),
    ("sudden-release", "abrupt", 210, ((0, 56), (42, 57), (44, 140), (55, 121), (67, 68), (89, 46))),
    ("late-counts", "delayed", 190, ((0, 49), (21, 65), (34, 94), (39, 133), (62, 114), (89, 67))),
    ("plateau", "sustained", 250, ((0, 72), (19, 105), (32, 127), (81, 122), (89, 114))),
    ("two-exits", "dispersal", 260, ((0, 127), (17, 91), (32, 84), (43, 99), (59, 58), (89, 16))),
    ("quiet-oscillation", "non_congestion", 175, ((0, 51), (20, 83), (38, 64), (62, 92), (89, 51))),
)


def build_groups(split, specifications, start):
    groups = []
    for day, (name, kind, capacity, knots) in enumerate(specifications):
        identifier = f"synthetic-risk-{split}-{name}"
        rng = random.Random(f"{SEED}:{identifier}")
        values = []
        for (left, p0), (right, p1) in zip(knots, knots[1:]):
            values.extend(p0 + (p1 - p0) * (t - left) / (right - left)
                          for t in range(left, right))
        values.append(knots[-1][1])
        samples = []
        for t, value in enumerate(values):
            delay = 0
            if kind == "delayed":
                delay = (5 if t < 5 else 7 if 24 <= t <= 41 else 0) if split == "dev" else (
                    4 if t < 4 else 6 if 30 <= t <= 46 else 0)
            samples.append([round(capacity * value / 100) + rng.randint(-1, 1), delay])
        groups.append({
            "scenario_id": identifier, "zone_id": f"{identifier}-zone", "kind": kind,
            "start": (start + timedelta(days=day)).isoformat(), "capacity": capacity,
            "samples": samples,
        })
    return groups


def verify_split(development, final):
    def series(groups):
        return [(g["scenario_id"], datetime.fromisoformat(g["start"]), len(g["samples"]))
                for g in groups]

    left, right = series(development), series(final)
    if not left or not right or len({g[0] for g in left + right}) != len(left + right):
        raise ValueError("development and final require distinct scenario groups")
    if max(at + timedelta(minutes=size - 1) for _, at, size in left) >= min(
            at for _, at, _ in right):
        raise ValueError("final observations must all follow development observations")


def _episode_starts(counts, capacity):
    starts = []
    onset = None
    for index, count in enumerate(counts):
        if count <= capacity:
            onset = None
        elif onset is None:
            onset = index
        starts.append(onset)
    return starts


def score_issues(counts, capacity, states, horizon):
    """Score one policy/horizon across a single uninterrupted issue timeline."""
    episodes = _episode_starts(counts, capacity)
    opportunities, warned = set(), {}
    counts_by_case, quality = Counter(), Counter()
    false_runs, last_false = 0, None
    limit = len(counts) - horizon
    for t, (state, input_quality) in enumerate(states[:limit]):
        quality[input_quality] += 1
        quality[f"state_{state}"] += 1
        if counts[t] > capacity:
            continue
        target = t + horizon
        positive = counts[target] > capacity
        predicted = state in PREDICTIVE_STATES
        counts_by_case[("tp" if predicted else "fn") if positive else (
            "fp" if predicted else "tn")] += 1
        if positive:
            onset = episodes[target]
            opportunities.add(onset)
            if predicted and onset not in warned:
                warned[onset] = onset - t
        elif predicted:
            false_runs += last_false != t - 1
            last_false = t
    return {
        "confusion": {key: counts_by_case[key] for key in ("tp", "fp", "fn", "tn")},
        "quality": dict(quality), "monitored_minutes": limit,
        "false_signal_episodes": false_runs, "episode_onset_minutes": sorted(opportunities),
        "lead_by_onset": warned,
    }


def _ratio(n, d):
    return n / d if d else None


def summarize(series):
    totals, quality = Counter(), Counter()
    leads, missed = [], []
    minutes = false_runs = 0
    for identifier, item in series:
        totals.update(item["confusion"])
        quality.update(item["quality"])
        minutes += item["monitored_minutes"]
        false_runs += item["false_signal_episodes"]
        leads.extend(item["lead_by_onset"].values())
        missed.extend([identifier, onset] for onset in item["episode_onset_minutes"]
                      if onset not in item["lead_by_onset"])
    tp, fp, fn, tn = (totals[k] for k in ("tp", "fp", "fn", "tn"))
    return {
        "actual_positive": tp + fn, "actual_negative": fp + tn,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": _ratio(tp, tp + fp),
        "recall": _ratio(tp, tp + fn), "f2": _ratio(5 * tp, 5 * tp + 4 * fn + fp),
        "false_negative_rate": _ratio(fn, tp + fn), "monitored_zone_hours": minutes / 60,
        "false_signal_episodes": false_runs, "false_signal_episodes_per_zone_hour": (
            _ratio(false_runs * 60, minutes)), "episodes_detected": len(leads),
        "episodes_missed": len(missed), "missed_episode_onsets": missed,
        "warning_lead_minutes": {"min": min(leads), "median": median(leads),
                                 "max": max(leads)} if leads else None,
        "input_and_state_counts": dict(quality),
    }


def evaluate(groups, forecaster):
    by_group = {}
    for group in groups:
        identifier, capacity = group["scenario_id"], group["capacity"]
        start = datetime.fromisoformat(group["start"])
        counts = [count for count, _ in group["samples"]]
        observations = [Observation(identifier, group["zone_id"], start + timedelta(minutes=t),
                                    count, None, capacity, "synthetic")
                        for t, count in enumerate(counts)]
        series = {(policy, horizon): [] for policy in POLICIES for horizon in HORIZONS}
        for t, now in enumerate(observations):
            available = [o for i, o in enumerate(observations[:t+1])
                         if i + group["samples"][i][1] <= t]
            evidence = collect_evidence(available, now.observed_at, forecaster)
            quality = evidence.current.quality if evidence.current else "unknown"
            for policy in POLICIES:
                assessment = apply_policy(evidence, policy)
                horizons = dict(assessment.horizon_states)
                for h in HORIZONS:
                    series[policy, h].append((horizons.get(h, assessment.state), quality))
        by_group[identifier] = {
            key: score_issues(counts, capacity, states, key[1]) for key, states in series.items()
        }

    subsets = {"overall": list(by_group), "abrupt": [
        g["scenario_id"] for g in groups if g["kind"] == "abrupt"],
        **{g["scenario_id"]: [g["scenario_id"]] for g in groups}}
    return {
        label: {p: {str(h): summarize((g, by_group[g][p, h]) for g in ids)
                    for h in HORIZONS} for p in POLICIES}
        for label, ids in subsets.items()
    }


def select(development):
    eligible = []
    decisions = {}
    for policy in POLICIES:
        rows = list(development["overall"][policy].values())
        qualified = all(r["precision"] is not None and r["precision"] >= MIN_PRECISION
                        and r["false_signal_episodes_per_zone_hour"] <= MAX_FALSE_EPISODES
                        for r in rows)
        objective = mean(r["f2"] or 0 for r in rows)
        decisions[policy] = {"qualified": qualified, "mean_f2": objective}
        if qualified:
            eligible.append(policy)
    return max(eligible, key=lambda p: decisions[p]["mean_f2"], default=None), decisions


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, ensure_ascii=False, indent=2 if path.parent == REPORTS else None)
        out.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "develop", "final"))
    stage = parser.parse_args().stage
    paths = {split: DATA / f"{split}.json" for split in ("dev", "final")}
    manifest_path = DATA / "manifest.json"
    protocol = json.loads(json.dumps(PROTOCOL))
    if stage == "freeze":
        if manifest_path.exists() or any(p.exists() for p in paths.values()):
            raise SystemExit("Synthetic risk data are already frozen or partially written.")
        dev = build_groups("dev", DEVELOPMENT, datetime(2031, 6, 1, tzinfo=timezone.utc))
        final = build_groups("final", FINAL, datetime(2031, 7, 1, tzinfo=timezone.utc))
        verify_split(dev, final)
        for split, groups in (("dev", dev), ("final", final)):
            _write_once(paths[split], groups)
        _write_once(manifest_path, {
            "synthetic": True, "protocol": protocol, "coefficients_sha256": _sha(CONFIG_PATH),
            "evaluator_sha256": _sha(Path(__file__)),
            "risk_engine_sha256": _sha(Path(__file__).with_name("risk.py")),
            "forecast_engine_sha256": _sha(Path(__file__).with_name("forecast.py")),
            "density_engine_sha256": _sha(Path(__file__).with_name("density.py")),
            "splits": {split: {"sha256": _sha(paths[split]), "groups": len(groups),
                               "observations": sum(len(g["samples"]) for g in groups),
                               "dates": [g["start"] for g in groups]}
                       for split, groups in (("dev", dev), ("final", final))},
        })
        return

    manifest = _read(manifest_path)
    if (manifest["protocol"] != protocol or manifest["coefficients_sha256"] != _sha(CONFIG_PATH)
            or manifest["evaluator_sha256"] != _sha(Path(__file__))
            or manifest["risk_engine_sha256"] != _sha(Path(__file__).with_name("risk.py"))
            or manifest["forecast_engine_sha256"] != _sha(Path(__file__).with_name("forecast.py"))
            or manifest["density_engine_sha256"] != _sha(Path(__file__).with_name("density.py"))):
        raise SystemExit("Frozen protocol, coefficients or evaluation implementation changed.")
    manifest_hash = _sha(manifest_path)
    result_path = REPORTS / ("development.json" if stage == "develop" else "final.json")
    if result_path.exists():
        raise SystemExit("This evaluation stage is already recorded.")
    split = "dev" if stage == "develop" else "final"
    if _sha(paths[split]) != manifest["splits"][split]["sha256"]:
        raise SystemExit("Frozen split hash mismatch.")
    forecaster = load_forecaster()
    if forecaster.method != "linear_regression":
        raise SystemExit("Saved Linear Regression must load for this comparison.")
    result = {"manifest_sha256": manifest_hash, "model_version": forecaster.model_version}
    if stage == "final":
        development = _read(REPORTS / "development.json")
        if development["manifest_sha256"] != manifest_hash:
            raise SystemExit("Selection belongs to a different experiment.")
        result.update(selected=development["selected"],
                      development_report_sha256=_sha(REPORTS / "development.json"))
    result["metrics"] = evaluate(_read(paths[split]), forecaster)
    if stage == "develop":
        result["selected"], result["selection"] = select(result["metrics"])
    _write_once(result_path, result)
    print(f"{stage}: selected {result['selected']}")


if __name__ == "__main__":
    main()
