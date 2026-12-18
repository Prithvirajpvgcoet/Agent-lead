## Real-data implementation update

Implemented the typed 15-city CSV loader and replaced fictional runtime candidates with observed Zillow values. The API validates the dataset on startup and serves the normalized records from `/api/towns`. Matching selects all-homes, single-family or condo/co-op values, excludes missing prices and values above the ceiling, and ranks research candidates by budget headroom. Required commute, amenities and exclusions that cannot be checked return no verified candidates. Bedrooms/bathrooms remain explicitly unverified listing-level details.

The dashboard displays observation dates, Census identifiers, coverage notes and all three candidates. Removed inactive Analytics and Settings navigation. Existing saved analyses are retained; re-analysis is needed to replace historical fictional outputs. No new framework or migration was added.

Remaining: saved-detail/edit/stage workflows, live provider verification and browser verification. Drafting is still template-based. Real-data matching is now enabled in source; restart/rebuild the running application to load it.

## Current build status

The four downloaded Zillow/Gazetteer sources have now been verified against their source-record SHA256 hashes. `data/processed/towns.csv` contains 15 cities with unique Census identifiers and coordinates. All three Zillow series share observation date 2026-11-30. Bee Cave lacks all price series; condo values are also absent for Hutto, Taylor, Liberty Hill, Kyle, Buda and Bastrop. Missing values remain blank.

The simplified dataset is built; ACS commute/transit remains deferred because the download returned a non-JSON response. Its exact remote cause is unconfirmed. Runtime matching has not yet been switched to this file. `data/processed/towns_validation.json` records coverage and provenance and supersedes the older upload-only report for this build.

To repeat the simplified workflow:

```powershell
python scripts/download_dataset.py --skip-census
python scripts/build_dataset.py
```

The downloader now prints results as each source completes and reports empty/HTML/non-JSON Census responses clearly. Existing valid downloads are reused.

---

# Upload audit — December 16, 2026

The upload is usable as partial source material, but does not pass the full extraction guide.

Both city ZHVI files contain 14 of the 15 requested Texas cities, with positive latest values dated 2026-10-31 and no duplicate target cities. Bee Cave is absent from both files and must remain null. The all-homes file is not a condo-only series.

Missing: city condo/co-op series, 2024 ACS commute estimates and margins of error, 2024 Gazetteer FIPS and coordinates, and exact source URLs/download dates. Download provenance cannot be established from filenames alone.

The two metro files and ZIP growth forecast are excluded from city matching. The forecast's 2027 date is a forecast horizon, not an observed home value. Uploads are preserved unchanged.

Run `python scripts/validate_dataset.py` from the repository root to regenerate `processed/validation_report.json`, including file hashes and per-city values. The report audits the current upload bundle; it is not a general completion validator for future Census/Gazetteer imports.

Real-data matching is not enabled. The fictional demo remains active while missing sources are resolved. Demo candidates now require a budget ceiling, exclude values above that ceiling, reject known deal breakers, and return no candidates when property type or commute cannot be verified. School ratings have been removed.

ZHVI represents typical home value, not current listing availability or a purchase guarantee. Resident mean commute does not establish a route time to a buyer's workplace. Missing values remain null.
