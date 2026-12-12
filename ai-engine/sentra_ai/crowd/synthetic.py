"""Seeded generator of explicitly synthetic festival crowd observations.

    python -m sentra_ai.crowd.synthetic            # writes data/crowd/
    python -m sentra_ai.crowd.synthetic --check    # compares with the files

Zones, areas, capacities, schedules and flows are invented. Each zone follows a
scripted share of its capacity over time; people move between zones or enter
and leave the site, so for every zone and minute
    count[t] = count[t-1] + arrivals[t] - departures[t].
Overcrowding is generated on purpose and never clamped to capacity.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sentra_ai.crowd.density import Observation

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "crowd"
GENERATOR_VERSION = "crowd-gen-1"
SEED = 3605
MINUTES = 300
REPLICATES = 2
FIELDS = ("scenario_id", "scenario_type", "zone_id", "observed_at", "people_count", "area_m2",
          "capacity", "arrivals", "departures", "internal_arrivals", "internal_departures",
          "source")


@dataclass(frozen=True)
class Zone:
    id: str
    area_m2: float
    capacity: int


ZONES = (  # fictional
    Zone("syn-main-stage", 2400.0, 4000),
    Zone("syn-second-stage", 900.0, 1500),
    Zone("syn-food-court", 700.0, 800),
    Zone("syn-entrance", 400.0, 500),
    Zone("syn-chill", 1200.0, 900),
    Zone("syn-merch", 200.0, 150),
)

# (share of the duration, share of capacity) knots; linear in between.
_QUIET = ((0.0, 0.05), (0.4, 0.45), (0.7, 0.5), (1.0, 0.15))
SCENARIOS = {
    "normal_day": {
        "targets": {"syn-entrance": ((0.0, 0.2), (0.2, 0.7), (0.5, 0.25), (1.0, 0.4))},
        "moves": (),
    },
    "concert_peak": {
        "targets": {
            "syn-main-stage": ((0.0, 0.1), (0.4, 0.4), (0.55, 0.95), (0.75, 0.97),
                               (0.9, 0.3), (1.0, 0.2)),
            "syn-food-court": ((0.0, 0.2), (0.4, 0.6), (0.55, 0.2), (0.8, 0.9), (1.0, 0.3)),
        },
        "moves": (("syn-second-stage", "syn-main-stage", 0.45, 0.55, 0.04),),
    },
    "zone_movement": {
        "targets": {
            "syn-second-stage": ((0.0, 0.2), (0.35, 0.8), (0.5, 0.2), (1.0, 0.3)),
            "syn-main-stage": ((0.0, 0.2), (0.35, 0.25), (0.5, 0.7), (0.7, 0.7),
                               (0.8, 0.3), (1.0, 0.3)),
            "syn-food-court": ((0.0, 0.2), (0.7, 0.3), (0.8, 0.95), (1.0, 0.4)),
        },
        "moves": (("syn-second-stage", "syn-main-stage", 0.35, 0.5, 0.06),
                  ("syn-main-stage", "syn-food-court", 0.7, 0.8, 0.02)),
    },
    "temporary_congestion": {
        "targets": {
            "syn-food-court": ((0.0, 0.2), (0.4, 0.6), (0.5, 1.4), (0.6, 1.4), (0.7, 0.5),
                               (1.0, 0.3)),
            "syn-entrance": ((0.0, 0.3), (0.2, 0.5), (0.25, 1.35), (0.33, 1.35), (0.42, 0.4),
                             (1.0, 0.3)),
        },
        "moves": (("syn-main-stage", "syn-food-court", 0.43, 0.52, 0.02),),
    },
    "post_event_dispersal": {
        "targets": {
            **{z: ((0.0, 0.75), (0.3, 0.8), (0.75, 0.0), (1.0, 0.0)) for z in (
                "syn-main-stage", "syn-second-stage", "syn-food-court", "syn-chill",
                "syn-merch")},
            "syn-entrance": ((0.0, 0.2), (0.3, 0.3), (0.45, 1.2), (0.6, 0.9), (0.85, 0.0),
                             (1.0, 0.0)),
        },
        "moves": (("syn-main-stage", "syn-entrance", 0.35, 0.55, 0.02),),
    },
}


def _interpolate(knots, x: float) -> float:
    if x <= knots[0][0]:
        return knots[0][1]
    for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return knots[-1][1]


def generate(seed: int = SEED, zones: tuple[Zone, ...] = ZONES, minutes: int = MINUTES,
             replicates: int = REPLICATES) -> list[dict]:
    """Rows ordered by scenario, time and zone. Same arguments, same rows."""
    if minutes < 2 or replicates < 1 or len({z.id for z in zones}) != len(zones) or not zones:
        raise ValueError("need unique zones, at least 2 minutes and 1 replicate")
    rows = []
    day = 0
    for kind, script in SCENARIOS.items():
        for replicate in range(1, replicates + 1):
            scenario_id = f"syn-{kind}-{replicate}"
            rng = random.Random(f"{GENERATOR_VERSION}:{seed}:{scenario_id}")
            start = datetime(2030, 6, 1, 14, tzinfo=timezone.utc) + timedelta(days=day)
            day += 1
            scale = {z.id: rng.uniform(0.9, 1.1) for z in zones}
            shift = rng.uniform(-0.03, 0.03)

            def target(zone: Zone, minute: int) -> float:
                x = minute / (minutes - 1) - shift
                share = _interpolate(script["targets"].get(zone.id, _QUIET), x)
                return share * scale[zone.id] * zone.capacity

            counts = {z.id: round(target(z, 0)) for z in zones}
            for minute in range(minutes):
                inside = {z.id: 0 for z in zones}  # arrived from another zone
                outward = {z.id: 0 for z in zones}  # left for another zone
                arrivals = {z.id: 0 for z in zones}
                departures = {z.id: 0 for z in zones}
                if minute:
                    for source, destination, begin, end, rate in script["moves"]:
                        if source in counts and destination in counts and \
                                begin <= minute / (minutes - 1) - shift < end:
                            moved = min(counts[source] - outward[source], round(
                                counts[source] * rate * rng.uniform(0.7, 1.3)))
                            outward[source] += moved
                            inside[destination] += moved
                    for zone in zones:
                        z = zone.id
                        goal = target(zone, minute)
                        gap = goal - (counts[z] + inside[z] - outward[z])
                        step = math.copysign(math.ceil(abs(gap) * 0.2), gap) if abs(gap) >= 1 \
                            else 0
                        step = round(step + rng.gauss(0, 0.4 * math.sqrt(goal)))
                        # Only people present a minute ago can leave.
                        leaving = min(max(-step, 0), counts[z] - outward[z])
                        arrivals[z] = inside[z] + max(step, 0)
                        departures[z] = outward[z] + leaving
                        counts[z] += arrivals[z] - departures[z]
                stamp = (start + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")
                rows += [{
                    "scenario_id": scenario_id, "scenario_type": kind, "zone_id": zone.id,
                    "observed_at": stamp, "people_count": counts[zone.id],
                    "area_m2": zone.area_m2, "capacity": zone.capacity,
                    "arrivals": arrivals[zone.id], "departures": departures[zone.id],
                    "internal_arrivals": inside[zone.id],
                    "internal_departures": outward[zone.id], "source": "synthetic",
                } for zone in zones]
    return rows


def to_observation(row: dict) -> Observation:
    return Observation(
        row["scenario_id"], row["zone_id"], datetime.fromisoformat(row["observed_at"]),
        row["people_count"], row["area_m2"], row["capacity"], row["source"])


def validate(rows: list[dict]) -> None:
    """Raise ValueError on any broken schema, ordering or flow rule."""
    last: dict[tuple, dict] = {}
    transfers: dict[tuple, int] = {}
    for row in rows:
        if set(row) != set(FIELDS):
            raise ValueError("unexpected fields")
        if row["source"] != "synthetic":
            raise ValueError("every generated row must be marked synthetic")
        observation = to_observation(row)  # counts, area, capacity, timestamp
        if observation.area_m2 is None or observation.capacity is None:
            raise ValueError("generated rows have an area and a capacity")
        flows = [row[k] for k in ("arrivals", "departures", "internal_arrivals",
                                  "internal_departures")]
        if any(type(v) is not int or v < 0 for v in flows) or \
                flows[2] > flows[0] or flows[3] > flows[1]:
            raise ValueError("flows must be consistent non-negative integers")
        key = (row["scenario_id"], row["zone_id"])
        previous = last.get(key)
        if previous:
            if observation.observed_at <= to_observation(previous).observed_at:
                raise ValueError("duplicate or out-of-order observation")
            if (row["area_m2"], row["capacity"]) != (previous["area_m2"], previous["capacity"]):
                raise ValueError("area or capacity changed")
            if row["departures"] > previous["people_count"] or row["people_count"] != \
                    previous["people_count"] + row["arrivals"] - row["departures"]:
                raise ValueError("arrivals and departures do not explain the count")
        last[key] = row
        moment = (row["scenario_id"], row["observed_at"])
        transfers[moment] = transfers.get(moment, 0) + flows[2] - flows[3]
    if any(transfers.values()):
        raise ValueError("people moving between zones are not conserved")


def to_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def load(path: Path = DATA_DIR / "observations.csv") -> list[dict]:
    integers = ("people_count", "capacity", "arrivals", "departures", "internal_arrivals",
                "internal_departures")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row.update({k: int(row[k]) for k in integers}, area_m2=float(row["area_m2"]))
    validate(rows)
    return rows


def manifest(rows: list[dict], seed: int) -> dict:
    return {
        "synthetic": True,
        "note": "Invented zones, capacities and behaviour. Not evidence about any real "
                "festival and not a safety standard.",
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "minutes_per_scenario": MINUTES,
        "interval_seconds": 60,
        "replicates_per_type": REPLICATES,
        "rows": len(rows),
        "scenarios": sorted({r["scenario_id"] for r in rows}),
        "zones": [asdict(z) for z in ZONES],
        "units": {"people_count": "people", "area_m2": "square metres", "capacity": "people",
                  "arrivals": "people in the preceding minute",
                  "departures": "people in the preceding minute",
                  "observed_at": "UTC"},
        "forecasting_use": "Split by scenario_id or by time. Use only rows at or before the "
                           "forecast instant. scenario_type is a generator label, not a feature.",
        "observations_sha256": hashlib.sha256(to_csv(rows).encode()).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=DATA_DIR)
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    rows = generate(arguments.seed)
    validate(rows)
    info = manifest(rows, arguments.seed)
    data_path, info_path = arguments.out / "observations.csv", arguments.out / "manifest.json"
    if arguments.check:
        same = (data_path.read_text(encoding="utf-8") == to_csv(rows)
                and json.loads(info_path.read_text(encoding="utf-8")) == info)
        print("identical" if same else "DIFFERENT")
        return 0 if same else 1
    arguments.out.mkdir(parents=True, exist_ok=True)
    data_path.write_text(to_csv(rows), encoding="utf-8", newline="\n")
    info_path.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(rows)} rows, sha256 {info['observations_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
