"""Audit uploaded Zillow files without modifying them; no third-party dependencies."""
import csv
import hashlib
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CITIES = 'Austin,Round Rock,Cedar Park,Pflugerville,Leander,Georgetown,Hutto,Taylor,Liberty Hill,Lakeway,Bee Cave,Kyle,Buda,San Marcos,Bastrop'.split(',')


def audit(path):
    with path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        headers = reader.fieldnames or []
        dates = sorted(h for h in headers if re.fullmatch(r'\d{4}-\d{2}-\d{2}', h))
        latest = dates[-1] if dates else None
        selected, errors, count = {}, [], 0
        for row in reader:
            count += 1
            if row.get('RegionType') != 'city' or row.get('StateName', row.get('State')) != 'TX' or row.get('RegionName') not in CITIES:
                continue
            name = row['RegionName']
            if name in selected:
                errors.append(f'Duplicate city: {name}')
            raw = row.get(latest, '') if latest else ''
            value = None
            if raw:
                try:
                    value = float(raw)
                    if not math.isfinite(value) or value <= 0:
                        raise ValueError()
                except ValueError:
                    errors.append(f'Invalid latest value: {name}')
                    value = None
            selected[name] = {'region_id': row.get('RegionID'), 'value': value}
    return {'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'rows': count,
            'latest_period': latest, 'cities': selected, 'missing_cities': sorted(set(CITIES) - selected.keys()),
            'missing_latest_values': sorted(n for n, r in selected.items() if r['value'] is None), 'errors': errors}


def main():
    reports = [audit(path) for path in sorted((ROOT / 'data').glob('*.csv'))]
    report = {'ready_for_full_guide': False, 'files': reports,
              'blockers': ['City condo/co-op ZHVI not uploaded', '2024 ACS commute data not uploaded',
                           '2024 Gazetteer identifiers and coordinates not uploaded',
                           'Source download dates and exact URLs not recorded'],
              'notes': ['Metro files and ZIP forecasts are excluded from city-level matching.',
                        'Latest-column blanks remain null; older values are not substituted.',
                        'Raw uploads are unchanged. This report does not enable real-data matching.']}
    output = ROOT / 'data/processed'
    output.mkdir(exist_ok=True)
    (output / 'validation_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
