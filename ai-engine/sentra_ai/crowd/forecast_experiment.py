"""M3.6-B: one bounded forecasting comparison on the synthetic crowd data.

    python -m sentra_ai.crowd.forecast_experiment

Everything under "predeclared" was fixed before the first fit. Replicate 1 of
each scenario type is development, replicate 2 is held out and scored only
after the approach is selected. The command refuses to run twice.
"""
import hashlib
import json
import math
import statistics
import time
from collections import defaultdict
from pathlib import Path

import numpy
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

from sentra_ai.crowd import synthetic
from sentra_ai.crowd.forecast import (
    BASELINES, CONFIG_PATH, FEATURE_NAMES, HISTORY_POINTS, HORIZONS, Forecaster,
    features, forecast_zone, load_forecaster, slope_per_min,
)

ROOT = synthetic.DATA_DIR.parents[1]
REPORT_DIR = ROOT / "reports" / "forecasting"
MODEL_DIR = ROOT / "models" / "forecasting"

# --- predeclared -------------------------------------------------------------

SEED = 3606
FIT_LIMIT = 20
MIN_GAIN = 0.05  # an ML model must be this much better than the best baseline
MIN_FOLD_WINS = 4  # and better on at least this many of the 5 development folds
RF_PARAMS = {"n_estimators": 100, "max_depth": 10, "min_samples_leaf": 20, "n_jobs": 1}
ML_METHODS = ("linear_regression", "random_forest")  # the tie preference order
PREDECLARED = {
    "split": "replicate 1 of every scenario type: development; replicate 2: held out",
    "development_validation": "leave one development scenario out (5 folds)",
    "target": "change in count / capacity at +5, +10, +15 minutes (one multi-output model)",
    "features": list(FEATURE_NAMES),
    "baselines": list(BASELINES),
    "models": {"linear_regression": "ordinary least squares", "random_forest": RF_PARAMS},
    "primary_metric": "mean over horizons of development out-of-fold MAE, as a share of "
                      "capacity",
    "selection": "best baseline, unless an ML model is at least 5% better on the primary "
                 "metric, no worse at any horizon and better on at least 4 of 5 folds; among "
                 "those, linear regression unless random forest is 5% better again",
    "interval": "90th percentile of development out-of-fold absolute error per horizon",
    "fit_limit": FIT_LIMIT,
    "seed": SEED,
}
# -----------------------------------------------------------------------------


class Budget:
    def __init__(self, limit: int = FIT_LIMIT):
        self.limit, self.count = limit, 0

    def fit(self, name: str, matrix, targets):
        if self.count >= self.limit:
            raise RuntimeError("estimator fit budget exhausted")
        self.count += 1
        model = LinearRegression() if name == "linear_regression" else \
            RandomForestRegressor(random_state=SEED, **RF_PARAMS)
        return model.fit(matrix, targets)


def samples(rows: list[dict]) -> dict:
    """One sample per (scenario, zone, minute) with full history and horizons."""
    series = defaultdict(list)
    for row in rows:
        series[row["scenario_id"], row["zone_id"]].append(row)
    out = defaultdict(list)
    for (scenario, zone), group in sorted(series.items()):
        counts = [r["people_count"] for r in group]
        capacity = group[0]["capacity"]
        for t in range(HISTORY_POINTS - 1, len(counts) - max(HORIZONS)):
            window = counts[t - HISTORY_POINTS + 1 : t + 1]  # nothing after t
            future = [counts[t + h] for h in HORIZONS]
            slope = slope_per_min(window[-6:])
            out["x"].append(features(window, capacity))
            out["y"].append([(f - counts[t]) / capacity for f in future])
            out["now"].append(counts[t])
            out["future"].append(future)
            out["capacity"].append(capacity)
            out["persistence"].append([counts[t]] * len(HORIZONS))
            out["linear_trend"].append([max(0.0, counts[t] + slope * h) for h in HORIZONS])
            out["scenario"].append(scenario)
            out["kind"].append(group[0]["scenario_type"])
            out["zone"].append(zone)
    return {k: numpy.array(v) for k, v in out.items()}


def counts_from_changes(data: dict, changes) -> numpy.ndarray:
    return numpy.maximum(data["now"][:, None] + changes * data["capacity"][:, None], 0.0)


