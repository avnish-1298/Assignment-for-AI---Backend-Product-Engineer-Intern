"""The chat evaluation set as tests. A known gap must fail, so a fixed gap is noticed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "evals"))
from run_chat import DATA, check  # noqa: E402


@pytest.mark.parametrize("conversation", [
    pytest.param(c, id=c["name"], marks=[pytest.mark.xfail(
        strict=True, reason=c["known_gap"])] if "known_gap" in c else [])
    for c in DATA["conversations"]])
def test_conversation(conversation):
    assert check(conversation) == []


def test_all_intents_are_covered():
    asked = {s["intent"] for c in DATA["conversations"] for s in c["steps"] if "intent" in s}
    assert asked == {"timeline", "sentiment", "compare", "delete", "cancelled", "clarify",
                     "refuse", "out_of_scope"}
