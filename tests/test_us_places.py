"""US states read from a job's location. Every line here was filed under the wrong state (or none) on 26 December 2026."""
import json

import pytest

from onise import places
from onise.common import STATES, find_state
from onise.paths import CONFIG

READ = [
    ("Boston, MA", "MA"), ("US, CA, Santa Clara", "CA"), ("Texas", "TX"), ("Remote - Massachusetts", "MA"), ("boston, ma", "MA"),
    ("Mirador in Corpus Christi - Corpus Christi, TX 78414", "TX"), ("PineCrest in Lufkin - Lufkin, TX 75904", "TX"),
    ("IN - Michigan City", "IN"), ("IN - Indianapolis", "IN"), ("IN, United States", "IN"), ("La Crosse, WI, United States", "WI"),
    ("Virginia, MN", "MN"), ("Kansas City, MO", "MO"), ("North Kansas City, MO, United States", "MO"), ("Washington, DC", "DC"),
    ("Mt Vernon, WA", "WA"), ("MT SHASTA, CA, US", "CA"), ("7853 Pacer Dr, Delaware, OH", "OH"), ("Indiana, PA 15701 | 40.6 | -79.1", "PA"),
    ("Oregon, Ohio, United States of America", "OH"), ("Washington, Georgia, United States", "GA"),
    ("Milwaukee, WI - 3031 W Montana St", "WI"), ("Durham, North Carolina, United States | Carlsbad, CA, United States", "NC"),
    ("Mary Washington Oncology", ""), ("Fort Washington", ""), ("Michigan City", ""), ("Oklahoma City", "OK"),
    ("Aurora Medical Center Washington County - 1032 E Sumner St", ""), ("ADVENTHEALTH LA GRANGE MEM", ""), ("Somewhere in town", ""), ("United States", ""), ("", ""), (None, ""),
]


@pytest.mark.parametrize("location,state", READ)
def test_state_is_read_from_where_an_address_puts_it(location, state):
    assert find_state(location) == state


@pytest.fixture
def book():
    b = places.Places.__new__(places.Places)
    towns = {"MO": ["Kansas City", "Saint Louis"], "MI": ["Kalamazoo"], "IN": ["Indianapolis", "Michigan City"],
             "NC": ["Durham"], "KS": ["Durham"], "VA": ["Fredericksburg"], "FL": ["Orlando", "Apopka", "Tampa"],
             "NY": ["New Hyde Park", "Staten Island", "Troy", "Albany", "Hoosick"], "PA": ["Wilkes Barre", "Pittsburgh"], "OH": ["Columbus", "Morrow"],
             "IL": ["O Fallon"], "MN": ["Hope"], "PR": ["Home"], "CT": ["Danbury"]}
    b.cities = {st: {places._key(t): t for t in ts} for st, ts in towns.items()}
    b.zips, b.county_places, b.hospitals, b.geo, b.alias, b.new_geocodes = {}, {}, {}, {}, {}, 0
    b.of_employer = {k: v for k, v in json.loads((CONFIG / "employer_places.json").read_text()).items() if not k.startswith("_")}
    return b


@pytest.mark.parametrize("employer,location,where", [
    ("The Ohio State University", "University Hospital", ("Columbus", "OH")),
    ("Mercy (St. Louis)", "Mercy Hospital South", ("Saint Louis", "MO")),
    ("AdventHealth", "ADVENTHEALTH SHAWNEE MISSION", ("Shawnee Mission", "KS")),
    ("AdventHealth", "SM SANTA FE BUILDING", ("", "KS")),
    ("AdventHealth", "GD ACCOUNTING BLDG", ("", "")),
    ("Trinity Health", "SJHSYR-MAINCAMPUS", ("Syracuse", "NY")),
    ("Trinity Health", "MNEIA  - Waterloo Medical Center", ("Waterloo", "IA")),
    ("Intermountain Health", "Good Samaritan Hospital", ("Lafayette", "CO")),
    ("Franciscan Alliance", "IN - Indianapolis", ("Indianapolis", "IN")),
    ("Bronson Healthcare", "Kalamazoo-601 John St. - Bronson Methodist Hospital", ("Kalamazoo", "MI")),
    ("Mary Washington Healthcare", "Fredericksburg", ("Fredericksburg", "VA")),
    ("Mary Washington Healthcare", "Mary Washington Oncology", ("", "VA")),
    ("IQVIA", "Durham, North Carolina, United States | Overland Park, KS", ("Durham", "NC")),
])
def test_buildings_and_lists_of_places(book, employer, location, where):
    assert tuple(book.resolve(location, "", {"name": employer}, osm=False)) == where


