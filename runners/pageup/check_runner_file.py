"""Check a runner's inbox file before Onise picks it up.

    python3 pipeline/check_runner_file.py data/onise/inbox/au/pageup-au.json
    python3 pipeline/check_runner_file.py data/onise/inbox/*/*.json

Exit code 0 when the file is usable, 1 when it would be rejected. Warnings do not fail the file.
The format is defined in docs/RUNNER-INBOX-FORMAT.md.
"""
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

COUNTRIES = {"US", "UK", "CA", "AU"}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HTML = re.compile(r"<(p|br|div|li|strong|h\d)\b", re.I)
MIN_TEXT = 200


def check(path):
    errors, warnings = [], []
    p = Path(path)

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [f"{p}: file not found"], []
    except json.JSONDecodeError as err:
        return [f"{p}: not valid JSON ({err})"], []

    if not isinstance(data, dict):
        return [f"{p}: top level must be an object"], []

    runner = data.get("runner")
    country = data.get("country")
    jobs = data.get("jobs")

    if not isinstance(runner, str) or not runner:
        errors.append("runner: required, the runner's name (same as the file name)")
    elif runner != p.stem:
        errors.append(f"runner: '{runner}' does not match the file name '{p.stem}'")
    if country not in COUNTRIES:
        errors.append(f"country: must be one of {sorted(COUNTRIES)}, got {country!r}")
    elif p.parent.name.upper() != country:
        msg = f"country: '{country}' but the file sits in folder '{p.parent.name}'"
        (errors if "inbox" in p.parts else warnings).append(msg)

    gen = data.get("generated_at")
    if not isinstance(gen, str):
        errors.append("generated_at: required, ISO datetime")
    else:
        try:
            datetime.fromisoformat(gen.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"generated_at: not an ISO datetime ({gen!r})")

    if not isinstance(jobs, list):
        return errors + ["jobs: required, a list"], warnings
    if not jobs:
        warnings.append("jobs: empty file — the run will treat this runner's jobs as all closed")
    if len(jobs) > 20000:
        errors.append(f"jobs: {len(jobs)} is over the 20,000 cap")

    today = date.today()
    seen = {}
    for n, job in enumerate(jobs, 1):
        where = f"jobs[{n}]"
        if not isinstance(job, dict):
            errors.append(f"{where}: must be an object")
            continue
        link = job.get("link")
        if not isinstance(link, str) or not link.startswith("https://"):
            errors.append(f"{where}.link: must be an https URL")
        elif link in seen:
            errors.append(f"{where}.link: duplicate of jobs[{seen[link]}] ({link[:80]})")
        else:
            seen[link] = n
        for field in ("title", "employer", "location"):
            value = job.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{where}.{field}: required, non-empty string")
        text = job.get("text")
        if not isinstance(text, str):
            errors.append(f"{where}.text: required, the full ad text as a string")
        elif len(text) < MIN_TEXT:
            errors.append(f"{where}.text: {len(text)} chars, under the {MIN_TEXT}-character minimum")
        elif HTML.search(text):
            warnings.append(f"{where}.text: looks like HTML — send plain text")

        posted = job.get("posted")
        if posted not in (None, ""):
            if not (isinstance(posted, str) and ISO_DATE.match(posted)):
                errors.append(f"{where}.posted: must be YYYY-MM-DD or empty, got {posted!r}")
            else:
                try:
                    if date.fromisoformat(posted) > today:
                        warnings.append(f"{where}.posted: {posted} is in the future")
                except ValueError:
                    errors.append(f"{where}.posted: not a real date ({posted!r})")

        requisition = job.get("requisition")
        if requisition not in (None, ""):
            if not isinstance(requisition, str) or len(requisition) > 40:
                errors.append(f"{where}.requisition: optional, but must be a string of 40 chars or fewer")

        last_seen = job.get("last_seen")
        if not (isinstance(last_seen, str) and ISO_DATE.match(last_seen)):
            errors.append(f"{where}.last_seen: required, YYYY-MM-DD")
        else:
            try:
                seen_on = date.fromisoformat(last_seen)
                if seen_on > today:
                    errors.append(f"{where}.last_seen: {last_seen} is in the future")
            except ValueError:
                errors.append(f"{where}.last_seen: not a real date ({last_seen!r})")

    return errors, warnings


def main(argv):
    paths = argv[1:]
    if not paths:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    bad = 0
    for path in paths:
        errors, warnings = check(path)
        ok = not errors
        print(f"{'OK  ' if ok else 'FAIL'} {path}")
        for w in warnings:
            print(f"     warn: {w}")
        for e in errors:
            print(f"     error: {e}")
        bad += 0 if ok else 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
