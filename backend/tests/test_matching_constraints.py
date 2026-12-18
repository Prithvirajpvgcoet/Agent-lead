from app.schemas import BuyerProfile
from app.services.analysis import matches, drafts, score


def test_budget_and_unknown_constraints():
    assert matches(BuyerProfile(budget_max=100000)) == []
    assert matches(BuyerProfile()) == []
    assert matches(BuyerProfile(budget_max=900000, property_type='townhouse')) == []
    assert matches(BuyerProfile(budget_max=900000, commute='20 minutes to Austin')) == []


def test_deal_breakers_and_no_match_draft():
    profile = BuyerProfile(budget_max=100000, deal_breakers=['walkable'])
    email, brief = drafts(profile, score(profile), matches(profile))
    assert 'No town candidates' in email.body
    assert 'No verified town candidates' in brief.summary
    candidates = matches(BuyerProfile(budget_max=900000, deal_breakers=['walkable']))
    assert not {'Maple Grove', 'Lakeview', 'Downtown East'} & {m.name for m in candidates}
