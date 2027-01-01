"""Expected values were checked against the rendered PDF pages."""
import pytest
from conftest import ROOT

from report_parser import ReportError, parse_report


@pytest.fixture(scope="module")
def anonymized():
    return parse_report((ROOT / "data/anonymized_report.pdf").read_bytes())


@pytest.fixture(scope="module")
def lal():
    return parse_report((ROOT / "data/blood_test_report.pdf").read_bytes())


def flagged(report):
    return {r.name: (r.value, r.status) for r in report.results if r.status not in ("normal", "unknown")}


def test_anonymized(anonymized):
    assert (anonymized.age, anonymized.sex, len(anonymized.results)) == (41, "male", 90)
    assert flagged(anonymized) == {
        "WBC Count": ("10570", "high"), "Neutrophils (absolute)": ("7716", "high"),
        "Lymphocytes": ("19", "low"), "MPV": ("14.00", "high"), "Triglyceride": ("168.0", "high"),
        "Direct LDL": ("100.39", "high"), "Fasting Blood Sugar": ("141.0", "high"),
        "HbA1c": ("7.10", "high"), "Homocysteine, Serum": ("23.86", "high"), "Urea": ("18.0", "low"),
        "Blood Urea Nitrogen": ("8.41", "low"), "25(OH) Vitamin D": ("8.98", "low"),
        "Vitamin B12": ("< 148", "low"), "IgE": ("492.30", "high"), "Hb A": ("84.4", "low"),
        "Urine Glucose": ("Present (+)", "abnormal"),
    }


def test_lal(lal):
    assert (lal.age, lal.sex, len(lal.results)) == (30, "male", 57)
    assert flagged(lal) == {
        "Basophils (absolute)": ("0.00", "low"), "AST (SGOT)": ("11.0", "low"),
        "Alkaline Phosphatase (ALP)": ("150.00", "high"), "Bilirubin Total": ("0.20", "low"),
        "Calcium, Total": ("8.00", "low"), "T3, Total": ("2.00", "high"), "T4, Total": ("4.00", "low"),
    }


def test_units_do_not_leak_into_values(lal):
    rbc = next(r for r in lal.results if r.name == "RBC Count")
    assert (rbc.value, rbc.unit, rbc.reference) == ("4.50", "mill/mm3", ["4.50 - 5.50"])


def test_no_signatures_or_names_in_results(anonymized, lal):
    text = str(anonymized.results + lal.results)
    for word in ("Dr.", "Pathology", "SAMPLE PATIENT", "Sample Patient", "Example", "000000000", "DUMMY", "439854467"):
        assert word not in text


@pytest.mark.parametrize("data, message", [
    (b"chocolate cake recipe", "not a PDF"),
    (b"%PDF-1.4 broken", "could not be opened"),
])
def test_bad_files(data, message):
    with pytest.raises(ReportError, match=message):
        parse_report(data)
