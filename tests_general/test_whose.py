"""Whose visas an ad talks about, and ads for no job in particular."""
import pytest
from test_general import BODY
from test_world import LONG, ad, de

from onise.general import adtext, whose, words
from onise.general.world import ca_au_nz, gb_ie_nl
from onise.general.world.names import also_out

OTHERS = [
    ("Tax - Immigration Graduate Trainee", "You'll work on real immigration cases, from researching requirements and supporting visa applications to communicating with clients."),
    ("Tax Graduate", "You'll work on real immigration cases, from researching requirements and supporting visa applications to communicating with clients."),
    ("Tax Graduate", "You will help our experts prepare visa applications and keep deadlines on track."),
    ("Office Administrator", "The office provides visa and immigration support to international students and scholars."),
    ("Administrative Assistant, International Student Life", "The office provides visa and immigration support, including travel assistance and tax preparation."),
    ("Programm Manager High School (m/w/d)", "Unterstützung bei der Reisevorbereitung unserer Programmteilnehmer/innen (Visumsbeantragung, Flugbuchung etc.)"),
    ("Sachbearbeitung (m/w/d) Aufenthaltsgenehmigung", "Sie unterstützen bei Aufenthaltstiteln und stellen Reiseausweise aus."),
    ("Sachbearbeitung (m/w/d) Bürgerservice", "Zusätzlich übernehmen Sie auch die Erteilung, Verlängerung und Übertragung von Aufenthaltstiteln."),
    ("Global Mobility Manager", "Provide visa support across the region."),
    ("Travel Consultant", "Help customers with visas, flights and hotels."),
]
THEIRS = [
    ("Associate, US Immigration", "- We sponsor visas, obviously."),
    ("Senior Immigration Advisor", "Around 25% of our workforce is sponsored, and we proudly offer visa sponsorship as part of our hiring process."),
    ("Global Mobility Manager", "Visa sponsorship is available for this position."),
    ("Internal Mobility Partner", "**Visa sponsorship:** We do sponsor visas!"),
    ("Physical Therapist (RELOCATION BONUS)", "H1B support for qualified clinicians"),
    ("Software Engineer", "Relocation assistance is provided for those willing to relocate including visa sponsorship where applicable.*"),
    ("Software Engineer", "You'll get help with your visa and your move."),
    ("Software Engineer", "You will receive visa support from our people team."),
    ("Software Engineer", "Unterstützung beim Visum, falls erforderlich"),
    ("Data Analyst", "We provide visa support to candidates who need it."),
    ("Consultant", "Visa sponsorship is available for international students who have finished their degree."),
    ("Growth Lead", "You can count on the visa support from our talent support team, a relocation package and free language classes."),
    ("Marketing Manager", "Our package includes visa assistance, destination services to help you and your family settle in comfortably"),
]


@pytest.mark.parametrize("title, words_", OTHERS)
def test_visas_of_the_people_the_job_serves_are_no_offer(title, words_):
    assert whose.others(words_, title)


@pytest.mark.parametrize("title, words_", THEIRS)
def test_an_offer_to_the_person_hired_stays_one(title, words_):
    assert not whose.others(words_, title)


def test_every_country_asks_whose_visas_they_are():
    title, line = OTHERS[0]
    assert not gb_ie_nl.real_offer(title, line)
    assert not adtext.read("Administrative Assistant, International Student Life", BODY + " The office provides visa and immigration support, including travel assistance.").offer
    assert adtext.read("Associate, US Immigration", BODY + "\n- We sponsor visas, obviously.").offer
    assert de(f"<p>{OTHERS[5][1]}</p>", OTHERS[5][0]).group == "" and de(f"<p>{OTHERS[7][1]}</p>", OTHERS[7][0]).group == ""
    def sort(title, line):
        return ca_au_nz.sort(ad("AU", title=title) | {"noc": [], "official": None, "skilled": True}, LONG + "\n" + line)

    assert not sort("International Student Adviser", "We provide visa support to international students.").waiting
    assert sort("Software Engineer", "We provide visa support to the right candidate.").waiting


@pytest.mark.parametrize("title", [
    "Don't see your role but inspired to apply? (m/f/d)", "Don’t see the right job?", "Can't find your role?", "General Application", "Open Application - Engineering",
    "Founders Associate - Initiative Application (all genders)", "Initiativbewerbung (m/w/d)", "Senior Software Engineer (Future Opportunity)",
    "Directeur de projets - (future opportunité)", "Candidature spontanée", "Spontanansökan", "Uopfordret ansøgning", "Join our Talent Community", "Expression of Interest - Engineers"])
def test_an_ad_for_no_job_in_particular_is_left_out(title):
    assert words.NO_OPENING.search(title) and also_out(title)
    assert adtext.read(title, BODY + " Visa sponsorship is available.").leave


@pytest.mark.parametrize("title", [
    "General Applications Engineer", "Open Application Platform Engineer", "Manager, Strategic Initiatives", "DSP Engineer (Evergreen)", "Endodontist Opening",
    "Future Mobility Engineer", "Director of Talent", "Application Support Analyst", "Scientist - Protein Expression", "Software Engineer, Search"])
def test_real_jobs_with_similar_titles_stay(title):
    assert not words.NO_OPENING.search(title)
