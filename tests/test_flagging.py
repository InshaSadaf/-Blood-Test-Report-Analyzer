import pytest

from flagging import judge, parse_reference

LIPID = ["Normal : <150", "Borderline : 150-199", "High : 200-499"]
HBA1C = ["For Screening:", "Diabetes: >6.5%", "Pre-Diabetes: 5.7% -", "6.4%", "Non-Diabetes: < 5.7%",
         "For Diabetic Patient:", "Good Control : 6.0-7.0 %"]
VIT_D = ["Deficiency : <10", "Insufficiency : 10 - 30", "Sufficiency : 30 - 100", "Toxicity : >100"]
HDL = ["Low: <40.0", "High: >60.0"]
BY_SEX = ["Male: 13.0 - 17.0", "Female: 12.0 - 15.0"]


@pytest.mark.parametrize("value, reference, status", [
    ("14.5", ["13.0 - 16.5"], "normal"),
    ("7.1", ["13.0 - 16.5"], "low"),
    ("13.0", ["13.0 - 16.5"], "normal"),
    ("16.5", ["13.0 - 16.5"], "normal"),
    ("16.6", ["13.0 - 16.5"], "high"),
    ("1,50,000", ["150000 - 410000"], "normal"),
    ("5.0", ["Up to 5.0"], "normal"),
    ("5.1", ["Up to 5.0"], "high"),
    ("200", ["<200"], "high"),
    ("59", [">59"], "low"),
    ("< 148", ["187 - 833"], "low"),
    ("< 200", ["187 - 833"], "unknown"),
    ("> 900", ["187 - 833"], "high"),
    ("149", LIPID, "normal"),
    ("199.5", LIPID, "high"),   # falls in the gap between printed bands
    ("5.0", HBA1C, "normal"),
    ("6.0", HBA1C, "high"),
    ("6.5", HBA1C, "high"),
    ("8.98", VIT_D, "low"),
    ("50", VIT_D, "normal"),
    ("120", VIT_D, "high"),
    ("Absent", ["Absent"], "normal"),
    ("Nil", ["0 - 2"], "normal"),
    ("Present (+)", ["Absent"], "abnormal"),
    ("1-2", ["Absent"], "unknown"),
    ("10", [], "unknown"),
    ("10", ["see note 4"], "unknown"),
])
def test_status(value, reference, status):
    assert judge("Test", value, reference).status == status


def test_exactly_6_5_is_the_diabetes_category():
    assert judge("HbA1c", "6.5", HBA1C).category == "Diabetes"


@pytest.mark.parametrize("value, status", [("35", "low"), ("50", "normal"), ("75", "normal")])
def test_high_hdl_is_not_a_problem(value, status):
    assert judge("HDL Cholesterol", value, HDL).status == status


@pytest.mark.parametrize("sex, status", [("male", "low"), ("female", "normal"), (None, "unknown")])
def test_range_by_sex(sex, status):
    assert judge("Hemoglobin", "12.5", BY_SEX, sex=sex).status == status


@pytest.mark.parametrize("age, status", [(41, "low"), (8, "normal"), (None, "unknown")])
def test_range_by_age(age, status):
    ref = ["Children : >16", "Adult : 20 - 50"]
    assert judge("Transferrin Saturation", "18", ref, age=age).status == status


def test_disagreement_with_the_lab_is_not_hidden():
    verdict = judge("Iron", "100", ["49 - 181"], lab_flag="H")
    assert verdict.status == "unknown" and "lab marked" in verdict.note


def test_lab_mark_is_used_when_the_range_is_unreadable():
    assert judge("Iron", "300", ["see note 4"], lab_flag="H").status == "high"


def test_partly_understood_ranges_are_refused():
    assert parse_reference(["Normal : <150", "consult chart"]) is None
