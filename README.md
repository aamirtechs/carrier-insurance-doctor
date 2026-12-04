# carrier-insurance-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/carrier-insurance-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/carrier-insurance-doctor/issues)

A zero-dependency Python CLI that audits a carrier insurance
certificates CSV export against the FMCSA minimums and the
broker vetting standards: liability below the 750,000
dollar federal minimum for for-hire property carriers over
10,001 lbs, 1,000,000 dollars for hazmat and 5,000,000
dollars for the highest hazmat tier, cargo below the broker
standard of 100,000 dollars per load, policies already
expired, policies expiring soon, carriers with liability
cover but no cargo certificate at all, duplicate
certificates for the same carrier and coverage, cancelled
or pending certificates, and bad data such as malformed
rows, invalid dates, and invalid or missing coverage
limits. It also prints a per-carrier coverage table with a
verdict per carrier, so a broker or fleet manager can see
at a glance which carriers are safe to tender a load to
and which ones need a new certificate before the truck
rolls.

Every broker checks insurance before tendering a load, and
tendering to an uninsured carrier is the core of
negligent-selection exposure. FMCSA SAFER shows one
carrier's filings at a time, and vetting services check
one carrier at a time inside paid tools, but no free
offline CLI audits a whole carrier insurance list CSV
against the minimums table. This tool does that audit
offline, from the export alone.

## Install

Requires Python 3.9 or newer. No dependencies beyond the
standard library.

```bash
pip install carrier-insurance-doctor
```

