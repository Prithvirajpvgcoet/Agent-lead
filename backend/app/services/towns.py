"""Validated local market context; never a listing or route-time search."""
import csv
from datetime import date
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, model_validator
from app.schemas import BuyerProfile, ExcludedTown, TownMatch

DATA_PATH = next((p for p in [Path(__file__).resolve().parents[3] / 'data/processed/towns.csv', Path(__file__).resolve().parents[2] / 'data/processed/towns.csv'] if p.exists()), Path('data/processed/towns.csv'))


class Town(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    town_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    state: str = Field(pattern='^TX$')
    region: str
    census_place_fips: str = Field(pattern=r'^48\d{5}$')
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    zhvi_all: float | None = Field(default=None, gt=0)
    zhvi_single_family: float | None = Field(default=None, gt=0)
    zhvi_condo_coop: float | None = Field(default=None, gt=0)
    zillow_as_of: date | None = None

    @model_validator(mode='after')
    def dated_values(self):
        if any(v is not None for v in [self.zhvi_all, self.zhvi_single_family, self.zhvi_condo_coop]):
            if self.zillow_as_of is None or self.zillow_as_of > date.today():
                raise ValueError('Observed prices require a nonfuture date')
        return self


def load_towns(path: Path = DATA_PATH, region: str | None = None) -> list[Town]:
    with path.open(encoding='utf-8-sig', newline='') as handle:
        towns = [Town.model_validate({k: v if v != '' else None for k, v in row.items()}) for row in csv.DictReader(handle)]
    if len(towns) != 15:
        raise ValueError('Expected 15 towns')
    for field in ['town_id', 'census_place_fips', 'name']:
        if len({getattr(t, field) for t in towns}) != len(towns):
            raise ValueError(f'Duplicate {field}')
    if region:
        return [t for t in towns if t.region.lower() == region.lower()]
    return towns


def staleness_warnings(towns: list[Town], max_age_days: int = 90) -> list[str]:
    today = date.today()
    stale_dates = sorted(
        {
            str(t.zillow_as_of)
            for t in towns
            if t.zillow_as_of is not None and (today - t.zillow_as_of).days > max_age_days
        }
    )
    if not stale_dates:
        return []
    return [f'Market observation dates ({", ".join(stale_dates)}) are older than {max_age_days} days.']


def match_towns_detailed(
    profile: BuyerProfile,
    region: str | None = None,
) -> tuple[list[TownMatch], list[str], list[ExcludedTown]]:
    notes = ['Austin-region market context only. Typical values do not establish listing availability or verify bedrooms, bathrooms, or amenities.']
    if not profile.budget_max or profile.budget_max <= 0:
        return [], notes + ['A positive budget ceiling is needed for price screening.'], []
    if profile.commute or profile.must_haves or profile.deal_breakers:
        return [], notes + ['Required commute, amenities, or exclusions cannot be verified with this town dataset. Confirm them before recommending areas.'], []
    kind = (profile.property_type or '').lower().replace(' ', '-')
    field = {'': 'zhvi_all', 'single-family': 'zhvi_single_family', 'condo': 'zhvi_condo_coop', 'condo-coop': 'zhvi_condo_coop', 'co-op': 'zhvi_condo_coop'}.get(kind)
    if field is None:
        return [], notes + [f'No comparable price series for property type: {profile.property_type}.'], []

    series_label = field.removeprefix('zhvi_').replace('_', ' ')
    towns = load_towns(region=region)
    notes.extend(staleness_warnings(towns))

    candidates = []
    excluded: list[ExcludedTown] = []
    for town in towns:
        value = getattr(town, field)
        if value is None:
            excluded.append(
                ExcludedTown(
                    name=town.name,
                    region=town.region,
                    reason=f'Missing {series_label} price series in dataset.',
                    zillow_as_of=str(town.zillow_as_of) if town.zillow_as_of else None,
                )
            )
            continue
        if value > profile.budget_max:
            excluded.append(
                ExcludedTown(
                    name=town.name,
                    region=town.region,
                    reason=f'Typical {series_label} value (${value:,.0f}) exceeds ${profile.budget_max:,.0f} ceiling.',
                    observed_value=value,
                    zillow_as_of=str(town.zillow_as_of) if town.zillow_as_of else None,
                )
            )
            continue
        candidates.append((value, TownMatch(name=town.name, region=town.region, score=round(100 * (1 - value / profile.budget_max)), facts=[f'Zillow {series_label} typical value: ${value:,.0f}', f'Observation date: {town.zillow_as_of}', f'Census place: {town.census_place_fips}'], explanation='Typical value is within the stated ceiling. Ranked by budget headroom, not overall buyer fit; listing-level requirements remain unverified.')))

    candidates.sort(key=lambda item: (item[0], item[1].name))
    if not candidates:
        notes.append('No covered town has a comparable typical value within this ceiling. This does not mean there are no affordable listings.')
    notes.append('Missing price coverage is excluded; Bee Cave has no observed prices in this dataset.')
    return [item[1] for item in candidates[:3]], notes, excluded


def match_towns(profile: BuyerProfile) -> tuple[list[TownMatch], list[str]]:
    matches, notes, _ = match_towns_detailed(profile)
    return matches, notes
