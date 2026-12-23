"""Today's ads for the general run, from the open job data copy the nurse run already uses (sources/snapshot.py).

Two reads, so a run downloads a small part of the 5 GB file:
  list_ads    every open ad of the country, without its text (a few hundred MB)
  read_texts  the text of the ads we have proof for, and of any ad with sponsorship wording, whoever the employer is

Both are kept in the cache for the day's copy. ALL may be a file on disk: on a machine with a fast line it is quicker to
download the copy once and read it there (GENERAL_SOURCE).

Jobs from employers' own sites that the copy misses are added from ONISE_DATA/general/<cc>/own_sites.parquet when it is
there (same columns, plus the text and closing date).

On GitHub the work is split (shard.py): take() copies one slice of the big file, once, with everything any country needs
from it, and everything after that reads the slice.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from onise.paths import CACHE, DATA
from onise.sources.snapshot import ALL, connect, made

SOURCE = os.environ.get("GENERAL_SOURCE", ALL)
_using = {"file": SOURCE, "slice": ""}      # what is being read: the whole copy, or a slice ("3of8")
ISO = {"us": "US"}
# "world" reads the nine other countries in one go; an ad without a country code is placed later by its location text
WORLD = ("GB", "IE", "NL", "CA", "AU", "NZ", "DE", "DK", "SE")
# ads worth reading whoever the employer is: wording that may offer sponsorship, or a "Visa sponsorship: Yes" box
OFFER_WORDS = (r"sponsorship[^.\n]{0,45}(available|offered|provided|possible|considered|yes)|"
               r"(offer|offers|provide|provides|providing|offering)[^.\n]{0,40}(visa|sponsorship)|"
               r"\b(we|will|can|may|do|happy to|able to|open to) (consider )?sponsor(ing)?\b|sponsors? (work |employment )?visas?|"
               r"visa (support|assistance|sponsorship)|h-?2b|j-?1 visa|work permit")
OFFER_BOX = (r"(?i)(visa|sponsorship|h-?1b)[^.<>?:]{0,40}[?:](\s|&nbsp;|<[^>]{0,80}>){0,8}"
             r"(yes|no|not|none|available|unavailable|eligible|ineligible)\b")
# the same for the nine other countries, in their languages too
WORLD_WORDS = '(?i)(visas?[ \\-/]{0,3}sponsor|sponsor\\w*[^.\\n]{0,60}\\bvisas?\\b|\\bvisas?\\b[^.\\n]{0,60}sponsor|sponsorship (is |may be |will be |can be )?(available|offered|provided|possible|considered)|(offer|provide)s?\\w* (work |employment )?sponsorship|(work|employment) (permit|authori[sz]ation|visa)s?[^.\\n]{0,60}(sponsor|support|assist|help)|(sponsor|support|assist|help)\\w*[^.\\n]{0,60}(work permit|work authori[sz]ation|\\bvisas?\\b|immigration|blue card)|(\\bvisas?\\b|immigration|work permit|blue card)[^.\\n]{0,60}(sponsor|support|assist|help|process|package|paid|cover|provided|offered)|relocat\\w*[^.\\n]{0,80}(\\bvisas?\\b|work permit|immigration)|(\\bvisas?\\b|work permit|immigration)[^.\\n]{0,80}relocat|\\b(visa|sponsorship)\\b[^.<>?:]{0,40}[?:](\\s|&nbsp;|<[^>]{0,80}>){0,8}(yes|available|possible|eligible)\\b|\\bLMIA\\b|(subclass|visa|TSS)[ \\-]?482\\b|\\b482[ \\-](visa|sponsor|nomination)|skills in demand visa|\\bAEWV\\b|accredited employer|skilled worker visa|certificates? of sponsorship|critical skills (employment |work )?(permit|visa)|highly[ \\-]skilled migrant|30 ?% ?(tax )?(ruling|facility|regeling)|blue[ \\-]?card (sponsor|support|eligib|visa|process|application)|\\bEU blue[ \\-]?card|\\bvisum|\\bvisa[\\- ]?(sponsoring|unterstützung|support|service|prozess|beantragung|verfahren)|(aufenthalts(titel|erlaubnis|genehmigung)|arbeits(erlaubnis|genehmigung|visum)|blaue[n ]? ?karte)|kennismigrant|werkvergunning|verblijfsvergunning|30[ \\-]?%[ \\-]?regeling|blauwe kaart|arbejdstilladelse|opholdstilladelse|arbetstillstånd|uppehållstillstånd|blåkort|blå kort|permis de travail|parrainage (de |d.un |pour un )?(visa|permis)|autorisation de travail|\\bEIMT\\b|carte bleue européenne|titre de séjour)'
AD_COLUMNS = ("row", "url", "title", "company", "system", "location", "posted", "seen", "closes")


def _where(cc: str) -> str:
    """The ads of a country, in SQL."""
    if cc == "world":
        return f"(country_iso IN {WORLD} OR country_iso IS NULL)"
    return f"country_iso = '{ISO[cc]}'"


def _wording(cc: str, oldest: str) -> str:
    """The ads worth reading for their wording alone, in SQL."""
    if cc == "world":
        return f"""(country_iso IS NOT NULL AND CAST(posted_at AS VARCHAR) >= '{oldest}'
               AND regexp_matches(description, '{WORLD_WORDS}'))"""
    return f"""((posted_at IS NULL OR CAST(posted_at AS VARCHAR) >= '{oldest}')
               AND (regexp_matches(lower(description), '{OFFER_WORDS}') OR regexp_matches(description, '{OFFER_BOX}')))"""


def _jobs(file: str) -> str:
    """The ads of a file, in SQL, each with its row number in the whole copy."""
    if Path(file).name.startswith("slice_"):
        return f"'{file}'"
    return f"(SELECT file_row_number AS row, * EXCLUDE (file_row_number) FROM read_parquet('{file}', file_row_number = true))"


def _rows(con, file: str) -> tuple[int, int]:
    """The first and the last row number of a file."""
    if Path(file).name.startswith("slice_"):
        first, last = con.execute(f"SELECT min(row), max(row) FROM '{file}'").fetchone()
        return first or 0, last or 0
    return 0, con.execute(f"SELECT sum(num_rows) FROM parquet_file_metadata('{file}')").fetchone()[0] - 1


def take(k: int, n: int, day: str, oldest: str) -> Path:
    """Copies slice k of n to this machine and reads from it from now on. Texts of ads that are too old are left behind."""
    out = CACHE / "general" / f"slice_{day[:10]}_{k}of{n}.parquet"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        con = connect()
        con.execute("SET preserve_insertion_order = false; SET http_timeout = 90; SET http_retries = 5;")
        rows = _rows(con, SOURCE)[1] + 1
        tmp = out.with_suffix(".part")
        con.execute(f"""COPY (SELECT row, country_iso, url, title, company, ats_type, location, region, posted_at, fetched_at,
                application_deadline, employment_type, salary_min, salary_max, salary_currency, salary_period, is_stale,
                CASE WHEN posted_at IS NULL OR CAST(posted_at AS VARCHAR) >= '{oldest}' THEN description END AS description
            FROM {_jobs(SOURCE)} WHERE row BETWEEN {(k - 1) * rows // n} AND {k * rows // n - 1}
              AND (country_iso IN {("US", *WORLD)} OR country_iso IS NULL) AND NOT coalesce(is_stale, false) AND title IS NOT NULL
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(out)
    use(out, f"{k}of{n}")
    return out


def use(file: str | Path = SOURCE, part: str = "") -> None:
    """Read from this file: a slice, or the whole copy when called without one."""
    _using.update(file=str(file), slice=part)


def folder(cc: str, day: str) -> Path:
    d = CACHE / "general" / cc / (day[:10] or "undated") / _using["slice"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_ads(cc: str, day: str) -> Path:
    """Every open ad of the country, as a file of AD_COLUMNS ("world": also the country, region, hours and pay)."""
    out = folder(cc, day) / "ads.parquet"
    if not out.exists():
        con = connect()
        con.execute("SET http_timeout = 90; SET http_retries = 5;")
        tmp = out.with_suffix(".part")
        more = "" if cc != "world" else """, country_iso AS iso, region, employment_type AS employment,
                salary_min, salary_max, salary_currency, salary_period"""
        con.execute(f"""COPY (SELECT row, url, title, company, ats_type AS system, location,
                left(CAST(posted_at AS VARCHAR), 10) AS posted, left(CAST(fetched_at AS VARCHAR), 10) AS seen,
                left(CAST(application_deadline AS VARCHAR), 10) AS closes{more}
            FROM {_jobs(_using['file'])}
            WHERE {_where(cc)} AND NOT coalesce(is_stale, false) AND title IS NOT NULL AND company IS NOT NULL
        ) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(out)
    return out


def _close_together(rows: list[int], gap: int = 16_384) -> list[tuple[int, int]]:
    """Row numbers as (first, last) stretches. The big file is stored in blocks of 16,384 rows and only the blocks asked
    for are downloaded, so a few texts scattered through it are best asked for stretch by stretch."""
    out: list[tuple[int, int]] = []
    for r in rows:
        if out and r - out[-1][1] <= gap:
            out[-1] = (out[-1][0], r)
        else:
            out.append((r, r))
    return out


def _part(job):
    """One slice of the copy: the texts wanted, and (unless only those are asked for) the ads with sponsorship wording."""
    source, cc, first, last, want, oldest, out, only = job
    out = Path(out)
    if out.exists():
        return str(out)
    con = connect()
    con.execute("SET threads = 3; SET preserve_insertion_order = false; SET http_timeout = 90; SET http_retries = 5;")
    con.execute(f"CREATE TABLE w AS SELECT row FROM '{want}' WHERE row BETWEEN {first} AND {last}")
    tmp = out.with_suffix(".part")
    wording = "" if only else "OR " + _wording(cc, oldest)
    con.execute("CREATE TABLE t (row BIGINT, url VARCHAR, text VARCHAR)")
    con.execute("SET parquet_metadata_cache = true")
    for a, b in _close_together([r for (r,) in con.execute("SELECT row FROM w ORDER BY 1").fetchall()]) if only else [(first, last)]:
        con.execute(f"""INSERT INTO t SELECT row, url, description FROM {_jobs(source)}
            WHERE row BETWEEN {a} AND {b} AND {_where(cc)} AND NOT coalesce(is_stale, false)
              AND (row IN (SELECT row FROM w) {wording})""")
    con.execute(f"COPY t TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
    tmp.rename(out)
    return str(out)


def read_texts(cc: str, day: str, wanted, oldest: str, parts: int = 48, workers: int = 8) -> list[str]:
    """Files of (row, url, text). `wanted` are row numbers from list_ads. Texts already in the cache for the day's copy
    are not read again; ads newly wanted (a name was linked, say) are read on their own."""
    d, con = folder(cc, day), connect()
    want = d / "wanted.parquet"
    con.execute("CREATE TABLE w AS SELECT unnest(?::BIGINT[]) AS row", [sorted(wanted)])
    con.execute(f"COPY w TO '{want}' (FORMAT parquet)")
    source = _using["file"]
    first, last = _rows(con, source)
    rows, parts = last - first + 1, 8 if _using["slice"] else parts
    with ProcessPoolExecutor(workers) as pool:
        files = list(pool.map(_part, [(source, cc, first + i * rows // parts, first + (i + 1) * rows // parts - 1, str(want), oldest,
                                       str(d / f"text_{i:02}.parquet"), False) for i in range(parts)]))
        files += [str(p) for p in sorted(d.glob("more_*.parquet"))]
        more = [r for (r,) in con.execute(f"SELECT row FROM w EXCEPT SELECT row FROM read_parquet({files!r}) ORDER BY 1").fetchall()]
        if more:
            # after the highest number in use, not the count: a download that was cut off leaves a gap, and a number already
            # taken would be skipped as done
            n = 1 + max((int(p.stem.split("_")[1]) for p in d.glob("more_*.parquet")), default=-1)
            missing = d / f"missing_{n}.parquet"
            con.execute("CREATE TABLE m AS SELECT unnest(?::BIGINT[]) AS row", [more])
            con.execute(f"COPY m TO '{missing}' (FORMAT parquet)")
            cut = [i * len(more) // workers for i in range(workers + 1)]
            groups = [more[a:b] for a, b in zip(cut, cut[1:], strict=False) if a < b]
            files += list(pool.map(_part, [(source, cc, g[0], g[-1], str(missing), oldest, str(d / f"more_{n + i}.parquet"), True)
                                           for i, g in enumerate(groups)]))
    return files


def own_sites(cc: str) -> Path | None:
    """These are not in the big file: the first slice takes them."""
    p = DATA / "general" / cc / "own_sites.parquet"
    return p if p.exists() and _using["slice"].partition("of")[0] in ("", "1") else None


def own_links(cc: str) -> set[str]:
    """The links we copied ourselves. Our copy has the posting date, so the big file's copy of the same job is dropped."""
    p = DATA / "general" / cc / "own_sites.parquet"
    return {u for (u,) in connect().execute(f"SELECT url FROM '{p}'").fetchall()} if p.exists() else set()


__all__ = ["AD_COLUMNS", "SOURCE", "list_ads", "made", "own_links", "own_sites", "read_texts", "take", "use"]
