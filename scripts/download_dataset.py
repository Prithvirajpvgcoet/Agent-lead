"""Download official source files, preserving existing files and recording hashes.

Run from any directory: python scripts/download_dataset.py
Requires internet access, but no third-party packages.
"""
import csv
import hashlib
import io
import json
import argparse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'data'
ZILLOW = 'https://files.zillowstatic.com/research/public_csvs/zhvi/'
SOURCES = {
    'zillow/zhvi_city_all_homes.csv': ZILLOW + 'City_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv',
    'zillow/zhvi_city_single_family.csv': ZILLOW + 'City_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv',
    'zillow/zhvi_city_condo.csv': ZILLOW + 'City_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv',
    'gazetteer/2024_gaz_place_48.txt': 'https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_gaz_place_48.txt',
    'census/texas_places_commute.json': 'https://api.census.gov/data/2024/acs/acs5/subject?get=NAME,S0801_C01_009E,S0801_C01_009M,S0801_C01_046E,S0801_C01_046M&for=place:*&in=state:48',
}


def validate(relative, content):
    text = content.decode('utf-8-sig')
    if relative.endswith('.json'):
        try:
            rows = json.loads(text)
        except json.JSONDecodeError as exc:
            kind = 'empty' if not text.strip() else 'HTML' if text.lstrip().startswith('<') else 'non-JSON'
            raise ValueError(f'Census returned an {kind} response. Commute data is optional; use --skip-census to continue. No valid source was saved.') from exc
        if not isinstance(rows, list) or len(rows) < 2 or 'place' not in rows[0]:
            raise ValueError('Unexpected Census API response')
    else:
        delimiter = '\t' if relative.endswith('.txt') else ','
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        headers = {h.strip() for h in reader.fieldnames or []}
        required = {'GEOID', 'NAME', 'INTPTLAT', 'INTPTLONG'} if delimiter == '\t' else {'RegionID', 'RegionName', 'RegionType'}
        if not required <= headers or next(reader, None) is None:
            raise ValueError('Unexpected source format or empty download')


def download(item):
    relative, url = item
    target = ROOT / 'raw' / relative
    metadata = target.with_suffix(target.suffix + '.source.json')
    record = {'file': relative, 'url': url}
    try:
        if target.exists():
            content = target.read_bytes()
            validate(relative, content)
            record.update(status='existing', sha256=hashlib.sha256(content).hexdigest(), provenance_record=metadata.exists())
            return record
        request = urllib.request.Request(url, headers={'User-Agent': 'AgentLeadCopilot-data-import/1.0'})
        with urllib.request.urlopen(request, timeout=45) as response:
            record['http_status'] = response.status
            record['content_type'] = response.headers.get('Content-Type')
            content = response.read()
        validate(relative, content)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + '.partial')
        temporary.write_bytes(content)
        temporary.replace(target)
        record.update(status='downloaded', downloaded_at=datetime.now(timezone.utc).isoformat(), sha256=hashlib.sha256(content).hexdigest())
        metadata.write_text(json.dumps(record, indent=2), encoding='utf-8')
    except Exception as exc:
        record.update(status='failed', error=str(exc))
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--skip-census', action='store_true', help='Download only the sources needed for the simplified dataset')
    args = parser.parse_args()
    selected = {k: v for k, v in SOURCES.items() if not (args.skip_census and k.startswith('census/'))}
    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = [pool.submit(download, item) for item in selected.items()]
        for future in as_completed(pending):
            result = future.result()
            results.append(result)
            print(f"{result['status']}: {result['file']}" + (f" - {result['error']}" if result.get('error') else ''), flush=True)
    output = ROOT / 'processed'
    output.mkdir(parents=True, exist_ok=True)
    (output / 'download_report.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print('Source download only. Final joining and validation are still required before activation.')
    return 1 if any(r['status'] == 'failed' for r in results) else 0


if __name__ == '__main__':
    raise SystemExit(main())
