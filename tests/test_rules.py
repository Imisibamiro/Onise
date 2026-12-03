"""Regression cases: real wordings and titles that went wrong once, with the right answer (tests/cases.json)."""
import json
from pathlib import Path

import pytest

from onise.roles import Roles
from onise.rules import find_pay, is_foreign, pay_is_bad, read_sponsorship

CASES = json.loads((Path(__file__).parent / "cases.json").read_text())
ROLES = Roles()


def ids(group, key):
    return [str(c.get(key) or c.get("text", ""))[:60] for c in CASES[group]]


@pytest.mark.parametrize("c", CASES["sponsorship"], ids=ids("sponsorship", "title"))
def test_sponsorship(c):
    assert read_sponsorship(c["text"], c.get("title", ""))[0] == c["expect"]


@pytest.mark.parametrize("c", CASES["foreign"], ids=ids("foreign", "loc"))
def test_foreign(c):
    assert is_foreign(c["loc"], c["title"]) == c["expect"]


@pytest.mark.parametrize("c", CASES["titles"], ids=ids("titles", "title"))
def test_title(c):
    role = ROLES.match(c["title"])
    if c["expect"] is None:
        assert role is None
    elif c["expect"] == "any":
        assert role is not None
    else:
        assert role and role["label"] == c["expect"]


@pytest.mark.parametrize("c", CASES["pay"], ids=ids("pay", "text"))
def test_pay(c):
    assert find_pay(c["text"], c["title"])[1] == c["expect_min"]


@pytest.mark.parametrize("c", CASES["bad_pay_labels"], ids=ids("bad_pay_labels", "label"))
def test_bad_pay_label(c):
    assert pay_is_bad(c["label"]) == c["expect"]
