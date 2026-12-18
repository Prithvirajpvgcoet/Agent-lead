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

# Phase 2 Real-World Town Data Extraction Guide

Status: Updated December 16, 2026 after auditing the uploaded files. Partial source data is available; the final town dataset is not ready. The requirements and sequence below supersede the earlier deferred status.

## Automated source download

Manual collection is no longer the preferred workflow. From the repository root run:

```powershell
python scripts/download_dataset.py
```

This downloads the three Zillow city series, Texas Gazetteer and ACS response into `data/raw`, checks source structure, preserves existing files, and writes URL/timestamp/hash sidecars plus `data/processed/download_report.json`. Fresh Zillow copies establish traceable provenance without changing the original uploads. Download success is not final dataset readiness: filtering, joining, observation-date alignment and final validation still follow.

Session result: all five local requests failed with connection-refused errors (WinError 10061). No new raw files were downloaded. Run the command in a terminal with internet access; the script needs no extra Python packages. The API is attempted without a key; if Census requires authentication, that requirement must be resolved before ACS retrieval can succeed.

## What is already uploaded

| Uploaded source | Audit result | Action |
|---|---|---|
| `City_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv` | All-homes city series; 14/15 target Texas cities; latest column 2026-10-31 | Keep and filter; do not download again |
| `City_zhvi_uc_sfr_tier_0.33_0.67_sm_sa_month.csv` | Single-family city series; 14/15 target Texas cities; latest column 2026-10-31 | Keep and filter; do not download again |
| Two `Metro_zhvi_...` files | Metro geography, not individual cities | Preserve originals; exclude from town import |
| `Zip_zhvf_growth_...` file | ZIP-level growth forecast, not observed city home value | Preserve original; exclude from town import |

Both city files have positive latest values for the 14 covered cities and no duplicate target cities. Bee Cave is absent from both. Keep Bee Cave in the master table with null home values; do not substitute Austin or a metro value. These checks validate file contents, not download provenance.

## Additional dataset requirements

| Priority | Required input | Expected destination | Why it is needed |
|---|---|---|---|
| Required | 2024 Census Places Gazetteer containing the 15 Texas places | `data/raw/gazetteer/` | Stable Census place FIPS and representative coordinates; resolve missing or ambiguous place matches explicitly |
| Required | Source metadata for every file actually used | `data/README.md` | Exact download URL, original filename, download date if known, metric, geography, vintage, transformations and coverage gaps |
| Required | Master list and joined UTF-8 output | `data/raw/austin-cities.txt` and `data/processed/towns.csv` | Exactly 15 unique city records with stable IDs and explicit nulls |
| Optional for the simpler first release | City-level condo/co-op ZHVI | `data/raw/zillow/zhvi_city_condo.csv` | Enables condo metric coverage; all-homes is not a substitute |
| Optional for the simpler first release | 2024 ACS 5-Year S0801 commute and transit estimates plus margins of error | `data/raw/census/texas_places_commute.csv` | Descriptive resident commute/transit context only; cannot verify a buyer's commute route |

The original full-guide dataset includes all five sources. To reduce complexity, the first release may use the two uploaded city series plus Gazetteer, while leaving condo and ACS columns null. Do not require extra downloads for unused features. Keep the output schema below unchanged so optional sources can be added later.

Unknown download dates must be recorded as unknown, not replaced by the audit date or file modification time. If an exact source cannot be recovered, mark provenance unverified; obtain a traceable replacement before activating that source in real-data matching.

No listing feed, forecasts, demographics, school ratings, safety scores, or route service is required for this first release. Property bedrooms, bathrooms, garage, yard and live availability cannot be established from these town datasets. Do not invent them.

## Revised execution plan

1. Preserve the five uploaded originals. Copy the two city sources to the canonical paths in Step 3; do not alter or delete the originals. Save the 15-city list from Step 2.
2. Filter the two city sources by Texas and the target cities, retaining their RegionIDs and the latest observation column. Use 2026-10-31 for this audited bundle. Retain Bee Cave as a missing-coverage row in the master, not a fabricated observation.
3. Obtain and normalize the 2024 Places Gazetteer (Steps 8?9). Confirm unique place matches, seven-character FIPS identifiers stored as text, and valid coordinates for every master row.
4. Record source provenance and join the required sources. Leave `zhvi_condo_coop`, all four ACS metric columns, and `acs_vintage` empty when those optional sources are not used. Set `gazetteer_vintage` from the actual Gazetteer source. Populate `zillow_as_of` only where a Zillow observation exists.
5. Export the fixed schema in Step 13. `property_types` describes metric coverage only: populate `single-family` where that series has a value; do not infer condo coverage from all-homes. Keep `tags` empty.
6. Implement a final-table validator and typed loader, then test duplicate IDs, ambiguous joins, missing coverage, malformed numerics and dates, unsupported constraints and no-match behavior. The existing `python scripts/validate_dataset.py` audits the current upload bundle only; its full-guide readiness flag does not certify the simplified release or validate future imports.
7. Enable real-data candidates only after the revised acceptance checklist at the end passes. Show the metric date and limitations. An absent Bee Cave value means it cannot be ranked on price, not that no homes exist there.
8. Add condo and ACS sources later only when their UI features are implemented. When adding a different Zillow observation period, align the compared series or extend the schema to retain per-metric dates; never label mixed dates as a single observation date.

