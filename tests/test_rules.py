from datetime import date
from pathlib import Path

import pytest

from order_check.facts import Facts, OxygenTest, Visit
from order_check.packets import build
from order_check.rules import BY_PRODUCT, CHECKS, evaluate, missing, request_letter, six_months_before


def facts(product, **kw):
    base = dict(product=product, order_patient_name="Ann Boyd", order_mbi="1AA0AA0AA00", order_date="2026-10-15", item_description="item",
                practitioner_name="Dr X", practitioner_npi="1", signature="handwritten", chart_patient_name="Boyd, Ann", visits=[],
                diabetes_diagnosis=True, insulin_treated=False, low_glucose_events_under_54=0, treatment_adjustments_for_lows=0,
                severe_low_needing_help=False, sleep_test_date=None, ahi=None, sleep_events_total=None, apnea_symptoms_or_conditions=[],
                oxygen_tests=[], edema_suggesting_heart_failure=False, pulmonary_hypertension_or_cor_pulmonale=False,
                hematocrit_percent=None, quotes=[])
    return Facts(**(base | kw))


def visit(d, kind="in_person"):
    return Visit(date=d, kind=kind)


def ox(condition, spo2=None, on=False, pao2=None, sup=False):
    return OxygenTest(condition=condition, on_oxygen=on, spo2=spo2, pao2=pao2, done_by_supplier=sup)


def test_either_or_order_fields():
    ok = dict(insulin_treated=True, visits=[visit("2026-09-01")])
    assert missing(facts("cgm", order_patient_name=None, practitioner_name=None, **ok)) == set()
    assert missing(facts("cgm", order_patient_name=None, order_mbi=" ", practitioner_name=None, practitioner_npi=None, **ok)) == {"patient_id", "practitioner_id"}


@pytest.mark.parametrize("sig,bad", [("handwritten", False), ("electronic", False), ("stamp_or_on_file", True), ("none", True)])
def test_signature(sig, bad):
    assert ("signature" in missing(facts("cgm", signature=sig))) is bad


@pytest.mark.parametrize("lows,changes,severe,insulin,ok", [(2, 2, False, False, True), (2, 1, False, False, False), (1, 2, False, False, False),
                                                           (1, 0, True, False, True), (0, 0, False, True, True)])
def test_cgm_need(lows, changes, severe, insulin, ok):
    f = facts("cgm", low_glucose_events_under_54=lows, treatment_adjustments_for_lows=changes, severe_low_needing_help=severe, insulin_treated=insulin)
    assert ("cgm_need" not in missing(f)) is ok


@pytest.mark.parametrize("d,kind,ok", [("2026-04-15", "in_person", True), ("2026-04-14", "in_person", False), ("2026-10-15", "video", True),
                                       ("2026-10-16", "in_person", False), ("2026-10-01", "phone_or_message", False)])
def test_cgm_visit(d, kind, ok):
    assert ("cgm_visit" not in missing(facts("cgm", visits=[visit(d, kind)]))) is ok


def test_six_months_month_end():
    assert six_months_before(date(2026, 8, 31)) == date(2026, 2, 28)


@pytest.mark.parametrize("ahi,n,sx,ok", [(15, 30, [], True), (15, 29, ["stroke"], False), (14.9, 60, [], False), (14.9, 60, ["insomnia"], True),
                                         (5, 10, ["hypertension"], True), (5, 9, ["hypertension"], False), (4.9, 40, ["stroke"], False)])
def test_cpap_study(ahi, n, sx, ok):
    assert ("cpap_study" not in missing(facts("cpap", ahi=ahi, sleep_events_total=n, apnea_symptoms_or_conditions=sx))) is ok


def test_cpap_evaluation_must_be_in_person_and_before():
    f = lambda v: missing(facts("cpap", sleep_test_date="2026-09-10", visits=[v]))
    assert "cpap_eval" not in f(visit("2026-09-09"))
    assert "cpap_eval" in f(visit("2026-09-11"))
    assert "cpap_eval" in f(visit("2026-09-01", "video"))


@pytest.mark.parametrize("tests,kw,ok", [
    ([ox("rest", 88)], {}, True), ([ox("rest", 89)], {}, False), ([ox("rest", 89)], {"hematocrit_percent": 57}, True),
    ([ox("rest", 89)], {"hematocrit_percent": 56}, False), ([ox("rest", 90)], {"edema_suggesting_heart_failure": True}, False),
    ([ox("rest", pao2=55)], {}, True), ([ox("rest", pao2=58)], {"pulmonary_hypertension_or_cor_pulmonale": True}, True),
    ([ox("rest", 92), ox("exercise", 85)], {}, False), ([ox("rest", 92), ox("exercise", 85), ox("exercise", 93, True)], {}, True)])
def test_oxygen(tests, kw, ok):
    assert ("oxy_test" not in missing(facts("oxygen", oxygen_tests=tests, **kw))) is ok


def test_supplier_test_does_not_count():
    assert "oxy_tester" in missing(facts("oxygen", oxygen_tests=[ox("rest", 85, sup=True)]))


def test_wrong_patient_and_letter():
    f = facts("cgm", chart_patient_name="Leon Finch", insulin_treated=True, visits=[visit("2026-09-01")])
    assert missing(f) == {"same_patient"}
    assert "Leon Finch" in request_letter(f, evaluate(f))


@pytest.mark.skipif(not Path("C:/Windows/Fonts/segoesc.ttf").exists(), reason="pages are drawn with Windows fonts")
@pytest.mark.parametrize("style", ["dev", "heldout"])
def test_packets_are_reproducible_and_labels_known(style):
    for i in range(3):
        a, b = build(i, 1, style), build(i, 1, style)
        assert a.gaps == b.gaps and all(x.tobytes() == y.tobytes() for x, y in zip(a.pages, b.pages, strict=True))
        assert set(a.gaps) <= set(BY_PRODUCT[a.product]) <= set(CHECKS)