def errors(data: dict, predicted, mask=None) -> dict:
    mask = numpy.ones(len(data["now"]), bool) if mask is None else mask
    difference = predicted[mask] - data["future"][mask]
    share = difference / data["capacity"][mask][:, None]
    return {"samples": int(mask.sum()), "horizons": {
        str(h): {"mae": float(numpy.abs(difference[:, i]).mean()),
                 "rmse": float(math.sqrt((difference[:, i] ** 2).mean())),
                 "mae_share": float(numpy.abs(share[:, i]).mean())}
        for i, h in enumerate(HORIZONS)}}


def primary(report: dict) -> float:
    return statistics.mean(v["mae_share"] for v in report["horizons"].values())


def exceedance(data: dict, predicted) -> dict:
    """Over-capacity at the target time; `onset` counts only zones not over now."""
    result = {}
    capacity = data["capacity"][:, None]
    truth, flagged = data["future"] > capacity, numpy.rint(predicted) > capacity
    for name, rows in (("all", numpy.ones(len(data["now"]), bool)),
                       ("onset", data["now"] <= data["capacity"])):
        result[name] = {}
        for i, h in enumerate(HORIZONS):
            t, f = truth[rows, i], flagged[rows, i]
            hits = int((t & f).sum())
            result[name][str(h)] = {
                "actual": int(t.sum()), "predicted": int(f.sum()), "hits": hits,
                "precision": hits / int(f.sum()) if f.sum() else None,
                "recall": hits / int(t.sum()) if t.sum() else None}
    return result


def select(report: dict, folds: dict) -> tuple[str, str]:
    scores = {name: primary(r) for name, r in report.items()}
    baseline = min(BASELINES, key=lambda n: (scores[n], BASELINES.index(n)))
    qualified, reasons = [], []
    for name in ML_METHODS:
        gain = 1 - scores[name] / scores[baseline]
        horizons_ok = all(
            report[name]["horizons"][str(h)]["mae_share"]
            <= report[baseline]["horizons"][str(h)]["mae_share"] for h in HORIZONS)
        wins = sum(a < b for a, b in zip(folds[name], folds[baseline]))
        reasons.append(f"{name}: {gain:+.1%} vs {baseline}, no worse at every horizon: "
                       f"{horizons_ok}, folds better: {wins}/5")
        if gain >= MIN_GAIN and horizons_ok and wins >= MIN_FOLD_WINS:
            qualified.append(name)
    if not qualified:
        return baseline, "no ML model met the policy. " + "; ".join(reasons)
    chosen = qualified[0]
    if len(qualified) == 2 and scores["random_forest"] < (1 - MIN_GAIN) * \
            scores["linear_regression"]:
        chosen = "random_forest"
    return chosen, "; ".join(reasons)


