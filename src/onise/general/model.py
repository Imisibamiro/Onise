"""The title model: what occupation a job title probably is, for titles no filing has used.

Trained on 176,907 titles from the filings and 30,590 hourly-job titles ("none of these"). On titles it had never seen
it was right about 9 times in 10 when it was at least 80% sure, which is the bar used here. The file
(title_model.npz, 14 MB) sits with the private data, not in git; it runs on numpy alone.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from onise.general.titles import BUCKETS, pieces
from onise.paths import DATA

FILE = DATA / "general" / "us" / "title_model.npz"
HEALTH_GROUPS = ("29", "31")


class Model:
    def __init__(self, path: Path = FILE):
        d = np.load(path)
        self.codes = [str(c) for c in d["codes"]]
        self.index = {c: i for i, c in enumerate(self.codes)}
        self._row = np.full(BUCKETS, -1, dtype=np.int64)
        self._row[d["ids"]] = np.arange(len(d["ids"]))
        self._pieces, self._scale = d["pieces"], d["scale"]
        self._out, self._bias = d["out"], d["bias"]
        self._health = np.array([c[:2] in HEALTH_GROUPS for c in self.codes])

    def score(self, titles: list[str]) -> np.ndarray:
        """One row per title: the chance of each occupation code, and in the last column of none of them (hourly work)."""
        sums = np.zeros((len(titles), self._pieces.shape[1]), dtype=np.float32)
        for i, t in enumerate(titles):
            f = pieces(t)
            rows = self._row[f]
            rows = rows[rows >= 0]
            if len(rows):
                sums[i] = self._pieces[rows].sum(0, dtype=np.float32) * self._scale / len(f)
        z = sums @ self._out.T + self._bias
        z -= z.max(1, keepdims=True)
        p = np.exp(z)
        return p / p.sum(1, keepdims=True)

    def read(self, titles: list[str], batch: int = 4096):
        """(title, Guess) for every title, one at a time: a day has over a million titles, too many to hold at once."""
        for i in range(0, len(titles), batch):
            part = titles[i:i + batch]
            for t, p in zip(part, self.score(part), strict=True):
                yield t, Guess(self, p)


class Guess:
    __slots__ = ("model", "code", "sure", "health", "hourly", "_top")

    def __init__(self, model: Model, p: np.ndarray):
        k = len(model.codes)
        best = int(p[:k].argmax())
        self.model, self.code, self.sure = model, model.codes[best], float(p[best])
        self.health, self.hourly = float(p[:k][model._health].sum()), float(p[k])
        self._top = {model.codes[i]: float(p[i]) for i in np.flatnonzero(p[:k] > 0.0005)}   # the rest add up to nothing

    def support(self, proven) -> float:
        """The chance that the title is one of the occupations the employer is proven to sponsor (health ones aside)."""
        return sum(v for c, v in self._top.items() if c in proven and c[:2] not in HEALTH_GROUPS)
