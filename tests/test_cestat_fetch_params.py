"""Regression — a CESTAT case must survive being fetched twice (issue #144).

A successful fetch used to write the portal's printed bench name ("SINGLE
MEMBER SM1") and case-type text ("SERVICE TAX") over ``bench`` and
``case_type``, the two fields the next search submits. The second fetch then
refused its own saved input as ``bad_input``.

Every case below is synthetic: invented numbers, invented years, invented
parties. No network and no browser are touched.

Guards here:

* the detail-page row keeps the printed type apart from the search value;
* saving a fetch leaves ``bench`` and ``case_type`` alone;
* a record damaged by an earlier fetch is repaired from the values it was
  added with, for both the scheduled path and the tab;
* the tab's failure message names the field in plain English.
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from automation.cestat_case_status import (
    CASE_TYPE_OPTIONS, _bad_input_fields, _form_option, _parse_detail_html,
)
from automation.eproc_scheduler import (
    apply_litigation_fetch,
    cestat_search_params,
    litigation_cases,
)

# A Case-No matter as the tab saves it when it is added.
ADDED = {
    "id": "cestat_sample01",
    "bench": "kolkata", "bench_label": "Kolkata",
    "search_by": "cno", "search_by_label": "Case No",
    "case_type": "3", "case_type_label": "Service Tax",
    "number": "77756", "year": "2025",
}


class _Store:
    """In-memory stand-in for the CESTAT slice of the litigation store."""

    def __init__(self, rows):
        self.rows = [dict(r) for r in rows]

    def cestat_cases(self):
        return [dict(r) for r in self.rows]

    def itat_cases(self):
        return []

    def gstat_cases(self):
        return []

    def update_cestat_case(self, case_id, **fields):
        for row in self.rows:
            if row.get("id") == case_id:
                row.update(fields)
                return True
        return False


def _detail_row(**over):
    # Shape of ``_parse_detail_html`` as the fetcher returns it.
    row = {
        "name": "Sample Pvt Ltd",
        "respondent": "Sample Commissioner",
        "petitioner": "Sample Pvt Ltd",
        "petitioner_advocate": "Sample Advocate",
        "respondent_advocate": "",
        "diary_no": "0001",
        "case_no": "SERVICE TAX/077756/2025",
        "case_year": "2025",
        "case_type_text": "SERVICE TAX",
        "case_status": "Pending",
        "bench_type": "SINGLE MEMBER",
        "bench": "SINGLE MEMBER SM1",
        "court": "",
        "filed_on": "2025-02-03",
        "impugned_type": "OIA",
        "impugned_no": "SAMPLE-01",
        "impugned_date": "2025-01-05",
        "next_hearing": "",
        "proceedings": [],
        "details_url": "https://cestat.gov.in/casedetailreport/sample/kolkata",
    }
    row.update(over)
    return row


DETAIL_HTML = """
<table>
  <tr><th colspan=2>CASE STATUS</th></tr>
  <tr><td><b>Diary no/Year</font></td><td>0001/2025</td></tr>
  <tr><td><b>Case Type/Case No/Year</font></td><td>SERVICE TAX/077756/2025</td></tr>
  <tr><td><b>Case Status.</font></td><td>Pending</td></tr>
</table>
<table>
  <tr><th colspan="5">CASE CURRENT STAGE</th></tr>
  <tr><td><b>Next Hearing Date</td><td> </td></tr>
  <tr><td><b>Bench type</td><td>SINGLE MEMBER</td></tr>
  <tr><td><b>Bench</td><td>SINGLE MEMBER SM1</td></tr>
