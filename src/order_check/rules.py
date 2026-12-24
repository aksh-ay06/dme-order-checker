"""Medicare rules as plain code. Input is the facts read from the pages; output is a list of findings.

Sources (read 2026-12-24):
  A55426  Standard Documentation Requirements, DME MACs (revision effective 2024-01-01)
  L33822  Glucose Monitors (revision effective 2024-10-01)
  L33718  Positive Airway Pressure Devices for Obstructive Sleep Apnea (revision effective 2024-01-01)
  L33797  Oxygen and Oxygen Equipment (revision effective 2023-04-01)
"""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from .facts import Facts

URL = "https://www.cms.gov/medicare-coverage-database/view/"
SOURCE_URL = {
    "A55426": URL + "article.aspx?articleid=55426",
    "L33822": URL + "lcd.aspx?lcdid=33822",
    "L33718": URL + "lcd.aspx?lcdid=33718",
    "L33797": URL + "lcd.aspx?lcdid=33797",
}


@dataclass(frozen=True)
class Check:
    title: str
    rule: str
    source: str | None
    ask: str
    topics: tuple[str, ...]


CHECKS: dict[str, Check] = {
    "patient_id": Check("Patient name or Medicare number", "The order must show the patient's name or Medicare number.",
                        "A55426", "Add the patient's name or Medicare number to the order.", ("patient",)),
    "order_date": Check("Order date", "The order must be dated.", "A55426", "Add the order date.", ("order_date",)),
    "item": Check("Item ordered", "The order must describe the item, by name, code or model.", "A55426",
                  "State the item being ordered.", ("item",)),
    "practitioner_id": Check("Practitioner name or NPI", "The order must show the treating practitioner's name or NPI.",
                             "A55426", "Add the treating practitioner's printed name or NPI.", ("practitioner",)),
    "signature": Check("Practitioner signature", "The treating practitioner must sign. Stamps are not accepted.",
                       "A55426", "Have the treating practitioner sign the order by hand or electronically.", ("signature",)),
    "same_patient": Check("Records match the order", "The order and the records should be for the same patient. "
                          "This is an intake check, not a Medicare rule.", None,
                          "The records sent are for a different patient. Send this patient's records.", ("patient",)),
    "cgm_diabetes": Check("Diabetes diagnosis", "The patient must have diabetes.", "L33822",
                          "Send a note documenting the diabetes diagnosis.", ("diagnosis",)),
    "cgm_need": Check("Insulin use or problematic low glucose",
                      "The patient must take insulin, or have repeated lows under 54 mg/dL despite more than one treatment "
                      "change, or have had one severe low that needed another person's help.", "L33822",
                      "Send records showing current insulin use, or the low-glucose history and the treatment changes made.",
                      ("treatment", "low_glucose")),
    "cgm_visit": Check("Visit within 6 months of the order",
                       "An in-person or telehealth visit must fall within the 6 months before the order.", "L33822",
                       "Send the note from a visit in the 6 months before the order date, or schedule one.", ("visit",)),
    "cpap_eval": Check("In-person evaluation before the sleep test",
                       "The practitioner must evaluate the patient in person before the sleep test.", "L33718",
                       "Send the in-person evaluation note dated before the sleep test.", ("visit", "sleep_study")),
    "cpap_study": Check("Qualifying sleep test",
                        "AHI of 15 or more with at least 30 events, or AHI of 5 to 14 with at least 10 events plus a listed "
                        "symptom or condition.", "L33718",
                        "Send a qualifying sleep test. If the AHI is 5 to 14, include notes on daytime sleepiness, impaired "
                        "cognition, mood disorder, insomnia, hypertension, heart disease or stroke, if present.",
                        ("sleep_study", "symptoms")),
    "oxy_test": Check("Qualifying oxygen test",
                      "Saturation of 88% or less (PO2 55 or less), or 89% (PO2 56 to 59) with edema suggesting heart failure, "
                      "pulmonary hypertension or cor pulmonale, or hematocrit above 56%. An exercise test needs all three readings.",
                      "L33797", "Send a qualifying oxygen test, with all three readings if it was done during exercise.",
                      ("oxygen_test", "oxygen_condition")),
    "oxy_tester": Check("Test not done by the supplier", "A test done by the equipment supplier does not count.", "L33797",
                        "Send a test done by the practitioner or a qualified provider or lab.", ("oxygen_test",)),
}

