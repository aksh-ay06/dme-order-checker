"""What the reader model is asked to copy off the pages. It reports facts and never judges coverage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Visit(BaseModel):
    date: str | None = Field(description="Visit date, YYYY-MM-DD")
    kind: Literal["in_person", "video", "phone_or_message", "not_stated"]


class OxygenTest(BaseModel):
    condition: Literal["rest", "exercise", "sleep", "not_stated"]
    on_oxygen: bool = Field(description="True only if the reading was taken while the patient was receiving oxygen")
    spo2: float | None = Field(description="Oxygen saturation, percent")
    pao2: float | None = Field(description="Arterial PO2, mm Hg")
    done_by_supplier: bool = Field(description="True if the equipment supplier performed the test")


class Quote(BaseModel):
    topic: Literal["patient", "order_date", "item", "practitioner", "signature", "diagnosis", "treatment",
                   "low_glucose", "visit", "sleep_study", "symptoms", "oxygen_test", "oxygen_condition"]
    page: int
    text: str = Field(description="Short text copied exactly from the page, 20 words at most")


class Facts(BaseModel):
    product: Literal["cgm", "cpap", "oxygen", "other"]
    order_patient_name: str | None
    order_mbi: str | None
    order_date: str | None = Field(description="Date of the order itself, YYYY-MM-DD. Not the fax or signature date")
    item_description: str | None
    practitioner_name: str | None = Field(description="Ordering practitioner printed on the order form")
    practitioner_npi: str | None
    signature: Literal["handwritten", "electronic", "stamp_or_on_file", "none"]
    chart_patient_name: str | None = Field(description="Patient name on the chart note or test report")
    visits: list[Visit] = Field(description="Every visit with the treating practitioner that the records document")
    diabetes_diagnosis: bool
    insulin_treated: bool = Field(description="True only if the patient currently takes insulin")
    low_glucose_events_under_54: int = Field(description="Number of separate events with glucose below 54 mg/dL")
    treatment_adjustments_for_lows: int = Field(description="Number of documented medication or plan changes made because of low glucose")
    severe_low_needing_help: bool = Field(description="A low below 54 mg/dL with altered state, treated with another person's help")
    sleep_test_date: str | None
    ahi: float | None = Field(description="AHI or RDI, events per hour")
    sleep_events_total: int | None
    apnea_symptoms_or_conditions: list[Literal["daytime_sleepiness", "impaired_cognition", "mood_disorder", "insomnia",
                                               "hypertension", "ischemic_heart_disease", "stroke"]] = Field(
        description="Only those the records say the patient has")
    oxygen_tests: list[OxygenTest]
    edema_suggesting_heart_failure: bool
    pulmonary_hypertension_or_cor_pulmonale: bool
    hematocrit_percent: float | None
    quotes: list[Quote]
