import pytest
from app.services.analysis import fallback_profile, score, matches

def test_profile_is_null_by_default():
    p=fallback_profile("We are looking for a home with 3 beds under $500k and a garage.")
    assert p.bedrooms == 3 and p.budget_max == 500000 and "garage" in p.must_haves

def test_score_is_bounded():
    s=score(fallback_profile("Pre-approved buyer, 3 beds, budget under $500k, moving in 6 months."))
    assert 0 <= s.score <= 100 and s.tier in {"Hot","Warm","Nurture","Cold"}

def test_matcher_returns_three():
    assert len(matches(fallback_profile("3 beds under $500k"))) == 3
