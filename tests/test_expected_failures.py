"""The expected-failures table (`tests/expected_failures.py`): a listed id that no collected test has is named when the
whole suite is collected, and a partial run (a file, a test, a filter) does not trip on what it did not collect."""

from pathlib import Path

from tests.expected_failures import CLOSURE_TIME, EXPECTED_FAILURES, NOT_STRICT, is_whole_suite, missing

ROOT = Path(__file__).resolve().parents[1]


def test_every_listed_id_is_found_when_all_of_them_are_collected() -> None:
    assert missing(EXPECTED_FAILURES) == []


def test_a_listed_id_that_is_not_collected_is_named() -> None:
    gone = next(iter(EXPECTED_FAILURES))
    assert missing(n for n in EXPECTED_FAILURES if n != gone) == [gone]


def test_only_a_run_of_the_whole_tests_folder_counts_as_whole() -> None:
    assert is_whole_suite([], ROOT, "", "") and is_whole_suite(["tests"], ROOT, "", "")
    assert is_whole_suite([str(ROOT / "tests")], ROOT, "", "")
    assert not is_whole_suite(["tests/test_wiring.py"], ROOT, "", "")
    assert not is_whole_suite(["tests"], ROOT, "kit", "") and not is_whole_suite(["tests"], ROOT, "", "slow")


def test_the_entries_marked_without_strict_are_listed_and_say_they_flip_with_load() -> None:
    assert NOT_STRICT and NOT_STRICT <= EXPECTED_FAILURES.keys()
    assert all(EXPECTED_FAILURES[nodeid] == CLOSURE_TIME for nodeid in NOT_STRICT) and "flaky across load" in CLOSURE_TIME
