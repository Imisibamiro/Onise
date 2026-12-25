# Onise

Scheduled data collection runners: small, polite collectors that read public job postings and
public datasets, check them against written rules, and pass the results on.

## How a job is judged (the same in every country)

```
ad text + public records  ->  evidence items  ->  brain + country policy  ->  decision (listed or not, basis, reason)
```

- `src/onise/record.py`: the one standard record: Job, Evidence, Decision.
- `src/onise/copies.py`: one listing per vacancy when an employer shows the same jobs on two of its own sites (after both are judged, so the copy that passes is shown).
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

## The general jobs run

`src/onise/general/` is a second, separate run for every kind of job. Health jobs stay out of it, apart from
dentists and therapists (`care.py` says which). It has its own command, rules and output. Nothing in the nurse run
imports it, and it writes nothing the nurse run reads.

```
python -m onise.general.filings FOLDER   # once a quarter: the Labor Department spreadsheets -> one small table
python -m onise.general.run us           # every day
pytest tests_general                     # its tests, kept apart so that they can never stop the nurse run
```

Each ad ends up in one group:

| Group | Meaning | Shown |
|---|---|---|
| yes | the ad itself offers sponsorship | yes |
| likely | the employer has 3 or more certified filings for this job title or type of job, and the ad doesn't refuse | yes, with the proof |
| maybe | the employer has filings, but none that prove this type of job (or its state has paused new H-1B hiring) | no |
| no | the ad refuses sponsorship, or takes only citizens or green card holders | never |

Other health jobs are left to the nurse run. Staffing firms, temporary work, paperwork ads, jobs outside the country, repeats,
closed jobs and ads older than 120 days are left out and counted in `summary.json`.

- `employers.json` (private folder): which filing names belong to which name in an ad, checked by hand. A new name matches
  only when it is exactly the same; anything else goes on `names_to_check.json.gz` for a person. A link can also say `"not_for": ["therapy"]`:
  the filings then don't count for that field, for a group whose other company does that hiring.
- `config/us_policy.json`: ages, open checks, and the states whose public universities have paused H-1B hiring.
- `words.py`: every wording rule. Change one only with a test for the ad that made you change it.
- The private folder (`ONISE_DATA/general/us/`) holds the list (`bucket/`), the filings table, the title model, the
  checked employer names, our own open checks and the day each job was first seen. **It is the paid list: never commit it, and keep logs to counts.**
- If the list falls by more than a quarter in a day the run stops and keeps yesterday's files (`--allow-drop` accepts it).

### The nine other countries

`src/onise/general/world/` runs Canada, the UK, Ireland, the Netherlands, Australia, New Zealand, Germany, Sweden and
Denmark, each under its own rules. One command reads the job data once for all of them.

```
python -m onise.general.world.lists          # once a week: the official employer lists (gb ie nl ca)
python -m onise.general.world.run            # every day; or name some: ... run gb ca
```

The groups and the shape of a job are the same as for the US. What counts as proof differs:

| Country | likely | What the site may say |
|---|---|---|
| gb | licensed sponsor, professional job, and the lowest pay in the ad meets the visa rate | "licensed to sponsor", never "offers sponsorship" |
| nl | recognised sponsor, and the same pay test | "recognised sponsor" |
| ie | the employer was issued work permits, and the same pay test | "was issued N work permits" |
| ca | the employer was approved to hire from abroad for this type of job | "was approved", and that the ad doesn't promise it |
| au nz de se dk | none: there is no list we may use | only "the ad offers it" |

- An offer in a Canadian, Australian or New Zealand ad is shown once a person has read it. New ones wait in
  `<cc>/to_read.json`; answers go in `offers_read.json`. The same words from the same employer are only read once.
- `config/world.json` holds the day each visa rule should be looked up again; the run prints CHECK once it has passed.
- A list much shorter than the one in place is refused, and so is a country's job list that falls by more than a quarter.
- `names.py`, `gb_ie_nl.py`, `ca_au_nz.py` and `de_dk_se.py` hold the rules as they were when the results were checked by
  hand. They are dense on purpose: change one only with a test for the ad that made you change it.

### In shards, on GitHub

```
python -m onise.general.shard 3 8        # slice 3 of 8 of the job data, sorted for all ten countries
python -m onise.general.shard finish 8   # the 8 put together: repeats out, each country's bucket written
```

The result is the same as the two whole runs above. `.github/workflows/general.yml` does this on eight machines at once.
This repository is public, so shard files and private inputs pass through private storage only, never a GitHub artifact or
cache. A push to the branch `general-jobs` runs it as a test and saves into `test/` instead. A missing shard, or shards that
read different copies of the job data, stop the last step and change nothing.
