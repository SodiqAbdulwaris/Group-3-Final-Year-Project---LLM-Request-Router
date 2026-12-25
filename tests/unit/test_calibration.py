import pytest

from app.calibration import matches


@pytest.mark.parametrize("reply", ["B", "(B)", "[b]", "**B**", "`B`", "B.", " (B). ", "$B$", "**(B)**"])
def test_answer_wrappers_do_not_count_against_a_model(reply):
    assert matches(reply, "B")


@pytest.mark.parametrize(("reply", "answer"), [
    ("A", "B"), ("The answer is B", "B"), ("(A) or (B)", "B"), ("12.5", "125"),
    ("-5", "5"), ("18", "17"), ("", "B"), (None, "B"),
])
def test_wrong_or_wordy_answers_still_fail(reply, answer):
    assert not matches(reply, answer)


@pytest.mark.parametrize(("reply", "answer"), [("*", "**"), ("**", "*"), ("$", "*"), ("args", "*args"), ("a", "a*")])
def test_symbols_that_are_part_of_the_answer_are_kept(reply, answer):
    assert not matches(reply, answer)


@pytest.mark.parametrize("reply", ["**15.**", "(15).", "`15`."])
def test_periods_and_wrappers_nest_in_either_order(reply):
    assert matches(reply, "15")
