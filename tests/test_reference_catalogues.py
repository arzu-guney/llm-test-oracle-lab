"""Catalogue consistency, private-data separation, and public task allow-lists."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from tests.reference_checks import assert_expectation

from oracle_lab.tasks import GenerationCondition, generation_paths, public_tasks
from reference_oracles.codec import load_bundles
from reference_oracles.registry import FAULTS, REFERENCE

_ROOT = Path(__file__).resolve().parents[1]
_PUBLIC_TREES = ("specifications", "sample_projects")
_FORBIDDEN_IN_PUBLIC_FILES = ("ECOM-F", "BOOK-F", "reference_oracles")


def test_catalogues_cover_requirements_and_match_the_specifications() -> None:
    bundles = load_bundles()
    seen_requirements: set[str] = set()
    for bundle in bundles:
        prefix = "ECOM" if bundle.scenarios.project == "ecommerce" else "BOOK"
        specification = _ROOT / "specifications"
        text = "\n".join(path.read_text(encoding="utf-8") for path in specification.glob("*.md"))
        documented = set(re.findall(rf"{prefix}-R\d+", text))
        recorded = {item.requirement_id for item in bundle.scenarios.requirements}
        assert recorded == documented
        assert seen_requirements.isdisjoint(recorded)
        seen_requirements.update(recorded)
        categories = {scenario.category.value for scenario in bundle.scenarios.scenarios}
        assert categories == {"typical", "boundary", "invalid"}


def test_every_reference_scenario_holds_for_the_sample_implementation() -> None:
    covered: set[tuple[str, str]] = set()
    for bundle in load_bundles():
        for scenario in bundle.scenarios.scenarios:
            covered.add((scenario.project, scenario.function))
            function = REFERENCE[(scenario.project, scenario.function)]
            assert_expectation(function, scenario, scenario.expected)
    assert covered == set(REFERENCE)


def test_every_fault_matches_its_designated_and_unchanged_cases() -> None:
    for bundle in load_bundles():
        for fault in bundle.faults.faults:
            function = FAULTS[fault.fault_id]
            assert function.__name__ == fault.entrypoint
            distinguished = False
            for check in fault.checks:
                scenario = bundle.scenario(check.scenario_id)
                expectation = (
                    scenario.expected if check.agrees_with_reference else check.faulty_output
                )
                assert expectation is not None
                assert_expectation(function, scenario, expectation)
                reference = REFERENCE[(scenario.project, scenario.function)]
                assert_expectation(reference, scenario, scenario.expected)
                if not check.agrees_with_reference:
                    distinguished = True
            assert distinguished
            designated = next(
                check
                for check in fault.checks
                if check.scenario_id == fault.distinguishing_scenario_id
            )
            assert designated.agrees_with_reference is False


def test_fault_ids_in_code_and_json_are_the_same() -> None:
    recorded = {fault.fault_id for bundle in load_bundles() for fault in bundle.faults.faults}
    assert recorded == set(FAULTS)
    assert recorded == {
        "ECOM-F1",
        "ECOM-F2",
        "ECOM-F3",
        "BOOK-F1",
        "BOOK-F2",
        "BOOK-F3",
    }


def test_public_task_files_do_not_contain_oracle_answers() -> None:
    for tree in _PUBLIC_TREES:
        for path in (_ROOT / tree).rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".md", ".json"}:
                continue
            text = path.read_text(encoding="utf-8")
            for forbidden in _FORBIDDEN_IN_PUBLIC_FILES:
                assert forbidden not in text, f"{path.name} contains {forbidden}"


def test_generation_allow_list_excludes_private_oracle_material() -> None:
    tasks = {task.task_id: task for task in public_tasks()}
    assert set(tasks) == {"ecommerce-pricing", "booking-validation"}
    for task_id, task in tasks.items():
        default_paths = generation_paths(task_id)
        assert default_paths == (task.specification_path,)
        explicit_paths = generation_paths(
            task_id, GenerationCondition.SPECIFICATION_AND_IMPLEMENTATION
        )
        assert explicit_paths[0] == task.specification_path
        assert len(explicit_paths) == 2
        for path in explicit_paths:
            file_path = _ROOT / path
            assert file_path.is_file()
            text = file_path.read_text(encoding="utf-8")
            for forbidden in _FORBIDDEN_IN_PUBLIC_FILES:
                assert forbidden not in text
        with pytest.raises(KeyError):
            generation_paths(f"{task_id}-missing")
