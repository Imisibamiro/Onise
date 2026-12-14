# Onise

Scheduled data collection runners: small, polite collectors that read public job postings and
public datasets, check them against written rules, and pass the results on.

## How a job is judged (the same in every country)

```
ad text + public records  ->  evidence items  ->  brain + country policy  ->  decision (listed or not, basis, reason)
```

- `src/onise/record.py`: the one standard record: Job, Evidence, Decision.
- `src/onise/sponsorship.py`: what an ad says about sponsorship (US, UK, Canada, Australia wording).
- `src/onise/evidence.py`: turns ads and public records into evidence items.
- `src/onise/brain.py`: the rules. Pure: same inputs, same answer, and every answer names its rule and evidence.
- `src/onise/policy/*.json`: per-country policy: which evidence counts for which basis. Bump `version` on any change.
- `tests/decisions.json`: golden decisions every change must keep.
- `src/onise/doctors.py`: Australian doctor titles and grades. Doctor ads are judged by the same brain under the policy's
  `counts_as_by_family` (only the ad's own offer of sponsorship counts) and written apart: `out/au/doctors.json`,
  `doctor_ads/`, `doctor_decisions.csv`, `doctors_run.json`. They never enter the nurse `jobs.json`.

```
uv sync
uv run pytest
```