Or run it straight from the source checkout:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30
```

## Input format

A CSV export with a header row, one row per certificate.
Columns used: `certificate_id` (or `certificate`,
`cert_id`, `id`), `carrier` (or `carrier_name`), `mc_number`
(or `mc`, `mc_no`, `mc_num`), `policy_type` (or
`coverage_type`, `type`, `policy`), `coverage_limit` (or
`limit`, `coverage`, `coverage_amount`), `effective_date`
(or `start_date`, `policy_start`, `effective`,
`effective_from`), `expiry_date` (or `end_date`,
`policy_end`, `expiry`, `expiration_date`), `insurer` (or
`insurance_company`, `company`, `underwriter`),
`certificate_status` (or `status`), `operation_type` (or
`operation`, `op_type`), `hazmat`, and `certificate_file`
(or `file`, `certificate_reference`, `file_reference`).
Extra columns are ignored, so a full export works as-is.
A UTF-8 BOM header is handled. Only `certificate_id` is
required; the other columns are optional, and the checks
that need a missing column are skipped.

Dates accept ISO 8601 with or without a timezone
(`2026-11-20`, `2026-11-20 08:15`,
`2026-11-20T08:15:00Z`), plus day/month/year and
month/day/year forms. A date with no timezone is read as
UTC. Coverage limits accept a plain number, with an
optional dollar sign and thousands commas
(`$1,000,000.00`).

```csv
certificate_id,carrier,mc_number,policy_type,coverage_limit,effective_date,expiry_date,insurer,certificate_status,operation_type,certificate_file
C-101,Blue Ridge Freight,MC-123456,liability,1000000,2026-01-01,2027-06-30,Great West Casualty,active,general,cert-101.pdf
C-102,Blue Ridge Freight,MC-123456,cargo,100000,2026-01-01,2027-06-30,Great West Casualty,active,general,cert-102.pdf
C-103,Lone Star Logistics,MC-234567,liability,500000,2026-02-01,2027-03-31,Progressive Commercial,active,general,cert-103.pdf
C-105,Gulf Coast Carriers,MC-345678,liability,1000000,2026-03-01,2026-12-20,Travelers,active,hazmat,cert-105.pdf
C-112,Summit Line Freight,MC-789012,liability,750000,2026-07-01,2027-08-31,Liberty Mutual,active,hazmat-high,cert-112.pdf
```

The operation type sets the FMCSA liability floor: general
750,000 dollars, hazmat 1,000,000 dollars, hazmat-high
5,000,000 dollars. When the `operation_type` column is
absent, the `hazmat` column is read instead (`yes` means
hazmat, `high` means hazmat-high). `--min-liability` raises
the floor above the FMCSA minimum, for example to the
1,000,000 dollar broker standard; it never lowers the floor
below the FMCSA tier for the operation type. `--hazmat`
applies the hazmat floor of 1,000,000 dollars to every
certificate (the hazmat-high tier of 5,000,000 dollars
still applies where the row says so). `--min-cargo` sets
the cargo floor (default 100,000 dollars, the broker
standard per load).

An empty `coverage_limit` means no limit was recorded, and
the certificate cannot be checked against a floor. An
empty `certificate_file` means the certificate cannot be
pulled for a broker packet. A certificate whose expiry date
is before the `--as-of` date is expired; one expiring
within `--expiry-days` (default 30) is expiring soon. A
certificate expiring exactly on the as-of date is not
expired yet, and counts as expiring in 0 days.

## What it checks

Errors, the ones that mean a carrier is uninsured,
underinsured, or badly recorded:

* `liability-below-minimum`: the liability limit is below
  the floor for the operation type (general 750,000,
  hazmat 1,000,000, hazmat-high 5,000,000), or below
  `--min-liability` when that is higher. A limit exactly
  at the floor passes.
* `cargo-below-minimum`: the cargo limit is below
  `--min-cargo` (default 100,000). A limit exactly at the
  floor passes.
* `certificate-expired`: the policy expired before the
  as-of date, or the certificate status is `expired` while
  the expiry date is still in the future. A policy
  expiring exactly on the as-of date is not expired.
* `missing-cargo`: a carrier has at least one liability
  certificate and no cargo certificate at all, so loads
  are uninsured for cargo. One finding per carrier,
  attached to its first liability certificate.
* `duplicate-certificate`: the same carrier, policy type,
  insurer, and expiry date as an earlier certificate, so
  the same certificate is listed twice. Matching is
  case-insensitive on carrier and insurer.
* `duplicate-certificate-id`: the same certificate id
  twice in the export, so the same certificate is listed
  twice.
* `certificate-cancelled`: the certificate status is
  `cancelled`, so the carrier has no cover on this policy.
* `invalid-policy-dates`: the effective date is after the
  expiry date, so the policy dates are impossible.
* `malformed-row`: a row with the wrong number of fields.
  The row is skipped and reported, never a crash.
* `invalid-date`: a date that matches no known format, or
  an empty effective or expiry date. The row is still
  audited on the fields that did parse.
* `invalid-coverage`: a coverage limit that is not a valid
  non-negative amount. It is left out of the coverage
  checks.
* `missing-coverage`: a coverage limit left empty, so the
  certificate cannot be checked against a floor.
* `missing-carrier`: a carrier left empty, so the
  certificate cannot be tied to a carrier.
* `missing-mc`: an MC number left empty, so the carrier
  cannot be checked on FMCSA SAFER.
* `missing-policy-type`: a policy type left empty, so the
  certificate cannot be checked against a floor.
* `unknown-policy-type`: a policy type that is not
  liability or cargo, so the certificate cannot be checked
  against a floor.
* `missing-insurer`: an insurer left empty, so the
  certificate cannot be verified with the carrier.

Warnings, patterns worth chasing before they become
errors:

* `expiring-soon`: the policy expires within
  `--expiry-days` (default 30) of the as-of date. A policy
  expiring exactly 30 days out counts; 31 days does not.
* `policy-not-effective`: the policy does not start until
  after the as-of date, so it covers no load yet. Not
  reported when the policy dates are already impossible.
* `certificate-pending`: the certificate status is
  `pending`, so the cover is not confirmed yet.
* `unknown-certificate-status`: a certificate status that
  is not active, expired, cancelled, or pending.
* `unknown-operation-type`: an operation type that is not
  general, hazmat, or hazmat-high, so the certificate was
  checked at the general floor.
* `missing-certificate-file`: a certificate file reference
  left empty, so the certificate cannot be pulled for a
  broker packet.

The summary reports the counts of expired, expiring soon,
below minimum, missing cargo, duplicate certificates, and
cancelled certificates. The per-carrier table shows the
highest liability and cargo limits on file, the earliest
expiry date, and a verdict: HOLD when the carrier has any
error, CAUTION when it has warnings only, and PASS when it
has no findings. A carrier with no limit on file shows `-`
for that column.

## Usage

The sample run below is pinned to `--as-of 2026-11-30`,
because the sample dates are written against that date.
The pinned date is stated here so the run is
reproducible; without `--as-of`, the expiry checks compare
against the current time.

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30
```

Captured output:

