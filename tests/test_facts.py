"""Contacts read from ads. The cases copy the shape of real ads, with made-up names and addresses (this repo is public)."""
from datetime import date

import pytest

from onise.facts import ContactBook, contacts
from onise.record import quote_is_in

CASES = [
    # (country, ad text, expected email or None, expected phone or None)
    ("us", "Apply today or contact Recruiter Jane Doe at jdoe@hospital.demosite.org or 843-555-2694 for more information.",
     "jdoe@hospital.demosite.org", "843-555-2694"),
    ("us", "Questions about this posting? Please contact Nurse Recruitment at (734) 555-5183.", None, "(734) 555-5183"),
    # disability accommodation, said in the sentence before the address
    ("us", "We are committed to providing reasonable accommodations to qualified individuals with disabilities upon request. "
           "Please contact Human Resources at careers@hospital.demosite.org . Please note this is for accommodation only.", None, None),
    ("us", "Applicants who require accommodation for any part of the application or hiring process should contact Human "
           "Resources by phone at (213) 555-8100, or by email at hr@uni.demosite.edu", None, None),
    # reporting scams, technical problems, questions about AI screening
    ("ca", "If you receive any communication that does not appear to come from us, please report it to hr@hosp.demosite.ca.", None, None),
    ("ca", "If you experience any technical issues throughout the application process, please email: help@hosp.demosite.ca .", None, None),
    ("us", "For questions about the use of artificial intelligence in this process, please contact: people@hosp.demosite.org", None, None),
    # "accommodation" meaning housing is fine
    ("ca", "This position may include employer-paid accommodations for 12 months for external hires relocating. Apply today! "
           "To learn more, please contact Talent Acquisition Advisor, Sam Lee at sam.lee@health.demosite.ca.", "sam.lee@health.demosite.ca", None),
    # an address inside a booking link isn't a contact
    ("us", "Attend an informational forum: https://outlook.office365.com/book/Forum@clinic.demosite.edu/", None, None),
    # numbers that aren't phone numbers: shifts, pay, dates, fax
    ("ca", "Shifts: 0730-1930, 1930-0730. Wage Range: $43.12 - 53.89 per hour. Closing date: 2026-12-14.", None, None),
    ("ca", "Human Resources, P.O. Box 300. Fax: 306-555-3790", None, None),
    ("uk", "For an informal conversation please contact Alex Smith on 07700 900123 or email alex.smith@care.demosite.co.uk",
     "alex.smith@care.demosite.co.uk", "07700 900123"),
    ("au", "Enquiries should be directed to Chris Brown, Group Director Nursing, Allied Health & Clinical Education on 0491 570 156",
     None, "0491 570 156"),
    ("au", "If you have any further queries, please contact Pat Green (workwithus@aged.demosite.com.au)", "workwithus@aged.demosite.com.au", None),
]


@pytest.mark.parametrize("cc,text,email,phone", CASES)
def test_contacts(cc, text, email, phone):
    found = contacts(text, cc)
    assert (found["email"].value if "email" in found else None) == email
    assert (found["phone"].value if "phone" in found else None) == phone
    for f in found.values():
        assert f.source == "ad" and quote_is_in(f.quote, text)   # every contact keeps the ad's own words, for checking



ROW = {"country": "US", "employer": "Demo Health", "match": ["Demo Health System"], "kind": "nurse",
       "email": "nurserecruitment@demosite.org", "phone": "", "form": "", "url": "https://demosite.org/careers/nursing",
       "quote": "Questions? Email our nurse recruitment team at nurserecruitment@demosite.org.", "via": "text",
       "checked": "2026-11-20"}
TODAY = date(2026, 12, 3)


def test_employer_contact_fills_in_when_the_ad_has_none():
    found = contacts("No contact details in this ad.", "us", ROW, today=TODAY)
    assert found["email"].value == "nurserecruitment@demosite.org" and found["email"].source == "employer website"
    assert found["email"].url == ROW["url"] and set(found) == {"email"}
    ad = contacts("Please contact Jane at jane@demosite.org.", "us", ROW, today=TODAY)   # the ad's own contact wins
    assert ad["email"].value == "jane@demosite.org" and ad["email"].source == "ad"


@pytest.mark.parametrize("change", [{"checked": "2026-01-01"},                    # read too long ago
                                    {"url": "http://demosite.org/careers"},       # not https
                                    {"email": "other@demosite.org"},              # not in the quoted words
                                    {"quote": ""}])                               # no quote
def test_employer_contact_needs_link_quote_and_recent_check(change):
    assert contacts("No contact details in this ad.", "us", ROW | change, today=TODAY) == {}


def test_linked_email_and_contact_form():
    linked = ROW | {"email": "team@demosite.org", "quote": "please reach out to our nursing recruitment team", "via": "link"}
    assert contacts("", "us", linked, today=TODAY)["email"].value == "team@demosite.org"
    form = ROW | {"email": "", "form": "https://demosite.org/connect", "quote": "Connect with a nurse recruiter"}
    assert contacts("", "us", form, today=TODAY)["form"].value == "https://demosite.org/connect"
    # a form is offered only when there's no email or phone at all
    assert "form" not in contacts("Call our recruiters on 843-555-2694.", "us", form, today=TODAY)


def test_contact_book_finds_employers_by_any_of_their_names():
    book = ContactBook("us", [ROW, ROW | {"country": "UK", "employer": "Other"}])
    assert book.get("DEMO HEALTH SYSTEM, INC.") is ROW and book.get("Demo Health") is ROW
    assert book.get("Other") is None                                              # another country's row