Matching scope: compare known typical values as area-level research signals, not listing affordability guarantees. Return no verified candidates when required criteria cannot be checked, with a clear reason. ACS averages cannot satisfy destination-specific commute constraints. Do not claim property-level requirements are verified from town metrics.

The detailed steps below remain the reference for preparing each source. Steps 5?7 and the condo portions of Steps 3?4 and 11 are optional for the simplified release.

## Objective

Produce a traceable real-world dataset for 15 places in the Austin–Round Rock–San Marcos region. The finished file will be:

```text
data/processed/towns.csv
```

The initial dataset combines:

- Zillow city-level home-value data.
- Optional U.S. Census commute and transportation context (deferred in the simplified release).
- U.S. Census identifiers and representative coordinates.

Do not add demographic matching, subjective safety scores, `family-friendly` labels, invented school-quality ratings, or claims about current listing availability.

## Step 1 — Create the directory structure

From the repository root, run:

```powershell
New-Item -ItemType Directory -Force `
  data\raw\zillow, `
  data\raw\census, `
  data\raw\gazetteer, `
  data\processed
```

The expected structure is:

```text
data/
├── raw/
│   ├── zillow/
│   ├── census/
│   └── gazetteer/
├── processed/
└── DATA_EXTRACTION_GUIDE.md
```

Treat files under `data/raw` as immutable source downloads. Clean copies or use Excel Power Query for transformations.

## Step 2 — Save the city list

Create `data/raw/austin-cities.txt` with exactly these names:

```text
Austin
Round Rock
Cedar Park
Pflugerville
Leander
Georgetown
Hutto
Taylor
Liberty Hill
Lakeway
Bee Cave
Kyle
Buda
San Marcos
Bastrop
```

Use this region label in the processed data:

```text
Austin-Round Rock-San Marcos
```

## Step 3 — Download Zillow ZHVI data

Open:

```text
https://www.zillow.com/research/data/
```

Under **Home Values**, select:

- Data type: ZHVI.
- Geography: City.
- Tier: Mid-tier.
- Adjustment: Smoothed, seasonally adjusted.
- Home type: All Homes.

Download the CSV and save it as:

```text
data/raw/zillow/zhvi_city_all_homes.csv
```

Repeat the download for **Single-Family Residence** and save it as:

```text
data/raw/zillow/zhvi_city_single_family.csv
```

Repeat the download for **Condo/Co-op** and save it as:

```text
data/raw/zillow/zhvi_city_condo.csv
```

Zillow's condo/co-op definition can include units such as apartments and townhouses. Use the output label `condo-coop`; do not claim that it describes every townhouse.

## Step 4 — Filter each Zillow file

Open `zhvi_city_all_homes.csv` in Excel or LibreOffice.

1. Enable filters on the header row.
2. Filter `StateName` to `TX`. If `StateName` is absent, use `State = TX`.
3. Filter `RegionName` to the 15 names in `austin-cities.txt`.
4. Keep `RegionID`, `RegionName`, state, `Metro`, `CountyName`, and the rightmost/latest date column.
5. Rename the latest value column to `zhvi_all`.
6. Add `zillow_as_of` containing the date from that latest column header.
7. Save the filtered result as `data/processed/zillow_all_filtered.csv`.

Repeat those actions for the other two files:

```text
data/processed/zillow_single_family_filtered.csv
data/processed/zillow_condo_filtered.csv
```

Rename their latest value columns to:

```text
zhvi_single_family
zhvi_condo_coop
```

If a city is missing, leave its Zillow fields null and record the missing coverage. Never invent or interpolate a value during this initial import.

## Step 5 — Request a Census API key

Use the official Census developer portal:

```text
https://www.census.gov/data/developers.html
```

After receiving a key, set it only for the current PowerShell session:

```powershell
$CensusApiKey = "YOUR_CENSUS_API_KEY"
```

Do not store this key in a CSV or commit it to the repository.

## Step 6 — Download 2024 ACS commute data