```
ERROR [invalid-coverage] C-121: coverage limit 'abc' is not a valid non-negative amount, so it was left out of the coverage checks
ERROR [missing-coverage] C-122: coverage limit is empty, so the certificate cannot be checked against a coverage floor
ERROR [invalid-date] C-123: expiry date 'not-a-date' is not a readable date
ERROR [invalid-date] C-124: expiry date is empty, so the certificate cannot be checked for expiry
ERROR [invalid-policy-dates] C-125: effective date 2027-06-01 is after expiry date 2027-01-01, so the policy dates are impossible
ERROR [missing-carrier] C-126: carrier is empty, so the certificate cannot be tied to a carrier
ERROR [missing-mc] C-127: MC number is empty, so the carrier cannot be checked on FMCSA SAFER
ERROR [unknown-policy-type] C-128: policy type 'umbrella' is not liability or cargo, so the certificate cannot be checked against a coverage floor
ERROR [duplicate-certificate-id] C-101: certificate id appears more than once in the export, so the same certificate is listed twice
ERROR [malformed-row] row 31: row has 12 fields but the header has 11, so the row was skipped
ERROR [missing-insurer] C-131: insurer is empty, so the certificate cannot be verified with the carrier
ERROR [liability-below-minimum] C-103: liability limit $500,000.00 is below the $750,000.00 floor for a general carrier, so the carrier is underinsured
ERROR [cargo-below-minimum] C-104: cargo limit $50,000.00 is below the broker standard of $100,000.00 per load, so a claim above the limit is uncovered
WARNING [expiring-soon] C-105: policy expires on 2026-12-20, in 20 days, so a renewal certificate is needed before tendering loads
WARNING [expiring-soon] C-106: policy expires on 2026-12-20, in 20 days, so a renewal certificate is needed before tendering loads
ERROR [certificate-expired] C-107: policy expired on 2026-11-15, so the carrier has no cover on this policy
ERROR [certificate-expired] C-108: policy expired on 2026-11-15, so the carrier has no cover on this policy
ERROR [liability-below-minimum] C-112: liability limit $750,000.00 is below the $5,000,000.00 floor for a hazmat-high carrier, so the carrier is underinsured
ERROR [certificate-expired] C-114: certificate status is expired, so the carrier has no cover on this policy
WARNING [policy-not-effective] C-116: policy does not start until 2027-01-15, so it covers no load yet
WARNING [missing-certificate-file] C-132: certificate file reference is empty, so the certificate cannot be pulled for a broker packet
WARNING [missing-certificate-file] C-133: certificate file reference is empty, so the certificate cannot be pulled for a broker packet
WARNING [certificate-pending] C-134: certificate status is pending, so the cover is not confirmed yet
WARNING [expiring-soon] C-136: policy expires on 2026-12-30, in 30 days, so a renewal certificate is needed before tendering loads
WARNING [expiring-soon] C-138: policy expires on 2026-11-30, in 0 days, so a renewal certificate is needed before tendering loads
ERROR [certificate-cancelled] C-140: certificate status is cancelled, so the carrier has no cover on this policy
ERROR [duplicate-certificate] C-118: same carrier, policy type, insurer, and expiry date as certificate C-101, so the same certificate is listed twice
ERROR [missing-cargo] C-109: carrier Desert Haul LLC has liability cover but no cargo certificate, so loads are uninsured for cargo
ERROR [missing-cargo] C-126: carrier (no carrier) has liability cover but no cargo certificate, so loads are uninsured for cargo
ERROR [missing-cargo] C-127: carrier No MC Carrier has liability cover but no cargo certificate, so loads are uninsured for cargo
ERROR [missing-cargo] C-101: carrier Duplicate ID Carrier has liability cover but no cargo certificate, so loads are uninsured for cargo
ERROR [missing-cargo] C-131: carrier No Insurer Carrier has liability cover but no cargo certificate, so loads are uninsured for cargo

Certificates: 40, findings: 32, errors: 24, warnings: 8
Expired: 3, expiring soon: 4, below minimum: 3, missing cargo: 5, duplicate certificates: 1, cancelled: 1

Per-carrier coverage:
carrier                  mc              liability          cargo earliest exp verdict 
(no carrier)             MC-222222   $1,000,000.00              -   2027-09-30 HOLD    
As Of Carrier            MC-999999   $1,000,000.00    $100,000.00   2026-11-30 CAUTION 
Bad Data Carrier         MC-111111   $1,000,000.00              -   2027-01-01 HOLD    
Blue Ridge Freight       MC-123456   $1,000,000.00    $100,000.00   2027-06-30 HOLD    
Boundary Carrier         MC-888888   $1,000,000.00    $100,000.00   2026-12-30 CAUTION 
Cancelled Carrier        MC-101010   $1,000,000.00    $100,000.00   2027-09-30 HOLD    
Coastal Freight Co       MC-901234   $1,000,000.00    $100,000.00   2027-07-31 CAUTION 
Desert Haul LLC          MC-567890     $750,000.00              -   2027-12-31 HOLD    
Duplicate ID Carrier     MC-444444   $1,000,000.00              -   2027-09-30 HOLD    
Gulf Coast Carriers      MC-345678   $1,000,000.00    $100,000.00   2026-12-20 CAUTION 
Heartland Transport      MC-012345     $750,000.00    $100,000.00   2027-09-30 PASS    
Lone Star Logistics      MC-234567     $500,000.00     $50,000.00   2027-03-31 HOLD    
Mountain West Transport  MC-456789     $750,000.00    $100,000.00   2026-11-15 HOLD    
No File Carrier          MC-666666   $1,000,000.00    $100,000.00   2027-09-30 CAUTION 
No Insurer Carrier       MC-555555   $1,000,000.00              -   2027-09-30 HOLD    
No MC Carrier                        $1,000,000.00              -   2027-09-30 HOLD    
Pending Carrier          MC-777777   $1,000,000.00    $100,000.00   2027-09-30 CAUTION 
Prairie Wind Trucking    MC-678901   $1,000,000.00    $100,000.00   2027-05-31 PASS    
Red River Express        MC-890123   $1,000,000.00    $100,000.00   2027-02-28 HOLD    
Summit Line Freight      MC-789012     $750,000.00    $250,000.00   2027-08-31 HOLD    
Unknown Type Carrier     MC-333333               -              -   2027-09-30 HOLD    
```