</table>
"""


# -- the fetcher keeps the search value ------------------------------------

def test_detail_row_keeps_the_printed_type_apart_from_the_search_value():
    row = _parse_detail_html(DETAIL_HTML)
    assert row["case_type_text"] == "SERVICE TAX"
    # Nothing named "case_type" may come out of the portal: that field holds
    # the form value (1-5) the next search sends.
    assert "case_type" not in row
    assert "case_type_label" not in row


def test_fetched_search_inputs_still_pass_the_guard():
    params = cestat_search_params(ADDED, ADDED["number"], ADDED["year"])
    assert params["bench"] == "kolkata"
    assert params["case_type"] == "3"
    assert _bad_input_fields(**params) == []


# -- saving never damages a record -----------------------------------------

def test_saving_a_fetch_never_overwrites_the_search_inputs():
    store = _Store([ADDED])
    assert apply_litigation_fetch(store, "cestat", ADDED["id"],
                                  {"ok": True, "reason": "result",
                                   "rows": [_detail_row()]})
    saved = store.rows[0]
    # The values the next search needs are untouched.
    assert saved["bench"] == "kolkata"
    assert saved["case_type"] == "3"
    assert saved["search_by"] == "cno"
    # The portal's own words are kept for display only.
    assert saved["bench_type"] == "SINGLE MEMBER"
    assert saved["case_type_text"] == "SERVICE TAX"
    assert saved["case_no"] == "SERVICE TAX/077756/2025"
    # And a second fetch of the same record is accepted by the guard.
    params = cestat_search_params(store.rows[0], "77756", "2025")
    assert _bad_input_fields(**params) == []


def test_two_fetches_in_a_row_keep_the_record_usable():
    store = _Store([ADDED])
    for _ in range(2):
        apply_litigation_fetch(store, "cestat", ADDED["id"],
                               {"ok": True, "reason": "result",
                                "rows": [_detail_row()]})
    saved = store.rows[0]
    assert saved["bench"] == "kolkata" and saved["case_type"] == "3"


def test_stored_values_are_judged_by_value_or_label():
    from automation.cestat_case_status import (
        BENCH_OPTIONS, CASE_TYPE_OPTIONS, _form_option,
    )

    # The dialog's own values and labels are accepted ...
    assert _form_option(CASE_TYPE_OPTIONS, "Service Tax") == "3"
    assert _form_option(CASE_TYPE_OPTIONS, "3") == "3"
    assert _form_option(BENCH_OPTIONS, "Kolkata") == "kolkata"
    # ... and the portal's printed case type resolves to its form value ...
    assert _form_option(CASE_TYPE_OPTIONS, "SERVICE TAX") == "3"
    # ... while a bench NAME is not a bench city, and a fragment is not a choice.
    assert _form_option(BENCH_OPTIONS, "SINGLE MEMBER SM1") == ""
    assert _form_option(CASE_TYPE_OPTIONS, "Tax") == ""


# -- records damaged by the old code are repaired ---------------------------

def test_damaged_record_is_repaired_for_the_scheduled_fetch():
    # An earlier fetch wrote the portal's bench NAME over the city.
    damaged = dict(ADDED, bench="SINGLE MEMBER SM1", case_type="SERVICE TAX")
    store = _Store([damaged])
    cases = litigation_cases(store, {"fetch_cestat": True})
    assert len(cases) == 1
    params = cases[0]["params"]
    assert params["bench"].lower() == "kolkata"
    # The printed case type is the form's "Service Tax" in capitals, so the
    # record that stored it is still a usable search.
    assert _form_option(CASE_TYPE_OPTIONS, params["case_type"]) == "3"
    assert _bad_input_fields(
        params["bench"], params["search_by"], params["number"],
        params["year"], params["case_type"]) == []
    # Which is the point: the queue this case goes into passes its own guard.


def test_damaged_record_is_repaired_for_the_manual_fetch():
    damaged = dict(ADDED, bench="SINGLE MEMBER SM1", case_type="SERVICE TAX")
    params = cestat_search_params(damaged, "77756", "2025")
    assert params["bench"].lower() == "kolkata"
    assert _form_option(CASE_TYPE_OPTIONS, params["case_type"]) == "3"


def test_damaged_bench_falls_back_to_the_city_that_was_chosen():
    # bench_label is the city the case was added with.
    params = cestat_search_params(dict(ADDED, bench="SINGLE MEMBER SM1"),
                                  "77756", "2025")
    assert params["bench"].lower() == "kolkata"


def test_missing_case_type_falls_back_to_the_label_that_was_chosen():
    damaged = dict(ADDED, case_type="", case_type_label="Service Tax")
    assert cestat_search_params(damaged, "77756", "2025")["case_type"] == "Service Tax"


def test_diary_no_search_never_sends_a_case_type():
    diary = {"id": "cestat_sample02", "bench": "mumbai",
             "bench_label": "Mumbai", "search_by": "dno",
             "case_type": "SERVICE TAX", "case_type_label": "",
             "number": "12345", "year": "2021"}
    params = cestat_search_params(diary, "12345", "2021")
    assert params["case_type"] is None
    assert params["bench"] == "mumbai"


def test_unrepairable_record_is_refused_not_sent_with_a_stale_value():
    broken = {"id": "cestat_sample03", "bench": "SINGLE MEMBER SM1",
              "bench_label": "", "search_by": "cno",
              "case_type": "SOMETHING ELSE", "case_type_label": "",
              "number": "1", "year": "2025"}
    params = cestat_search_params(broken, "1", "2025")
    # Neither field is usable, so neither stale value is sent back.
    assert params["bench"] == ""
    assert params["case_type"] is None
    bad = _bad_input_fields(params["bench"], params["search_by"],
                            params["number"], params["year"],
                            params["case_type"])
    assert bad == ["bench", "case_type"]


# -- the tab explains a failure --------------------------------------------

def test_failure_message_names_the_field_in_plain_words():
    pytest.importorskip("PyQt6")
    from ui.litigation.cestat_view import _failure_message

    text = _failure_message({"ok": False, "reason": "bad_input",
                             "field": "case_type", "fields": ["case_type"]})
    assert "case type" in text.lower()
    assert "edit the case" in text.lower()
    # No raw codes in front of the user.
    assert "bad_input" not in text

    bench = _failure_message({"ok": False, "reason": "bad_input",
                              "field": "bench", "fields": ["bench"]})
    assert "bench" in bench.lower()

    other = _failure_message({"ok": False, "reason": "captcha_failed"})
    assert "security code" in other.lower()
    assert "captcha" not in other.lower()