Use 2024 ACS 5-Year Subject Table S0801. The required fields are:

| Variable | Meaning |
|---|---|
| `NAME` | Census place name |
| `S0801_C01_009E` | Public-transportation share estimate |
| `S0801_C01_009M` | Public-transportation margin of error |
| `S0801_C01_046E` | Mean travel time to work in minutes |
| `S0801_C01_046M` | Commute-time margin of error |
| `state` | State FIPS code |
| `place` | Place FIPS code |

Run:

```powershell
$CensusUrl = "https://api.census.gov/data/2024/acs/acs5/subject?get=NAME,S0801_C01_009E,S0801_C01_009M,S0801_C01_046E,S0801_C01_046M&for=place:*&in=state:48&key=$CensusApiKey"

$Rows = Invoke-RestMethod -Uri $CensusUrl
$Headers = $Rows[0]

$Objects = foreach ($Row in $Rows[1..($Rows.Count - 1)]) {
    $Record = [ordered]@{}

    for ($Index = 0; $Index -lt $Headers.Count; $Index++) {
        $Record[$Headers[$Index]] = $Row[$Index]
    }

    [PSCustomObject]$Record
}

$Objects | Export-Csv `
    -Path "data\raw\census\texas_places_commute.csv" `
    -NoTypeInformation
```

Confirm the file exists:

```powershell
Test-Path data\raw\census\texas_places_commute.csv
```

Expected result: `True`.

## Step 7 — Filter and normalize ACS data

Open `data/raw/census/texas_places_commute.csv`.

1. Create a `name` column.
2. Remove the suffix ` city, Texas` from Census names.
3. Filter `name` to the 15 selected cities.
4. Rename the variables as shown below.

| Original | Processed name |
|---|---|
| `S0801_C01_009E` | `public_transit_pct` |
| `S0801_C01_009M` | `public_transit_moe` |
| `S0801_C01_046E` | `mean_commute_minutes` |
| `S0801_C01_046M` | `mean_commute_moe` |

Join `state` and `place` as text to create `census_place_fips`. Preserve leading zeros. Example:

```text
state = 48
place = 05000
census_place_fips = 4805000
```

Add:

```text
acs_vintage = 2024 ACS 5-Year
```

Save the result as:

```text
data/processed/census_commute_filtered.csv
```

`mean_commute_minutes` is the average commute reported by residents. It is not a drive time to downtown Austin or to a buyer's workplace.

## Step 8 — Download the matching Census Gazetteer

Open:

```text
https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html
```

1. Select the 2024 vintage so it matches the 2024 ACS data.
2. Find the **Places** section.
3. Download the National Places Gazetteer ZIP file.
4. Save it under `data/raw/gazetteer`.
5. Extract it into that directory.

Gazetteer files contain geographic identifiers, names, representative latitude, and representative longitude.

## Step 9 — Filter and normalize Gazetteer data

Import the extracted Places file into Excel with its detected tab or pipe delimiter.

1. Filter `USPS` to `TX`.
2. Normalize `NAME` by removing suffixes such as ` city`, ` town`, or ` village` only where appropriate.
3. Filter to the 15 selected cities.
4. Keep `USPS`, `GEOID`, `NAME`, `INTPTLAT`, and `INTPTLONG`.
5. Rename the columns as follows.

| Original | Processed name |
|---|---|
| `USPS` | `state` |
| `GEOID` | `census_place_fips` |
| `INTPTLAT` | `latitude` |
| `INTPTLONG` | `longitude` |

Save the result as:

```text
data/processed/gazetteer_filtered.csv
```

## Step 10 — Build the master table

Create a master sheet with the 15 city names and these fixed columns:

```text
town_id
name
state
region
```

Use stable IDs such as:

```text
austin-tx
round-rock-tx
cedar-park-tx
```

Set `state` to `TX` and `region` to `Austin-Round Rock-San Marcos`.

## Step 11 — Merge the processed sources

In Excel, select **Data → Get Data → From Text/CSV** and load:

```text
zillow_all_filtered.csv
zillow_single_family_filtered.csv
zillow_condo_filtered.csv
census_commute_filtered.csv
gazetteer_filtered.csv
```

For every query:

1. Trim leading and trailing spaces from names.
2. Use consistent title case for names.
3. Keep FIPS identifiers as text.
4. Convert prices, coordinates, percentages, and commute values to numeric types.

Starting from the 15-city master table, use Left Outer joins in this order:

1. Join Zillow All Homes on `name`.
2. Join Zillow Single Family on `name`.
3. Join Zillow Condo/Co-op on `name`.
4. Join ACS commute data on `name`.
5. Join Gazetteer data on `census_place_fips`.

Left joins ensure a city remains visible when a source value is missing.