The sample has 41 rows; the malformed row 31 is skipped, so
40 certificates are audited across 21 carriers. The headline
numbers are 32 findings, 24 errors, 8 warnings, 3 expired,
4 expiring soon, 3 below minimum, 5 missing cargo, 1
duplicate certificate, and 1 cancelled. Only 2 carriers
pass outright (Heartland Transport and Prairie Wind
Trucking), 6 are CAUTION, and 13 are HOLD. The headline
cases are C-103 at $500,000 liability against the $750,000
general floor, C-104 at $50,000 cargo against the $100,000
broker standard, C-112 at $750,000 liability against the
$5,000,000 hazmat-high floor, C-107 and C-108 expired on
2026-11-15, C-114 marked expired in its status while its
expiry date is still in the future, C-109 with liability
cover and no cargo certificate at all, C-118 duplicating
C-101, C-140 cancelled, C-116 not effective until
2027-01-15, and C-136 expiring exactly 30 days out while
C-137 at 31 days passes. C-119 and C-120 sit exactly on
the $750,000 and $100,000 floors and pass, and C-110 at
exactly $1,000,000 passes the hazmat floor.

Use it as a CI gate: `--check` exits 1 when any error is
found, and 0 otherwise. On the sample above it exits 1:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30 --check
```

On `examples/clean.csv`, four clean certificates, it exits 0:

```bash
python3 carrier_insurance_doctor.py examples/clean.csv --check
```

```

Certificates: 4, findings: 0, errors: 0, warnings: 0
Expired: 0, expiring soon: 0, below minimum: 0, missing cargo: 0, duplicate certificates: 0, cancelled: 0

Per-carrier coverage:
carrier                  mc              liability          cargo earliest exp verdict 
Blue Ridge Freight       MC-123456   $1,000,000.00    $100,000.00   2027-06-30 PASS    
Prairie Wind Trucking    MC-678901   $1,000,000.00    $100,000.00   2027-05-31 PASS    

All certificates clean.
```

With `--strict`, `--check` also fails on warnings.
`examples/warnings-only.csv` has two certificates with no
certificate file reference, so it passes `--check` (exit 0)
and fails `--check --strict` (exit 1).

The floors are tunable. With `--min-liability 1000000`,
the broker standard applies to every carrier, and the
general carriers at exactly $750,000 (C-107, C-109, and
C-119) become below-minimum too, so the sample run leaves
35 findings and 27 errors, with 6 below minimum:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30 --min-liability 1000000 --check
```

