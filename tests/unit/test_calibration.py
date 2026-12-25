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
