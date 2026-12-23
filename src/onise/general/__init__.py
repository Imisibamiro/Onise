"""The general jobs run: every kind of job, sorted by country and by how sure we are of sponsorship.

Health jobs stay out, apart from dentists and therapists (care.py).

It is separate from the nurse run (onise/run.py): its own command, its own rules, its own output, and nothing in the
nurse run imports it. Steps, each its own module:

  source.py    today's job ads (the open job data copy onise already reads), and the ad texts worth reading
  filings.py   the official records: US Labor Department filings by employer, job title and occupation
  employers.py which filing names belong to which name on a job ad (hand-checked list in config/)
  titles.py    what occupation a job title is; model.py estimates it when no filing uses the title
  adtext.py    what the ad itself says: refuses, citizens only, offers sponsorship
  bucket.py    the sorting (yes / likely / maybe / no), repeats, and the files written
  run.py       python -m onise.general.run us

The groups:
  yes     the ad itself offers sponsorship                                              shown
  likely  the employer has 3+ official sponsorship filings for this type of job         shown, with the proof
  maybe   the employer has filings, but no proof for this type of job                   not shown
  no      the ad refuses, or only takes citizens                                        never shown, kept as a note

The output is the paid list. It goes to a private folder (ONISE_DATA), never to git, and the log prints counts only.
"""