def run(rows: list[dict], report_dir: Path = REPORT_DIR, model_dir: Path = MODEL_DIR,
        config_path: Path = CONFIG_PATH) -> dict:
    if (report_dir / "results.json").exists():
        raise RuntimeError("results exist; this experiment runs once")
    started = time.perf_counter()
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "predeclared.json").write_text(
        json.dumps(PREDECLARED, indent=2) + "\n", encoding="utf-8", newline="\n")
    development = samples([r for r in rows if r["scenario_id"].endswith("-1")])
    held_out_rows = [r for r in rows if r["scenario_id"].endswith("-2")]
    if set(development["scenario"]) & {r["scenario_id"] for r in held_out_rows}:
        raise AssertionError("a scenario is in both parts")
    budget = Budget()

    # --- development: leave one scenario out ---------------------------------
    scenarios = sorted(set(development["scenario"]))
    out_of_fold = {name: development[name].copy() for name in BASELINES}
    for name in ML_METHODS:
        predicted = numpy.zeros_like(development["future"], dtype=float)
        for held in scenarios:
            test = development["scenario"] == held
            model = budget.fit(name, development["x"][~test], development["y"][~test])
            part = {k: development[k][test] for k in ("now", "capacity")}
            predicted[test] = counts_from_changes(part, model.predict(development["x"][test]))
        out_of_fold[name] = predicted
    dev_report = {n: errors(development, p) for n, p in out_of_fold.items()}
    folds = {n: [primary(errors(development, p, development["scenario"] == s))
                 for s in scenarios] for n, p in out_of_fold.items()}
    selected, reason = select(dev_report, folds)

    # --- final fits on all development data ------------------------------------
    models = {n: budget.fit(n, development["x"], development["y"]) for n in ML_METHODS}
    share_error = numpy.abs(out_of_fold[selected] - development["future"]) / \
        development["capacity"][:, None]
    interval = [float(v) for v in numpy.quantile(share_error, 0.9, axis=0)]

    config = {"method": selected, "features": list(FEATURE_NAMES), "horizons": list(HORIZONS),
              "interval_90_share": interval, "synthetic": True,
              "data_sha256": hashlib.sha256(synthetic.to_csv(rows).encode()).hexdigest()}
    artifact_bytes = None
    if selected == "linear_regression":
        config["coefficients"] = models[selected].coef_.tolist()
        config["intercepts"] = models[selected].intercept_.tolist()
    elif selected == "random_forest":
        import joblib

        model_dir.mkdir(parents=True, exist_ok=True)
        path = model_dir / "random_forest.joblib"
        joblib.dump(models[selected], path, compress=3)
        data = path.read_bytes()
        config["artifact_sha256"] = hashlib.sha256(data).hexdigest()
        artifact_bytes = len(data)
    config["model_version"] = "forecast-" + hashlib.sha256(
        json.dumps(config, sort_keys=True).encode()).hexdigest()[:8]
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8", newline="\n")

    # --- held out: scored once, after selection -------------------------------
    held = samples(held_out_rows)
    predictions = {n: held[n] for n in BASELINES}
    predictions.update({n: counts_from_changes(held, models[n].predict(held["x"]))
                        for n in ML_METHODS})
    held_report = {
        name: {"overall": errors(held, p),
               "by_scenario": {k: errors(held, p, held["kind"] == k)
                               for k in sorted(set(held["kind"]))},
               "exceedance": exceedance(held, p)}
        for name, p in predictions.items()}
    covered = numpy.abs(predictions[selected] - held["future"]) <= \
        numpy.array(interval) * held["capacity"][:, None]

    # --- reproducibility of the selected model -----------------------------------
    difference = 0.0
    if selected in ML_METHODS:
        again = budget.fit(selected, development["x"], development["y"])
        difference = float(numpy.abs(
            again.predict(held["x"]) - models[selected].predict(held["x"])).max())

    forecaster = load_forecaster(config_path) if selected != "random_forest" else Forecaster(
        selected, config["model_version"],
        lambda row: [float(v) for v in models[selected].predict([row])[0]], tuple(interval))
    zone = [synthetic.to_observation(r) for r in held_out_rows
            if r["scenario_id"] == held_out_rows[0]["scenario_id"]
            and r["zone_id"] == held_out_rows[0]["zone_id"]]
    timings = []
    for end in range(HISTORY_POINTS, min(len(zone), HISTORY_POINTS + 200)):
        start = time.perf_counter()
        forecast_zone(zone[:end], zone[end - 1].observed_at, forecaster)
        timings.append((time.perf_counter() - start) * 1000)
    timings.sort()

    report = {
        "synthetic": True,
        "predeclared": PREDECLARED,
        "data_sha256": config["data_sha256"],
        "selected": selected, "selection_reason": reason,
        "model_version": config["model_version"],
        "development": {"scenarios": scenarios, "methods": dev_report,
                        "fold_primary": folds,
                        "exceedance": {n: exceedance(development, p)
                                       for n, p in out_of_fold.items()}},
        "held_out": held_report,
        "interval_90_share": interval,
        "interval_coverage_on_held_out": [float(v) for v in covered.mean(axis=0)],
        "latency_ms": {"p50": statistics.median(timings),
                       "p95": timings[int(0.95 * (len(timings) - 1))],
                       "note": "one zone, full history validation included, in process"},
        "artifact_bytes": artifact_bytes or config_path.stat().st_size,
        "reproducibility_max_difference": difference,
        "budget": {"estimator_fits": budget.count, "fit_limit": budget.limit,
                   "seconds": time.perf_counter() - started},
    }
    (report_dir / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


def main() -> None:
    report = run(synthetic.load())
    print(json.dumps({k: report[k] for k in (
        "selected", "selection_reason", "model_version", "budget",
        "interval_coverage_on_held_out", "latency_ms", "artifact_bytes",
        "reproducibility_max_difference")}, indent=2))
    for part, methods in (("development", report["development"]["methods"]),
                          ("held_out", {n: r["overall"] for n, r in report["held_out"].items()})):
        for name, result in methods.items():
            print(part, name, {h: (round(v["mae"], 1), round(v["rmse"], 1),
                                   round(100 * v["mae_share"], 2))
                               for h, v in result["horizons"].items()})


if __name__ == "__main__":
    main()
