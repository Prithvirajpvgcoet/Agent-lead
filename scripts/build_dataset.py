"""Build the simplified 15-city dataset from downloaded sources (ACS deferred)."""
import csv
import hashlib
import json
import math
import re
from pathlib import Path
from validate_dataset import CITIES

ROOT = Path(__file__).resolve().parents[1] / 'data'
FIELDS = 'town_id,name,state,region,census_place_fips,latitude,longitude,zhvi_all,zhvi_single_family,zhvi_condo_coop,property_types,mean_commute_minutes,mean_commute_moe,public_transit_pct,public_transit_moe,tags,zillow_as_of,acs_vintage,gazetteer_vintage'.split(',')


def number(value, low, high):
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError(f'Invalid numeric value: {value}')
    return result


def main():
    rows = {n: dict.fromkeys(FIELDS, '') for n in CITIES}
    provenance = []
    def source(relative):
        path = ROOT / 'raw' / relative
        metadata = json.loads(path.with_suffix(path.suffix + '.source.json').read_text(encoding='utf-8'))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if metadata.get('sha256') != digest or not metadata.get('url') or not metadata.get('downloaded_at'):
            raise ValueError(f'Unverified provenance: {relative}')
        provenance.append(metadata)
        return path

    for name, row in rows.items():
        row.update(town_id=name.lower().replace(' ', '-') + '-tx', name=name, state='TX', region='Austin-Round Rock-San Marcos')
    path = source('gazetteer/2024_gaz_place_48.txt')
    seen = set()
    with path.open(encoding='utf-8-sig', newline='') as handle:
        for raw in csv.DictReader(handle, delimiter='\t'):
            item = {k.strip(): v.strip() for k, v in raw.items()}
            name = re.sub(r' (city|town|village)$', '', item['NAME'])
            if item['USPS'] != 'TX' or name not in rows:
                continue
            if name in seen or not re.fullmatch(r'48\d{5}', item['GEOID']):
                raise ValueError(f'Ambiguous or invalid place: {name}')
            seen.add(name)
            rows[name].update(census_place_fips=item['GEOID'], latitude=number(item['INTPTLAT'], -90, 90), longitude=number(item['INTPTLONG'], -180, 180), gazetteer_vintage='2024')
    if seen != set(CITIES):
        raise ValueError(f'Missing Gazetteer places: {set(CITIES) - seen}')
    if len({r['census_place_fips'] for r in rows.values()}) != 15:
        raise ValueError('Duplicate FIPS')

    period = None
    for file, field in [('all_homes', 'zhvi_all'), ('single_family', 'zhvi_single_family'), ('condo', 'zhvi_condo_coop')]:
        seen = set()
        with source(f'zillow/zhvi_city_{file}.csv').open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle)
            dates = sorted(h for h in reader.fieldnames if re.fullmatch(r'\d{4}-\d{2}-\d{2}', h))
            latest = dates[-1]
            if period and period != latest:
                raise ValueError('Zillow observation periods differ; alignment required')
            period = latest
            for item in reader:
                name = item['RegionName']
                if item.get('RegionType') != 'city' or item.get('StateName', item.get('State')) != 'TX' or name not in rows:
                    continue
                if name in seen:
                    raise ValueError(f'Duplicate Zillow city: {name}')
                seen.add(name)
                if item[latest]:
                    rows[name][field] = number(item[latest], 0.01, float('inf'))
                    rows[name]['zillow_as_of'] = latest
    for row in rows.values():
        row['property_types'] = '|'.join(label for field, label in [('zhvi_single_family', 'single-family'), ('zhvi_condo_coop', 'condo-coop')] if row[field] != '')
    output = ROOT / 'processed'
    output.mkdir(exist_ok=True)
    with (output / 'towns.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows.values())
    report = {'simplified_dataset_valid': True, 'full_dataset_complete': False, 'rows': len(rows), 'zillow_as_of': period, 'deferred': ['ACS commute and transit'], 'missing_values': {f: [n for n, r in rows.items() if r[f] == ''] for f in ['zhvi_all', 'zhvi_single_family', 'zhvi_condo_coop']}, 'sources': provenance, 'runtime_enabled': False}
    (output / 'towns_validation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'sources'}, indent=2))


if __name__ == '__main__':
    main()
