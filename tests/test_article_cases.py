"""The evaluation set as tests. A known gap must fail, so a fixed gap is noticed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "evals"))
from run_articles import DATA, check  # noqa: E402


@pytest.mark.parametrize("case", [
    pytest.param(case, id=case["name"], marks=[pytest.mark.xfail(
        strict=True, reason=case["known_gap"])] if "known_gap" in case else [])
    for case in DATA["cases"]])
def test_article_case(case):
    assert check(case) == []