With `--min-cargo 250000`, every cargo certificate under
$250,000 is flagged, and the sample run leaves 44 findings
and 36 errors, with 15 below minimum:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30 --min-cargo 250000 --check
```

With `--expiry-days 60`, C-125 (expiring 2027-01-01, in 32
days) and C-137 (expiring 2026-12-31, in 31 days) become
expiring-soon warnings too, and the sample run leaves 34
findings, 24 errors, and 10 warnings, with 6 expiring
soon:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30 --expiry-days 60 --check
```

With `--hazmat`, the hazmat floor of $1,000,000 applies to
every certificate, so the same three general carriers at
$750,000 (C-107, C-109, and C-119) become below-minimum,
and the sample run leaves 35 findings and 27 errors, with
6 below minimum:

```bash
python3 carrier_insurance_doctor.py examples/sample.csv --as-of 2026-11-30 --hazmat --check
```

`--json` emits the summary, the per-carrier table, and the
findings as JSON (money amounts as strings, to keep the
cents exact), and `--out` writes the report to a file.

## Options

| Flag | Meaning |
| --- | --- |
| `--expiry-days` | How far ahead a policy may expire before it counts as expiring soon (default: 30) |
| `--min-liability` | Liability floor the user requires, in dollars (default: 750000, the FMCSA floor; the hazmat tiers of 1000000 and 5000000 always apply as well) |
| `--min-cargo` | Cargo floor the user requires, in dollars (default: 100000, the broker standard per load) |
| `--hazmat` | Apply the hazmat liability floor of 1000000 to every certificate |
| `--as-of` | Date to compare policy dates against, for example 2026-11-30 (default: now) |
| `--json` | Emit JSON instead of text |
| `--check` | Exit 1 if any error is found |
| `--strict` | With --check, also exit 1 on warnings |
| `--out` | Write the report to a file |
| `--carrier NAME` | Audit only certificates for the given carrier (case-insensitive) |
## Edge cases

* A row with too many or too few fields is a malformed-row
  error and is skipped; the rest of the file is still
  audited.
* A bad date is an invalid-date error, and the row is
  still audited on the fields that did parse, so one bad
  date never hides the other problems on the certificate.
  A row with an unreadable date is skipped by the checks
  that need a date: expiry, expiring soon, duplicates, and
  policy start.
* A liability limit exactly at its floor passes, a cargo
  limit exactly at its floor passes, a policy expiring
  exactly 30 days out counts as expiring soon while 31
  days does not, and a policy expiring exactly on the
  as-of date counts as expiring in 0 days, not expired.
* A certificate with a limit present but invalid is an
  `invalid-coverage` error and is left out of the coverage
  checks; it does not also get a `missing-coverage` error.
* A policy whose effective date is after its expiry date
  is an `invalid-policy-dates` error, and it does not also
  get a `policy-not-effective` warning.
* A certificate with status `expired` and an expiry date
  already past is one `certificate-expired` error, not
  two.
* Duplicate certificates are matched on carrier, policy
  type, insurer, and expiry date (case-insensitive on
  carrier and insurer), so a re-exported certificate is
  caught even when the certificate id differs. A
  certificate with a missing carrier, policy type,
  insurer, or expiry date is skipped by that check.
* Missing cargo cover is one finding per carrier,
  attached to the carrier's first liability certificate.
  A carrier with cargo cover only, or with a policy type
  that is neither liability nor cargo, is not flagged.
* A blank line in the file is skipped silently.
* `--as-of` makes runs reproducible: without it, the
  expiry checks compare against the current time, by
  calendar day.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

98 tests, all passing: date and money parsing, header
aliases and BOM handling, malformed rows, duplicate
certificate ids and duplicate certificates, the liability
floors at and around each tier (general 750,000, hazmat
1,000,000, hazmat-high 5,000,000) including the
`--min-liability` and `--hazmat` flags, the cargo floor at
and around 100,000 including `--min-cargo`, expired and
expiring-soon boundaries at and around 30 days, policy
start and impossible dates, cancelled, pending, expired,
and unknown statuses, missing cargo cover, missing
certificate files, missing and invalid fields, summary
counts and per-carrier verdicts, text and JSON output,
`--out` file output, and `--check` and `--strict` exit
codes. The same 98 tests pass under pytest.

## License

MIT. See [LICENSE](LICENSE).
