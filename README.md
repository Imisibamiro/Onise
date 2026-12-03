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

```
uv sync
uv run pytest
```