SWO = ["patient_id", "order_date", "item", "practitioner_id", "signature", "same_patient"]
BY_PRODUCT = {
    "cgm": SWO + ["cgm_diabetes", "cgm_need", "cgm_visit"],
    "cpap": SWO + ["cpap_eval", "cpap_study"],
    "oxygen": SWO + ["oxy_test", "oxy_tester"],
}
NOT_CHECKED = {
    "cgm": ["Whether the monitor is used within its FDA indications", "Whether the item is on Medicare's product list"],
    "cpap": ["Supplier's instruction to the patient, which happens at setup", "Whether the sleep test provider is Medicare-qualified"],
    "oxygen": ["Whether the test was done at the time of need", "Oxygen for conditions without low saturation, such as cluster headache",
               "Drops in saturation during sleep that stay above 88%"],
}


@dataclass
class Finding:
    check: str
    status: str
    detail: str


def parse_date(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def six_months_before(d: date) -> date:
    y, m = (d.year, d.month - 6) if d.month > 6 else (d.year - 1, d.month + 6)
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def name_key(name: str | None) -> set[str]:
    return {t for t in re.sub(r"[^a-z ]", " ", (name or "").lower()).split() if len(t) > 1}


def present(v: str | None) -> bool:
    return bool(v and v.strip())


def evaluate(f: Facts) -> list[Finding]:
    if f.product not in BY_PRODUCT:
        return []
    results = {"signature": _signature(f), "same_patient": _same_patient(f)}
    for check, value, label in [("patient_id", f.order_patient_name or f.order_mbi, "patient"),
                                ("item", f.item_description, "item"),
                                ("practitioner_id", f.practitioner_name or f.practitioner_npi, "practitioner")]:
        results[check] = (True, value) if present(value) else (False, f"No {label} on the order.")
    ordered = parse_date(f.order_date)
    results["order_date"] = (True, f"Dated {ordered}.") if ordered else (False, "No order date found.")
    if f.product == "cgm":
        results |= _cgm(f, ordered)
    elif f.product == "cpap":
        results |= _cpap(f)
    else:
        results |= _oxygen(f)
    return [Finding(c, "ok" if results[c][0] else "missing", results[c][1]) for c in BY_PRODUCT[f.product]]


def missing(f: Facts) -> set[str]:
    return {x.check for x in evaluate(f) if x.status == "missing"}


def _signature(f: Facts) -> tuple[bool, str]:
    return {"handwritten": (True, "Signed by hand."), "electronic": (True, "Signed electronically."),
            "stamp_or_on_file": (False, "Only a stamp or a “signature on file” note."),
            "none": (False, "The signature line is empty.")}[f.signature]


def _same_patient(f: Facts) -> tuple[bool, str]:
    a, b = name_key(f.order_patient_name), name_key(f.chart_patient_name)
    if not a or not b:
        return True, "No second name to compare."
    if len(a & b) >= 2 or a <= b or b <= a:
        return True, "The names match."
    return False, f"The order is for {f.order_patient_name}; the records are for {f.chart_patient_name}."


def _cgm(f: Facts, ordered: date | None) -> dict:
    lows, changes = f.low_glucose_events_under_54, f.treatment_adjustments_for_lows
    if f.insulin_treated:
        need = (True, "Takes insulin.")
    elif f.severe_low_needing_help:
        need = (True, "Had a severe low that needed another person's help.")
    elif lows > 1 and changes > 1:
        need = (True, f"{lows} lows under 54 mg/dL despite {changes} treatment changes.")
    else:
        need = (False, f"No insulin use. Lows under 54 mg/dL: {lows}. Treatment changes: {changes}. The rule needs more than one of each.")
    dates = [d for v in f.visits if v.kind != "phone_or_message" and (d := parse_date(v.date))]
    if not dates:
        visit = (False, "No visit note found.")
    elif ordered is None:
        visit = (True, f"Last visit {max(dates)}. Recheck once the order is dated.")
    else:
        ok = [d for d in dates if six_months_before(ordered) <= d <= ordered]
        visit = (True, f"Visit on {max(ok)}, order on {ordered}.") if ok else \
            (False, f"Last visit {max(dates)}, order {ordered}: outside the 6 months.")
    return {"cgm_diabetes": (f.diabetes_diagnosis, "Diabetes documented." if f.diabetes_diagnosis else "No diabetes diagnosis found."),
            "cgm_need": need, "cgm_visit": visit}


def _cpap(f: Facts) -> dict:
    tested = parse_date(f.sleep_test_date)
    seen = [d for v in f.visits if v.kind == "in_person" and (d := parse_date(v.date))]
    before = [d for d in seen if tested and d < tested]
    if before:
        ev = (True, f"Seen in person {max(before)}, tested {tested}.")
    elif not tested:
        ev = (False, "No sleep test date to compare with.")
    else:
        ev = (False, f"No in-person visit before the test on {tested}.")
    ahi, n, sx = f.ahi, f.sleep_events_total, f.apnea_symptoms_or_conditions
    if ahi is None or n is None:
        study = (False, "No sleep test result with both an AHI and an event count.")
    elif ahi >= 15 and n >= 30:
        study = (True, f"AHI {ahi:g} with {n} events.")
    elif 5 <= ahi < 15 and n >= 10 and sx:
        study = (True, f"AHI {ahi:g} with {n} events, plus {', '.join(s.replace('_', ' ') for s in sx)}.")
    elif 5 <= ahi < 15 and n >= 10:
        study = (False, f"AHI {ahi:g} is in the 5 to 14 range and no qualifying symptom or condition is documented.")
    else:
        study = (False, f"AHI {ahi:g} with {n} events does not qualify.")
    return {"cpap_eval": ev, "cpap_study": study}


def _oxygen(f: Facts) -> dict:
    tests = f.oxygen_tests
    if not tests:
        return {"oxy_test": (False, "No oxygen test found."), "oxy_tester": (True, "No test to check.")}
    group2 = f.edema_suggesting_heart_failure or f.pulmonary_hypertension_or_cor_pulmonale or (f.hematocrit_percent or 0) > 56
    exercise_complete = (any(t.condition == "rest" for t in tests)
                         and any(t.condition == "exercise" and not t.on_oxygen for t in tests)
                         and any(t.condition == "exercise" and t.on_oxygen for t in tests))
    best = (False, "No reading meets the limits.")
    for t in tests:
        low = (t.spo2 is not None and t.spo2 <= 88) or (t.pao2 is not None and t.pao2 <= 55)
        border = (t.spo2 is not None and 88 < t.spo2 <= 89) or (t.pao2 is not None and 55 < t.pao2 < 60)
        value = f"Saturation {t.spo2:g}%" if t.spo2 is not None else f"PO2 {t.pao2:g}" if t.pao2 is not None else "Reading"
        where = f"{value} ({t.condition.replace('_', ' ')})"
        if not (low or border):
            continue
        if t.condition == "exercise" and not exercise_complete:
            best = (False, f"{where}, but the exercise test does not have all three readings.")
        elif low or group2:
            best = (True, f"{where}." if low else f"{where} with a qualifying condition.")
            break
        else:
            best = (False, f"{where} needs a qualifying condition, and none is documented.")
    by_supplier = any(t.done_by_supplier for t in tests)
    return {"oxy_test": best, "oxy_tester": (not by_supplier, "Done by the equipment supplier." if by_supplier
                                             else "Not done by the supplier.")}


def request_letter(f: Facts, findings: list[Finding]) -> str:
    gaps = [x for x in findings if x.status == "missing"]
    if not gaps:
        return ""
    item = {"cgm": "continuous glucose monitor", "cpap": "CPAP device", "oxygen": "home oxygen"}[f.product]
    lines = [f"To: {f.practitioner_name or 'Ordering practitioner'}",
             f"Re: {f.order_patient_name or 'Patient (name missing on order)'}, {item}", "",
             "We can't submit this order to Medicare yet. Please send:", ""]
    lines += [f"{i}. {CHECKS[x.check].ask}\n   Found: {x.detail}" for i, x in enumerate(gaps, 1)]
    return "\n".join(lines)
