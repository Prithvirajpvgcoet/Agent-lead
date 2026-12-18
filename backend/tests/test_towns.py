import csv
import io
from unittest.mock import Mock
import pytest
from app.schemas import BuyerProfile
from app.services.towns import DATA_PATH, load_towns, match_towns


def test_real_coverage_and_property_series():
    towns = load_towns()
    assert len(towns) == 15
    assert next(t for t in towns if t.name == 'Bee Cave').zhvi_all is None
    result, notes = match_towns(BuyerProfile(budget_max=900000, property_type='condo'))
    assert result
    by_name = {t.name: t for t in towns}
    for candidate in result:
        assert by_name[candidate.name].zhvi_condo_coop <= 900000
        assert 'condo coop' in candidate.facts[0]
    assert result == match_towns(BuyerProfile(budget_max=900000, property_type='condo'))[0]


def test_unsupported_requirements_and_low_budget():
    assert not match_towns(BuyerProfile(budget_max=900000, must_haves=['garage']))[0]
    result, notes = match_towns(BuyerProfile(budget_max=100000))
    assert not result
    assert any('does not mean' in n for n in notes)


def test_loader_rejects_duplicate_identifiers():
    with DATA_PATH.open(encoding='utf-8', newline='') as source:
        reader = csv.DictReader(source)
        fields = reader.fieldnames
        rows = list(reader)
    rows[1]['town_id'] = rows[0]['town_id']
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    path = Mock()
    path.open.return_value = io.StringIO(output.getvalue())
    with pytest.raises(ValueError, match='Duplicate town_id'):
        load_towns(path)
