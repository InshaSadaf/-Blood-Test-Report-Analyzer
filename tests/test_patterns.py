"""Each rule follows the source cited in patterns.py."""
import pytest
from conftest import ROOT

from patterns import find_patterns
from report_parser import TestResult, parse_report


def r(name, value="1", unit="", status="normal", specimen="Serum"):
    return TestResult(name, value, unit, [], 1, specimen, status=status)


def titles(*results):
    return [p.title for p in find_patterns(results)]


def sugar(a1c, fasting, unit="mg/dL", *extra):
    return find_patterns([r("HbA1c", a1c, "%"), r("Glucose Fasting", fasting, unit), *extra])


@pytest.mark.parametrize("a1c, fasting, unit, title", [
    ("6.5", "126", "mg/dL", "Two blood sugar tests agree: both are in the diabetes range"),
    ("7.1", "7.9", "mmol/L", "Two blood sugar tests agree: both are in the diabetes range"),
    ("6.5", "125", "mg/dL", "Blood sugar tests do not fully agree"),
    ("5.6", "126", "mg/dL", "Blood sugar tests do not fully agree"),
    ("6.4", "100", "mg/dL", "Blood sugar is in the prediabetes range on both tests"),
    ("5.7", "99", "mg/dL", "Blood sugar is in the prediabetes range on one of two tests"),
])
def test_sugar(a1c, fasting, unit, title):
    assert [p.title for p in sugar(a1c, fasting, unit)] == [title]


def test_sugar_needs_two_understood_results():
    assert sugar("5.6", "99") == []
    assert sugar("7.1", "141", "widgets") == []
    assert titles(r("HbA1c", "7.1", "%", "high"), r("Glucose, Random", "250", "mg/dL", "high")) == []
    assert titles(r("HbA1c", "7.1", "%"), r("Estimated average glucose, fasting", "157", "mg/dL")) == []


def test_sugar_warns_when_hba1c_may_mislead():
    assert "inaccurate" not in " ".join(sugar("7.1", "141")[0].cautions)
    for other in (r("Hemoglobin", status="low"), r("Hb A2", status="high"), r("Ferritin", status="low")):
        assert "inaccurate" in sugar("7.1", "141", "mg/dL", other)[0].cautions[0]


@pytest.mark.parametrize("tsh, t4, title", [
    ("high", "low", "Results that fit an underactive thyroid"),
    ("low", "high", "Results that fit an overactive thyroid"),
    ("high", "normal", "TSH is high, but thyroid hormone is in range"),
    ("low", "normal", "TSH is low, but thyroid hormone is in range"),
    ("normal", "low", "Thyroid results that do not follow the usual pattern"),
    ("high", "high", "Thyroid results that do not follow the usual pattern"),
    ("low", "low", "Thyroid results that do not follow the usual pattern"),
])
def test_thyroid(tsh, t4, title):
    assert titles(r("TSH", status=tsh), r("Free T4", status=t4)) == [title]


def test_thyroid_details():
    assert titles(r("TSH"), r("T4, Total")) == []
    assert titles(r("TSH", status="high")) == []
    assert titles(r("TSH", status="low"), r("T4"), r("T3", status="high")) == ["Results that fit an overactive thyroid"]
    # Free T4 is used when both are printed.
    assert titles(r("TSH"), r("T4, Total", status="low"), r("FT4")) == []
    assert titles(r("TSH Receptor Antibody", status="high"), r("T4", status="low")) == []


def test_vitamins():
    low = r("Vitamin B12", status="low")
    fits = ["Low vitamin B12, with other results that fit"]
    assert titles(low, r("Homocysteine, Serum", status="high")) == fits
    assert titles(low, r("MCV", status="high")) == fits
    assert titles(low) == [] and titles(low, r("Homocysteine")) == []
    assert titles(r("Vitamin B12"), r("Homocysteine", status="high")) == []


def test_iron():
    fits = ["Low iron results, with red cell changes that fit"]
    small = r("MCV", status="low")
    assert titles(r("Ferritin", status="low"), r("Hemoglobin", status="low")) == fits
    assert titles(r("Iron", status="low"), small) == fits
    assert titles(r("Ferritin", status="low")) == [] and titles(small) == []
    assert titles(r("Ferritin"), small) == ["Small red cells, but iron results are in range"]
    assert titles(r("Ferritin", status="unknown"), small) == []
    assert titles(r("Total Iron Binding Capacity (TIBC)", status="low"), small) == []


def test_liver_or_bone():
    alp = r("Alkaline Phosphatase (ALP)", status="high")
    assert titles(alp, r("GGT", status="high")) == ["ALP and GGT are both high"]
    assert titles(alp, r("GGTP")) == ["ALP is high, but GGT is not"]
    assert titles(alp, r("GGTP"), r("ALT (SGPT)", status="high")) == []
    assert titles(alp) == [] and titles(alp, r("GGT", status="unknown")) == []


def test_kidney():
    both = ["Two kidney tests are outside the healthy range"]
    acr = r("Albumin/Creatinine Ratio", "45", "mg/g", "high", "Urine")
    assert titles(r("GFR Estimated", "59", "mL/min/1.73m2"), acr) == both
    assert titles(r("eGFR", "50", "mL/min/1.73m2"), r("Urine Protein", "Present", "", "abnormal", "Urine")) == both
    assert titles(r("eGFR", "60", "mL/min/1.73m2"), acr) == []
    assert titles(r("eGFR", "50", "mL/min/1.73m2"), r("Total Protein", status="high")) == []


def test_conflicting_repeats_are_not_used():
    assert titles(r("TSH", status="high"), r("TSH", status="normal"), r("T4", status="low")) == []


def test_every_pattern_has_what_the_reader_needs():
    for p in sugar("7.1", "141") + find_patterns([r("TSH", status="high"), r("T4", status="low")]):
        assert p.meaning and p.next_step and len(p.evidence) >= 2 and p.source_url.startswith("https://")


@pytest.mark.parametrize("name, expected", [
    ("anonymized_report.pdf", ["Two blood sugar tests agree: both are in the diabetes range",
                               "Low vitamin B12, with other results that fit"]),
    ("blood_test_report.pdf", ["Thyroid results that do not follow the usual pattern",
                               "ALP is high, but GGT is not"]),
    ("urgent_example.pdf", []),
])
def test_sample_reports(name, expected):
    assert [p.title for p in parse_report((ROOT / "data" / name).read_bytes()).patterns] == expected
