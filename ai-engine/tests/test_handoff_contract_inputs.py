"""Fail closed when the integration acceptance inputs or tests are omitted."""
import pytest

from verify_handoff import CONTRACT_INPUTS, CONTRACT_TESTS, require_contract_inputs


@pytest.fixture
def checkout(tmp_path):
    rows = [{"path": name, "group": group} for name, group in CONTRACT_INPUTS.items()]
    rows.extend({"path": name, "group": "core-test"} for name in CONTRACT_TESTS)
    for name in CONTRACT_INPUTS:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return tmp_path, rows


def test_exact_contract_inputs_pass(checkout):
    require_contract_inputs(*checkout)


def test_missing_fixture_reports_exact_path(checkout):
    root, rows = checkout
    missing = "docs/contracts/m2-consumer/fixtures/dispatch-cases.json"
    (root / missing).unlink()
    with pytest.raises(ValueError, match=missing):
        require_contract_inputs(root, rows)


@pytest.mark.parametrize("name", ["docs/contracts/extra.json", "scripts/other.py", "docs/contracts/../other.json"])
def test_unapproved_manifest_input_is_rejected(checkout, name):
    root, rows = checkout
    rows.append({"path": name, "group": "contract-fixture"})
    with pytest.raises(ValueError, match="allowlist"):
        require_contract_inputs(root, rows)


def test_removing_consumer_tests_is_rejected(checkout):
    root, rows = checkout
    rows = [row for row in rows if row["path"] != "ai-engine/tests/test_consumer_fixtures.py"]
    with pytest.raises(ValueError, match="core selection"):
        require_contract_inputs(root, rows)


def test_case_conflicting_manifest_entries_are_rejected(checkout):
    root, rows = checkout
    rows.append({"path": rows[0]["path"].upper(), "group": rows[0]["group"]})
    with pytest.raises(ValueError, match="Duplicate"):
        require_contract_inputs(root, rows)