## Step 12 — Derive property-type coverage carefully

Create `property_types` using these rules:

- If `zhvi_single_family` is populated, add `single-family`.
- If `zhvi_condo_coop` is populated, add `condo-coop`.
- If both exist, store `single-family|condo-coop`.

A Zillow value indicates metric coverage; it does not prove that a matching home is currently listed.

Leave `tags` empty in the first version. Do not add subjective or unsupported tags such as `safe`, `family-friendly`, `exclusive`, `quiet community`, `best schools`, or `up-and-coming`.

## Step 13 — Export the final CSV

Export these columns in this order:

```csv
town_id,name,state,region,census_place_fips,latitude,longitude,zhvi_all,zhvi_single_family,zhvi_condo_coop,property_types,mean_commute_minutes,mean_commute_moe,public_transit_pct,public_transit_moe,tags,zillow_as_of,acs_vintage,gazetteer_vintage
```

Set:

```text
gazetteer_vintage = 2024
```

Save with UTF-8 encoding as:

```text
data/processed/towns.csv
```

## Step 14 — Validate the dataset

Load the output:

```powershell
$Towns = Import-Csv data\processed\towns.csv
```

Confirm exactly 15 rows:

```powershell
$Towns.Count
```

Check duplicate IDs:

```powershell
$Towns | Group-Object town_id | Where-Object Count -gt 1
```

Check missing FIPS values:

```powershell
$Towns | Where-Object { -not $_.census_place_fips } | Select-Object name
```

Check missing coordinates:

```powershell
$Towns | Where-Object { -not $_.latitude -or -not $_.longitude } | Select-Object name
```

Check non-positive home values:

```powershell
$Towns | Where-Object {
    $_.zhvi_all -and [decimal]$_.zhvi_all -le 0
} | Select-Object name, zhvi_all
```

Check commute values outside a plausible validation range:

```powershell
$Towns | Where-Object {
    $_.mean_commute_minutes -and (
        [decimal]$_.mean_commute_minutes -lt 0 -or
        [decimal]$_.mean_commute_minutes -gt 120
    )
} | Select-Object name, mean_commute_minutes
```

Check transit percentages:

```powershell
$Towns | Where-Object {
    $_.public_transit_pct -and (
        [decimal]$_.public_transit_pct -lt 0 -or
        [decimal]$_.public_transit_pct -gt 100
    )
} | Select-Object name, public_transit_pct
```

All validation commands other than the row count should produce no output. Missing source coverage may be accepted only when it is documented and left null.

## Step 15 — Record provenance

Create `data/README.md` and record:

- The exact URL for each source.
- The date each file was downloaded.
- The original downloaded filename.
- The selected Zillow metric and geography.
- ACS vintage and table ID.
- Gazetteer vintage.
- Every transformation and derived field.
- Missing coverage or unmatched cities.

Include these definitions:

```text
ZHVI represents a typical home value. It does not establish current listing
availability or guarantee that a buyer can purchase a home at that value.

Mean commute time is the average commute reported by residents. It is not a
route time to downtown Austin or to a buyer's workplace.

Missing values remain null and are never inferred.
```

## Step 16 — Completion checklist

The simplified extraction task is complete only when:

- `towns.csv` has exactly 15 unique cities.
- Every city has a Census FIPS identifier and coordinates.
- Missing Zillow values remain null, including Bee Cave; coverage gaps are documented. At least one usable observed home-value series exists for each price-ranked candidate.
- Required source provenance is verified; vintage fields are populated for sources actually used. Optional-source fields remain null when deferred.
- Raw downloads remain unchanged.
- Source dates and transformations are documented.
- ZHVI is not described as listing availability.
- ACS commute is not described as destination-specific route time.
- No protected-class, demographic-matching, subjective safety, family-oriented, or unsupported school-quality fields are present.
- The output is UTF-8 at `data/processed/towns.csv` with the exact Step 13 columns.
- IDs and FIPS are unique and nonempty; FIPS are seven numeric characters; coordinates are finite and within latitude/longitude bounds.
- Populated numeric values are finite and within the validation ranges; malformed values are errors, not silently converted to null.
- Zillow observation dates are valid and not future forecast dates; compared metrics use the documented observation period.
- Optional condo/ACS omissions are recorded as deferred, not passed or inferred.
- The final-table validator and loader tests pass. The upload audit report alone is insufficient.

Full-guide completion additionally requires the condo and ACS inputs, their provenance and vintages, and documented nulls wherever those sources lack coverage.

After this checklist passes, implement the typed CSV loader, row validation, hard/soft matching rules, no-match behavior, and tests. Do not replace the hard-coded town list before the processed file has passed validation.
