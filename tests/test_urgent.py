"""Limits are from RCPath G158 v2 (May 2026); see urgent.py."""
import pytest
from conftest import ROOT

from report_parser import TestResult, parse_report
from urgent import NOW, SOON, find_urgent


def result(name, value, unit="", ref=(), specimen="Serum", status="unknown"):
    return TestResult(name, value, unit, list(ref), 1, specimen, status=status)


def level(*args, age=40, **kwargs):
    warnings, _ = find_urgent([result(*args, **kwargs)], age)
    return warnings[0].level if warnings else None


@pytest.mark.parametrize("name, value, unit, expected", [
    ("Potassium (K+)", "6.5", "mmol/L", NOW), ("Potassium", "6.4", "mEq/L", None),
    ("Potassium", "2.5", "mEq/L", NOW), ("Potassium", "2.6", "mEq/L", None),
    ("Sodium", "120", "mEq/L", NOW), ("Sodium", "121", "mEq/L", None), ("Sodium", "160", "mmol/L", NOW),
    ("Glucose Fasting", "451", "mg/dL", NOW), ("Glucose Fasting", "449", "mg/dL", None),
    ("Fasting Blood Sugar", "45", "mg/dL", NOW), ("Fasting Blood Sugar", "46", "mg/dL", None),
    ("Calcium, Total", "6.0", "mg/dL", NOW), ("Calcium, Total", "6.1", "mg/dL", None),
    ("Calcium, Total", "14.1", "mg/dL", NOW), ("Calcium, Total", "14.0", "mg/dL", None),
    ("Creatinine, Serum", "4.01", "mg/dL", NOW), ("Creatinine, Serum", "4.0", "mg/dL", None),
    ("Creatinine", "354", "µmol/L", NOW),
    ("Urea", "181", "mg/dL", NOW), ("Urea", "180", "mg/dL", None),
    ("Blood Urea Nitrogen", "85", "mg/dL", NOW), ("Blood Urea Nitrogen", "84", "mg/dL", None),
    ("Magnesium", "0.9", "mg/dL", SOON), ("Magnesium", "1.0", "mg/dL", None),
    ("Phosphorus", "0.9", "mg/dL", SOON), ("Phosphorus", "1.0", "mg/dL", None),
    ("Bicarbonate", "10", "mmol/L", NOW), ("Triglycerides", "2700", "mg/dL", NOW),
    ("CPK", "5000", "U/L", NOW), ("C-Reactive Protein", "30", "mg/dL", NOW),
    ("Hemoglobin", "6.9", "g/dL", NOW), ("Haemoglobin (Hb)", "7.0", "gm/dL", None),
    ("Hemoglobin", "19.1", "g/dL", SOON), ("Hb", "69", "g/L", NOW),
    ("Platelet Count", "29000", "/cmm", NOW), ("Platelet Count", "30", "thou/mm3", None),
    ("Platelet Count", "0.29", "lakhs/cumm", NOW), ("Platelet Count", "1001", "10^3/µL", SOON),
    ("Neutrophils (absolute)", "0.49", "x10^9/L", NOW), ("Absolute Neutrophil Count", "500", "cells/cumm", None),
    ("Lymphocytes (absolute)", "51", "10³/µL", SOON),
    ("INR", "5.1", "", NOW), ("INR", "5.0", "", None),
])
def test_limits(name, value, unit, expected):
    assert level(name, value, unit) == expected


@pytest.mark.parametrize("name, value, unit, adult, child", [
    ("Sodium", "130", "mmol/L", None, NOW), ("Glucose", "15", "mmol/L", None, NOW),
    ("Urea", "10", "mmol/L", None, NOW), ("Creatinine", "200", "µmol/L", None, NOW),
])
def test_child_limits(name, value, unit, adult, child):
    assert level(name, value, unit, age=16) == adult
    assert level(name, value, unit, age=15) == child


@pytest.mark.parametrize("value, expected", [("< 20", NOW), ("> 20", None), ("< 200", None), ("> 600", NOW)])
def test_results_printed_as_a_limit(value, expected):
    assert level("Glucose", value, "mg/dL") == expected


def test_multiples_of_the_printed_range():
    assert level("SGPT", "750", "U/L", ref=["0 - 50"]) == NOW
    assert level("SGPT", "749", "U/L", ref=["0 - 50"]) is None
    assert level("Lipase", "300", "U/L", ref=["<60"]) == NOW


@pytest.mark.parametrize("value, expected", [
    ("Malarial parasite is not detected.", None), ("Negative", None), ("Not seen", None),
    ("Plasmodium vivax detected", NOW), ("Positive", NOW)])
def test_malaria(value, expected):
    assert level("Malaria Parasites", value) == expected


def test_troponin():
    assert level("Troponin I", "90", "ng/L", status="high") == NOW
    assert level("Troponin I", "3", "ng/L", status="normal") is None
    assert find_urgent([result("Troponin I", "90", "ng/L")])[1] == ["Troponin I"]


def test_neutrophils_worked_out_from_a_percentage():
    wbc = result("WBC Count", "2000", "/cmm")
    assert find_urgent([wbc, result("Neutrophils", "20", "%")])[0][0].level == NOW
    assert find_urgent([wbc, result("Neutrophils", "30", "%")])[0] == []


@pytest.mark.parametrize("name, unit, specimen", [
    ("Sodium", "mmol/L", "Urine"), ("Urine Glucose", "mg/dL", "Serum"), ("Glucose", "mg/dL", "CSF"),
    ("Hb A2", "%", "Blood"), ("Hemoglobin A1c", "%", "Blood"), ("Mean Corpuscular Hemoglobin", "pg", "Blood"),
    ("Mean Blood Glucose", "mg/dL", "Blood"), ("BUN/Creatinine Ratio", "", "Serum"),
    ("Creatinine Clearance", "mL/min", "Serum"), ("Ionized Calcium", "mmol/L", "Serum"),
    ("Mean Platelet Volume", "fL", "Blood"), ("Neutrophils", "%", "Blood"),
])
def test_other_tests_are_not_confused(name, unit, specimen):
    assert find_urgent([result(name, "1", unit, specimen=specimen)]) == ([], [])


def test_unknown_units_are_reported_not_guessed():
    warnings, unchecked = find_urgent([result("Potassium", "9", "widgets"), result("Hemoglobin", "3", "")])
    assert warnings == [] and unchecked == ["Potassium", "Hemoglobin"]


def test_reason_uses_the_printed_unit():
    warning = find_urgent([result("Glucose", "500", "mg/dL")])[0][0]
    assert warning.reason == "Glucose is at or above the urgent limit of 450 mg/dL."


@pytest.mark.parametrize("name", ["anonymized_report.pdf", "blood_test_report.pdf"])
def test_sample_reports_have_no_urgent_results(name):
    report = parse_report((ROOT / "data" / name).read_bytes())
    assert report.urgent == [] and report.urgent_unchecked == []


def test_urgent_example():
    report = parse_report((ROOT / "data/urgent_example.pdf").read_bytes())
    assert [(w.test, w.level) for w in report.urgent] == [
        ("Hemoglobin", NOW), ("Platelet Count", NOW), ("Potassium", NOW), ("Glucose, Random", NOW),
        ("Magnesium", SOON)]
