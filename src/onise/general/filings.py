"""US Labor Department filings for every occupation, counted by employer, job title, occupation code and state.

The nurse run's register (registers/us_dol.py) keeps hospitals and nursing codes only, so the general run has its own.
Three public files from https://www.dol.gov/agencies/eta/foreign-labor/performance: LCA (H-1B: the last four quarters),
PERM (green cards) and PW (prevailing wage requests: only used to learn which occupation a job title means).

    python -m onise.general.filings FOLDER      reads the spreadsheets in FOLDER, writes ONISE_DATA/general/us/filings.parquet

New files come out each quarter, so this is run once a quarter, not daily.
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from onise.common import norm_name
from onise.general.titles import field, norm_title
from onise.paths import DATA

FILE = DATA / "general" / "us" / "filings.parquet"
ENOUGH = 3            # this many certified filings make a proof
ONE_CODE = 0.9        # a title means one occupation when this share of its filings use one code
# columns by file kind: the first name found is used (the Labor Department renames them now and then)
COLUMNS = {
    "status": ("CASE_STATUS",), "visa": ("VISA_CLASS",), "title": ("JOB_TITLE",),
    "name": ("EMPLOYER_LEGAL_BUSINESS_NAME", "EMPLOYER_NAME", "EMP_BUSINESS_NAME"),
    "trade": ("TRADE_NAME_DBA", "TRADE_NAME", "EMP_TRADE_NAME"),
    "soc": ("PWD_SOC_CODE", "SOC_CODE"), "state": ("EMPLOYER_STATE", "EMP_STATE"),
}


def newest(folder: Path) -> list[tuple[str, Path]]:
    """The files to read: the last four LCA quarters, the newest PERM and the newest PW."""
    found = defaultdict(list)
    for f in Path(folder).glob("*_Disclosure_Data_FY*_Q*.xlsx"):
        m = re.match(r"(LCA|PERM|PW)_Disclosure_Data_FY(\d{4})_Q(\d)\.xlsx", f.name)
        if m:
            found[m[1]].append((m[2], m[3], f))
    if not found["LCA"] or not found["PERM"]:
        raise SystemExit(f"no LCA and PERM spreadsheets in {folder}")
    return [(k, f) for k, n in (("LCA", 4), ("PERM", 1), ("PW", 1)) for *_, f in sorted(found[k], reverse=True)[:n]]


def build(folder: Path, out: Path = FILE) -> int:
    """Reads the spreadsheets into one small table of counts. Returns the number of filings read."""
    import duckdb
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false; SET preserve_insertion_order = false; INSTALL excel; LOAD excel;")
    con.execute("CREATE TABLE f (kind VARCHAR, status VARCHAR, visa VARCHAR, title VARCHAR, name VARCHAR, trade VARCHAR, "
                "soc VARCHAR, state VARCHAR, n BIGINT)")
    for kind, path in newest(folder):
        src = f"read_xlsx('{str(path).replace(chr(39), chr(39) * 2)}', all_varchar=true)"
        have = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()]
        cols = {k: next((c for c in names if c in have), None) for k, names in COLUMNS.items()}
        missing = [k for k in ("status", "title", "name", "soc") if not cols[k]]
        if missing:
            raise SystemExit(f"{path.name}: no column for {', '.join(missing)}")
        pick = {k: f'"{c}"' if c else "''" for k, c in cols.items()}
        con.execute(f"INSERT INTO f SELECT '{kind}', {pick['status']}, {pick['visa']}, {pick['title']}, {pick['name']}, "
                    f"{pick['trade']}, left({pick['soc']}, 7), {pick['state']}, count(*) FROM {src} GROUP BY ALL")
        print(f"{path.name}: read", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    con.execute(f"COPY f TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
    tmp.rename(out)
    return con.execute("SELECT sum(n) FROM f").fetchone()[0]


class Filings:
    """What the filings say. Employers are keyed by norm_name; only certified H-1B and PERM filings count as proof."""

    def __init__(self, rows):
        """rows: (kind, status, visa, title, name, trade, soc, state, count)"""
        self.total: Counter = Counter()                               # employer -> certified filings
        self.occupations: dict[str, Counter] = defaultdict(Counter)   # employer -> occupation code -> filings
        self.titles: dict[str, Counter] = defaultdict(Counter)        # employer -> cleaned title -> filings
        self.states: dict[str, Counter] = defaultdict(Counter)
        self.trade: dict[str, Counter] = defaultdict(Counter)         # trade name -> employer -> filings
        codes: dict[str, Counter] = defaultdict(Counter)
        cleaned: dict[str, str] = {}
        names: dict[str, str] = {}
        for kind, status, visa, title, name, trade, soc, state, n in rows:
            title, soc = title or "", soc or ""
            t = cleaned.get(title)
            if t is None:
                t = cleaned[title] = norm_title(title)
            if len(soc) == 7 and title:
                codes[t][soc] += n
            if not (status or "").startswith("Certified") or kind == "PW" or (kind == "LCA" and visa != "H-1B"):
                continue
            k = names.get(name)
            if k is None:
                k = names[name] = norm_name(name or "")
            if not k:
                continue
            self.total[k] += n
            if soc:
                self.occupations[k][soc] += n
                self.titles[k][t] += n
                self.states[k][state] += n
            if kind == "LCA" and trade and norm_name(trade):
                self.trade[norm_name(trade)][k] += n
        self.code: dict[str, str] = {}      # cleaned title -> its one occupation code
        self.usual: dict[str, tuple[str, str]] = {}   # cleaned title -> (its usual field, its commonest code)
        for t, c in codes.items():
            n = sum(c.values())
            if not t or n < ENOUGH:
                continue
            soc, top = c.most_common(1)[0]
            if top / n >= ONE_CODE:
                self.code[t] = soc
            fields: Counter = Counter()
            for s, m in c.items():
                fields[field(s)] += m
            self.usual[t] = (fields.most_common(1)[0][0], soc)


def load(path: Path = FILE) -> Filings:
    import duckdb
    if not Path(path).exists():
        raise SystemExit(f"{path} is missing: run python -m onise.general.filings FOLDER first")
    return Filings(duckdb.connect().execute(
        f"SELECT kind, status, visa, title, name, trade, soc, state, n FROM '{path}' ORDER BY ALL").fetchall())


if __name__ == "__main__":
    print("filings read:", build(Path(sys.argv[1])))
