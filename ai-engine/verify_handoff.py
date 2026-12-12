"""Run the explicit source-handoff test selection without local data or models."""
import argparse
import csv
import os
import re
import sys
import tempfile
from pathlib import Path

EXCLUDED = (
"test_same_seed_same_data_and_committed_files_match",
    "test_dataset_is_compact_valid_and_covers_the_scenarios",
    "test_flows_explain_every_count",
    "test_overcrowding_and_empty_zones_occur_and_are_not_clamped",
    "test_broken_datasets_are_rejected",
    "test_zones_are_configurable",
    "test_all_zones_of_a_scenario_at_one_instant",
    "test_features_and_samples_never_use_the_future",
    "test_the_split_is_by_whole_scenario",
    "test_policy_keeps_the_baseline_unless_ml_is_reliably_better",
    "test_the_experiment_is_reproducible_bounded_and_runs_once",
    "test_the_saved_configuration_loads_and_the_rules_service_never_imports_forecasting",
    "test_groups_are_reproducible_disjoint_and_strictly_forward",
    "test_noise_constraints_exclude_permanently_active_policy",
    "test_an_unusable_configuration_falls_back_to_the_baseline",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-vision", action="store_true")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    roots = tuple(os.path.normcase(os.path.abspath(p)) for p in ("data", "models"))
    denials = []

    def guard(event, args):
        if event not in {"open", "os.listdir", "os.scandir"} or not args:
            return
        if isinstance(args[0], (str, bytes, os.PathLike)):
            path = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
            if any(path == root or path.startswith(root + os.sep) for root in roots):
                denials.append(event)
                raise PermissionError("Handoff tests exclude the local data and model trees.")

    sys.addaudithook(guard)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    groups = {"core-test", "optional-test"} if args.include_vision else {"core-test"}
    with open("publication-manifest.tsv", encoding="utf-8", newline="") as stream:
        paths = [row["path"] for row in csv.DictReader(stream, delimiter="\t")
                 if row["group"] in groups]
    if not paths or any(not re.fullmatch(r"ai-engine/tests/test_[a-z_]+\.py", path) for path in paths):
        raise ValueError("Invalid handoff test allowlist.")

    import pytest

    selection = " and ".join(f"not {name}" for name in EXCLUDED)
    with tempfile.TemporaryDirectory(prefix="sentra-handoff-tests-") as directory:
        code = pytest.main([
            "-q", "-p", "no:cacheprovider", "--tb=short", "--basetemp",
            str(Path(directory) / "pytest"), "-k", selection,
            *(path.removeprefix("ai-engine/") for path in paths),
        ])
    print(f"Protected-path guard denials: {len(denials)}")
    return 1 if denials else int(code)


if __name__ == "__main__":
    raise SystemExit(main())
