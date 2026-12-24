"""Seeded synthetic order packets, drawn as fax pages. Everything is invented.

Each packet starts complete. Gaps are then injected, and the label is the list of injected gaps, so
labels never depend on the rules code. Some packets carry near-misses that look like gaps and are not.
Style "dev" and style "heldout" use different form layouts, note wording and fax damage.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1100, 1420
FIRST = ["Marlene", "Curtis", "Yolanda", "Vernon", "Denise", "Harold", "Paulette", "Leon", "Rosa", "Edwin", "Gloria", "Walter"]
LAST = ["Whitlock", "Barrera", "Ostrowski", "Tran", "Delgado", "Finch", "Abernathy", "Moreau", "Castellano", "Boyd", "Nakamura", "Osei"]
DOCS = ["Elaine Marsh, MD", "Victor Adeyemi, MD", "Priscilla Kwan, NP", "Thomas Reardon, DO", "Nadia Farouk, MD", "Joel Lindqvist, PA-C"]
CLINICS = ["Cedar Hollow Primary Care", "Lakeshore Medical Group", "Millbrook Family Health", "Stonebridge Internal Medicine"]
SUPPLIERS = ["Tri-County Home Medical", "Beacon Home Equipment", "Prairie Respiratory and Medical Supply"]
ITEMS = {"cgm": ("E2103", "Continuous glucose monitor receiver, non-adjunctive, with monthly supplies (A4239)"),
         "cpap": ("E0601", "CPAP device with heated humidifier and mask"),
         "oxygen": ("E1390", "Oxygen concentrator, 2 LPM by nasal cannula")}
GAPS = {"cgm": ["cgm_need", "cgm_visit", "cgm_diabetes"], "cpap": ["cpap_eval", "cpap_study"], "oxygen": ["oxy_test", "oxy_tester"]}
FORM_GAPS = ["signature", "order_date", "patient_id", "practitioner_id", "item", "same_patient"]


@dataclass
class Packet:
    id: str
    product: str
    gaps: list[str]
    notes: list[str]
    pages: list[Image.Image] = field(default_factory=list)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(f"C:/Windows/Fonts/{name}.ttf", size)


def npi(rng: random.Random) -> str:
    base = "1" + "".join(str(rng.randint(0, 9)) for _ in range(8))
    total = 24
    for i, ch in enumerate(reversed(base)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d - 9 if d > 9 else d
    return base + str(-total % 10)


def mbi(rng: random.Random) -> str:
    a, n = "ACDEFGHJKMNPQRTUVWXY", "0123456789"
    return "".join(rng.choice(s) for s in ["123456789", a, a + n, n, a, a + n, n, a, a, n, n])


class Page:
    def __init__(self, face: str, size: int = 23):
        self.im = Image.new("L", (W, H), 255)
        self.d = ImageDraw.Draw(self.im)
        self.face, self.size, self.y = face, size, 70

    def text(self, s: str, x: int = 80, bold: bool = False, size: int | None = None, gap: int = 10) -> None:
        f = font({"arial": "arialbd", "times": "timesbd", "cour": "courbd"}[self.face] if bold else self.face, size or self.size)
        line = ""
        for word in s.split(" "):
            if self.d.textlength(line + word, font=f) > W - 80 - x and line:
                self.d.text((x, self.y), line, font=f, fill=0)
                self.y += int((size or self.size) * 1.35)
                line = ""
            line += word + " "
        self.d.text((x, self.y), line, font=f, fill=0)
        self.y += int((size or self.size) * 1.35) + gap

    def rule(self) -> None:
        self.d.line((80, self.y, W - 80, self.y), fill=0, width=2)
        self.y += 18

    def script(self, s: str, x: int, y: int, face: str) -> None:
        self.d.text((x, y), s, font=font(face, 38), fill=40)


def fax(im: Image.Image, rng: random.Random, heavy: bool) -> Image.Image:
    im = im.rotate(rng.uniform(-1.6, 1.6) if heavy else rng.uniform(-0.7, 0.7), fillcolor=255, resample=Image.BICUBIC)
    scale = 0.68 if heavy else 0.8
    im = im.resize((int(W * scale), int(H * scale)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.5 if heavy else 0.35))
    a = np.asarray(im).astype(float)
    g = np.random.default_rng(rng.randint(0, 2**31))
    a += g.normal(0, 30 if heavy else 18, a.shape)
    a[g.random(a.shape) < (0.006 if heavy else 0.002)] = 0
    if heavy:
        for _ in range(rng.randint(1, 3)):
            a[:, rng.randint(20, a.shape[1] - 20)] -= 90
    return Image.fromarray(np.where(a < 165, 0, 255).astype("uint8")).resize((W, H), Image.BILINEAR)


def fmt(d: date, held: bool) -> str:
    return f"{d.day} {d:%b %Y}" if held else f"{d:%m/%d/%Y}"


def order_page(rng, held, c) -> Image.Image:
    p = Page("cour" if held else rng.choice(["arial", "times"]))
    g, near = c["gaps"], c["near"]
    name = "" if ("patient_id" in g or near == "mbi_only") else c["name"]
    num = "" if "patient_id" in g else c["mbi"]
    doc = "" if ("practitioner_id" in g or near == "npi_only") else c["doc"]
    docnpi = "" if "practitioner_id" in g else c["npi"]
    when = "" if "order_date" in g else fmt(c["ordered"], held)
    code, desc = ("", "") if "item" in g else ITEMS[c["product"]]
    if held:
        p.text(c["clinic"].upper(), bold=True)
        p.text("ORDER REQUISITION / HOME EQUIPMENT", bold=True)
        p.rule()
        p.text(f"Send to ........ {c['supplier']}")
        p.text(f"Ordered on ..... {when}")
        p.text(f"Requested ...... {desc}{' [' + code + ']' if code else ''}")
        p.text("Refills ........ 11      Duration ... 12 months")
        p.y += 20
        p.text(f"Pt ............. {name}")
        p.text(f"DOB ............ {fmt(c['dob'], held)}")
        p.text(f"Medicare ID .... {num}")
        p.y += 20
        p.text(f"Prescriber ..... {doc}")
        p.text(f"NPI ............ {docnpi}")
    else:
        p.text(c["supplier"], bold=True, size=32)
        p.text("Physician Order Form: Durable Medical Equipment", bold=True, size=26)
        p.rule()
        for k, v in [("Patient name", name), ("Date of birth", fmt(c["dob"], held)), ("Medicare number", num), ("Order date", when)]:
            p.text(f"{k}:  {v}")
        p.y += 15
        p.text("Item ordered", bold=True)
        p.text(f"{code}   {desc}" if code else "HCPCS: ________   Description: ______________________")
        p.text("Length of need: 12 months")
        p.y += 15
        p.text("Ordering practitioner", bold=True)
        p.text(f"Name:  {doc}")
        p.text(f"NPI:  {docnpi}")
    p.y += 60
    y = p.y
    p.d.line((80, y + 50, 620, y + 50), fill=0, width=2)
    plain = c["doc"].split(",")[0]
    if "signature" in g:
        kind = rng.choice(["blank", "stamp", "on_file"])
        c["notes"].append(f"signature {kind}")
        if kind == "stamp":
            p.d.rectangle((90, y - 25, 520, y + 40), outline=60, width=4)
            p.d.text((105, y - 10), "SIGNATURE STAMP: " + ("" if "practitioner_id" in g else plain.upper()), font=font("arialbd", 20), fill=60)
        elif kind == "on_file":
            p.d.text((100, y + 12), "Signature on file", font=font("cour", 24), fill=0)
    elif c["esign"]:
        who = "treating practitioner" if doc == "" else c["doc"]
        p.d.text((90, y - 5), f"Electronically signed by {who}", font=font("arial", 20), fill=0)
        p.d.text((90, y + 20), f"{'' if when == '' else fmt(c['ordered'], held) + ' '}10:42 AM", font=font("arial", 18), fill=0)
    else:
        s = plain if doc else plain[0] + "~~~~"
        p.script(s, 100, y - 5, rng.choice(["segoesc", "Inkfree"]))
    p.y = y + 60
    p.text("Prescriber signature" if held else "Practitioner signature (stamps not accepted)", size=18)
    return p.im


def note_page(rng, held, c) -> Image.Image:
    p = Page("times" if held else "arial")
    g, near = c["gaps"], c["near"]
    chart = c["other_name"] if "same_patient" in g else c["name"]
    p.text(c["clinic"], bold=True, size=28)
    p.text("Office visit" if not held else "Encounter summary", bold=True)
    visit = fmt(c["visit"], held)
    how = "by video" if near == "video_visit" else "in the office" if held else "in person"
    p.text(f"Patient: {chart}     Visit date: {visit}" if not held else f"{chart} was seen {how} on {visit} by {c['doc']}.")
    if not held:
        p.text(f"Seen {how} by {c['doc']}.")
    p.rule()
    for para in c["note"]:
        p.text(para, gap=18)
    p.text(f"Electronically signed by {c['doc']}", size=18)
    return p.im


def test_page(rng, held, c) -> Image.Image | None:
    if not c["report"]:
        return None
    p = Page("arial" if held else "times")
    p.text(c["report_title"], bold=True, size=28)
    chart = c["other_name"] if "same_patient" in c["gaps"] else c["name"]
    p.text(f"Patient: {chart}")
    p.rule()
    for para in c["report"]:
        p.text(para, gap=14)
    return p.im


def cgm(rng, held, c) -> None:
    g = c["gaps"]
    dm = "cgm_diabetes" not in g
    c["visit"] = c["ordered"] - timedelta(days=rng.randint(200, 330) if "cgm_visit" in g else rng.randint(5, 160))
    note = []
    if not dm:
        note.append("Asks about a glucose sensor to help with weight loss. Fasting glucose 104, A1c 5.8%. Prediabetes; no diabetes at this time."
                    if not held else "Interested in tracking glucose. A1c 5.9 percent, in the prediabetic range. Father had type 2 diabetes.")
        lows = 0
        c["notes"].append("prediabetes")
    else:
        note.append(rng.choice(["Follow-up of type 2 diabetes mellitus. A1c 8.1%.", "Type 2 diabetes with neuropathy, here for review. A1c 7.9%."])
                    if not held else rng.choice(["Longstanding T2DM (E11.65), last HbA1c 8.4.", "DM type 2, 14 years. HbA1c 7.7 this month."]))
    if "cgm_need" in g:
        v = rng.choice(["glp1", "oral", "one_low", "lows_no_change"]) if dm else "oral_none"
        c["notes"].append(v)
        note.append({
            "glp1": ("Takes metformin and a weekly semaglutide injection. No low readings reported.",
                     "Current regimen: metformin 1000 mg twice daily, dulaglutide 1.5 mg injected weekly. Denies hypoglycemia."),
            "oral": ("Takes metformin and empagliflozin. We discussed starting insulin if A1c does not improve.",
                     "On glipizide and metformin. Would prefer to avoid insulin; revisit in three months."),
            "one_low": ("Takes glipizide. One reading of 51 mg/dL last month, treated with juice at home. Glipizide dose reduced.",
                        "On glimepiride. Single glucose of 49 noted in the log, self-treated. Glimepiride halved."),
            "lows_no_change": ("Takes glipizide. Readings of 50, 52 and 48 mg/dL over the past two months, self-treated. Continue current doses.",
                               "On glyburide. Log shows 47, 51 and 53 on separate days, each self-treated. No change to regimen today."),
            "oral_none": ("No glucose-lowering medication.", "Takes no medication for glucose."),
        }[v][held])
    elif dm:
        v = rng.choice(["insulin", "insulin", "lows", "severe"])
        c["notes"].append("ok " + v)
        note.append({
            "insulin": ("Uses insulin glargine 18 units nightly and lispro with meals.", "Regimen: Basaglar 22 units at bedtime plus metformin."),
            "lows": ("Takes glipizide. Lows of 50, 47 and 52 mg/dL on separate days. Glipizide was reduced in the spring and reduced again in the summer, and lows continue.",
                     "On glimepiride. Glucose of 46 and 51 on two dates. We cut the dose, then moved it to mornings only; she still had another reading of 50."),
            "severe": ("Takes glyburide. In the last year had a low of 41 mg/dL with confusion; spouse gave glucagon and called for help.",
                       "On glipizide. Found disoriented by daughter with a glucose of 38, who treated it with glucose gel."),
        }[v][held])
    else:
        note.append("Uses no diabetes medication other than insulin glargine started for steroid-related high glucose." if not held else "Taking insulin glargine 8 units nightly while on prednisone.")
    note.append("Plan: continuous glucose monitor. Patient was shown how to use it." if not held else "CGM ordered; use reviewed with patient and family.")
    c["note"], c["report"] = note, []


def cpap(rng, held, c) -> None:
    g = c["gaps"]
    test = c["ordered"] - timedelta(days=rng.randint(8, 40))
    c["visit"] = test + timedelta(days=rng.randint(2, 6)) if "cpap_eval" in g else test - timedelta(days=rng.randint(10, 60))
    after = "cpap_eval" in g
    ahi, hours = round(rng.uniform(17, 48), 1), rng.uniform(5, 7)
    sx = True
    if "cpap_study" in g:
        v = rng.choice(["mild_no_sx", "mild_no_sx", "too_low", "few_events"])
        c["notes"].append(v)
        ahi = {"mild_no_sx": round(rng.uniform(5.5, 13.5), 1), "too_low": round(rng.uniform(1.5, 4.4), 1), "few_events": round(rng.uniform(16, 19), 1)}[v]
        hours = 1.3 if v == "few_events" else hours
        sx = False
    elif rng.random() < 0.45:
        ahi = round(rng.uniform(6, 13.5), 1)
        c["notes"].append("ok mild with symptoms")
    sxs = rng.choice(["Falls asleep while reading and at red lights.", "Has hypertension, on lisinopril."] if not held
                     else ["Dozes off most afternoons; Epworth 15.", "Stroke in 2021 with good recovery."])
    nosx = "Bed partner reports loud snoring. Denies daytime sleepiness. Blood pressure 118/74, no heart disease." if not held else \
        "Snores nightly per spouse. Wakes rested and is alert through the day. No cardiac or stroke history. BP normal off medication."
    c["note"] = [("Here to review the sleep test done last week." if after else "Evaluated for possible sleep apnea.") if not held else
                 ("Post-study appointment to go over results." if after else "Referred with concern for obstructive sleep apnea."),
                 ("Loud snoring and witnessed pauses in breathing. " if sx else "") + (sxs if sx else nosx),
                 "Neck 17 inches, crowded airway.", "Plan: start CPAP." if after else "Plan: home sleep test."]
    c["report_title"] = "Home Sleep Test Report" if not held else "SLEEP LAB: PORTABLE MONITORING RESULTS"
    n = round(ahi * hours)
    c["report"] = [f"Test date: {fmt(test, held)}", f"Recording time: {hours:.1f} hours", f"Apnea-hypopnea index: {ahi} events per hour",
                   f"Total apneas and hypopneas: {n}", "Interpreted by a board-certified sleep physician."] if not held else \
        [f"Night of {fmt(test, held)}. Monitoring time {hours:.1f} h.", f"There were {n} scored respiratory events, for an AHI of {ahi}/h.",
         "Lowest saturation 84%. Read by sleep medicine."]


def oxygen(rng, held, c) -> None:
    g = c["gaps"]
    c["visit"] = c["ordered"] - timedelta(days=rng.randint(0, 20))
    cond = "COPD with worsening breathlessness." if not held else "Known emphysema, more short of breath over several weeks."
    extra = "No leg swelling. Echocardiogram normal." if not held else "Legs without edema; right heart normal on echo. Hematocrit 44%."
    rest = lambda v, o2=False: f"At rest{', on 2 LPM oxygen' if o2 else ', room air'}: SpO2 {v}%"
    ex = lambda v, o2=False: f"Walking{', on 2 LPM oxygen' if o2 else ', room air'}: SpO2 {v}%"
    if "oxy_test" in g:
        v = rng.choice(["too_high", "border_no_cond", "exercise_partial"])
        rows = {"too_high": [rest(rng.randint(90, 93))], "border_no_cond": [rest(89)],
                "exercise_partial": [rest(rng.randint(91, 94)), ex(rng.randint(83, 87))]}[v]
    else:
        v = rng.choice(["rest", "rest", "border_ok", "exercise_ok"])
        rows = {"rest": [rest(rng.randint(82, 88))], "border_ok": [rest(89)],
                "exercise_ok": [rest(rng.randint(91, 94)), ex(rng.randint(82, 87)), ex(rng.randint(92, 95), True)]}[v]
        if v == "border_ok":
            extra = rng.choice(["Pitting edema to the shins, consistent with congestive heart failure.", "Echocardiogram shows pulmonary hypertension."]
                               if not held else ["Hematocrit 58%.", "Echo: elevated pulmonary pressures, cor pulmonale."])
    c["notes"].append(v)
    sup = "oxy_tester" in g
    c["note"] = [cond, extra, "Oxygen saturation test ordered and reviewed. Home oxygen is expected to help." if not held
                 else "Oximetry ordered and results reviewed today. Expect benefit from oxygen at home."]
    c["report_title"] = "Oximetry Report" if not held else "PULSE OXIMETRY RECORD"
    by = c["supplier"] + ", delivery technician" if sup else c["clinic"] + ", respiratory therapist"
    c["report"] = [f"Date: {fmt(c['visit'], held)}", *rows, f"Performed by: {by}"]


def build(i: int, seed: int, style: str) -> Packet:
    rng = random.Random(f"{style}-{seed}-{i}")
    held = style == "heldout"
    product = ["cgm", "cpap", "oxygen"][i % 3]
    n = rng.choices([0, 1, 2, 3], [35, 35, 20, 10])[0]
    gaps: list[str] = []
    while len(gaps) < n:
        gap = rng.choice(GAPS[product] * 2 + FORM_GAPS)
        if gap not in gaps and not (gap == "same_patient" and "patient_id" in gaps) and not (gap == "patient_id" and "same_patient" in gaps):
            gaps.append(gap)
    if "order_date" in gaps and "cgm_visit" in gaps:
        gaps.remove("cgm_visit")
    near = rng.choice([None, None, "mbi_only", "npi_only", "video_visit"])
    if (near == "mbi_only" and {"patient_id", "same_patient"} & set(gaps)) or (near == "npi_only" and "practitioner_id" in gaps) \
            or (near == "video_visit" and product != "cgm"):
        near = None
    a, b = rng.sample(LAST, 2)
    fa, fb = rng.sample(FIRST, 2)
    c = {"product": product, "gaps": gaps, "near": near, "notes": [near] if near else [], "name": f"{fa} {a}", "other_name": f"{fb} {b}",
         "mbi": mbi(rng), "npi": npi(rng), "doc": rng.choice(DOCS), "clinic": rng.choice(CLINICS), "supplier": rng.choice(SUPPLIERS),
         "ordered": date(2026, 9, 1) + timedelta(days=rng.randint(0, 100)), "dob": date(1938, 1, 1) + timedelta(days=rng.randint(0, 7000)),
         "esign": rng.random() < 0.45}
    {"cgm": cgm, "cpap": cpap, "oxygen": oxygen}[product](rng, held, c)
    pages = [order_page(rng, held, c), note_page(rng, held, c), test_page(rng, held, c)]
    heavy = rng.random() < (0.6 if held else 0.3)
    return Packet(f"{style}-{i:03d}", product, sorted(gaps), c["notes"] + (["heavy fax"] if heavy else []),
                  [fax(p, rng, heavy) for p in pages if p])


def write(style: str, count: int, seed: int, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "labels.jsonl", "w", encoding="utf-8") as fh:
        for i in range(count):
            p = build(i, seed, style)
            names = []
            for k, im in enumerate(p.pages, 1):
                names.append(f"{p.id}-p{k}.png")
                im.convert("1").save(out / names[-1], optimize=True)
            fh.write(json.dumps({"id": p.id, "product": p.product, "gaps": p.gaps, "notes": p.notes, "pages": names}) + "\n")