NORTHWELL = {"name": "Northwell Health", "state": "NY", "city": "New Hyde Park"}
TOWNS = [   # the town the ad names, not the employer's main one (27 December 2026)
    (NORTHWELL, "Staten Island, Richmond, United States", ("Staten Island", "NY")),
    (NORTHWELL, "Lake Success, Nassau, United States", ("Lake Success", "NY")),
    (NORTHWELL, "Danbury, Fairfield, United States", ("Danbury", "CT")),
    (NORTHWELL, "Main Building", ("New Hyde Park", "NY")),
    ({"name": "Corewell Health", "state": "MI", "city": "Grand Rapids"}, "Farmington Hills, Michigan", ("Farmington Hills", "MI")),
    ({"name": "Stamford Health"}, "CT, United States; Danbury, CT, United States", ("Danbury", "CT")),
    ({"name": "Methodist Le Bonheur Healthcare"}, "Methodist Le Bonheur Germantown Hospital", ("Germantown", "TN")),
    ({"name": "Geisinger"}, "Wilkes-Barre, PA", ("Wilkes Barre", "PA")),
    ({"name": "Highmark Health"}, "Pittsburgh PA, 15224, West Penn 4800 Friendship Ave", ("Pittsburgh", "PA")),
    ({"name": "Sanford Health"}, "New Hope, MN", ("New Hope", "MN")),
    ({"name": "HSHS"}, "O'Fallon, IL", ("O Fallon", "IL")),
    ({"name": "Cleveland Clinic"}, "Mayfield Hts, OH", ("Mayfield Heights", "OH")),
    ({"name": "Cleveland Clinic"}, "Garfield Heights, OH", ("Garfield Heights", "OH")),
    ({"name": "Bon Secours"}, "GreenTwp, Ohio, United States of America", ("Green Township", "OH")),
    ({"name": "CVS Health"}, "Work at Home, Kansas, United States", ("", "KS")),
    ({"name": "AdventHealth", "state": "FL"}, "ADVENTHEALTH APOPKA", ("Apopka", "FL")),
    ({"name": "Trinity Health"}, "SPNY - 147 Hoosick St Troy", ("Troy", "NY")),
    ({"name": "OhioHealth", "state": "OH"}, "HVP N HAMILTON", ("", "OH")),
    ({"name": "Some Health", "state": "FL"}, "Some Hospital Apopka", ("", "FL")),   # only employers known to name buildings after towns
    ({"name": "Advocate Health"}, "Aurora BayCare Medical Center - 2845 Greenbrier Rd | Aurora Medical Center Oshkosh", ("Green Bay", "WI")),
]


@pytest.mark.parametrize("employer,location,where", TOWNS)
def test_the_town_is_the_one_the_ad_names(book, employer, location, where):
    assert tuple(book.resolve(location, "", employer, osm=False)) == where


def test_home_state_only_from_our_own_list_not_from_visa_papers(book):
    home = {"name": "Some Health", "state": "FL"}
    assert book.resolve("Main Building", "", home, osm=False) == ("", "FL")
    assert book.resolve("Main Building", "", {**home, "source": "snapshot"}, osm=False) == ("", "")


def test_the_map_is_never_asked_about_the_whole_country(book, monkeypatch):
    monkeypatch.setattr(book, "from_osm", lambda *a: pytest.fail("looked up"))
    for loc in ("United States", "USA", "US", "United States of America", "3 Locations"):
        assert book.resolve(loc, "", {"name": "Some Health"}) == ("", "")


def test_the_list_of_buildings_is_well_formed(book):
    for name, e in book.of_employer.items():
        assert e.get("state", "OH") in STATES, name
        for words, (city, state) in e.get("places", {}).items():
            assert words == words.lower() and (state in STATES or (city, state) == ("", "")), (name, words)
