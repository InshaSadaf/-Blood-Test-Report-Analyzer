"""Turn a digital blood report PDF into structured results.

Cells are located by their position on the page. Plain text extraction glues
neighbouring columns together ("mill/mm3" + "4.50" became "mm34.50"), which
would silently change a patient's values.
"""
import io
import re
from dataclasses import asdict, dataclass, field
from typing import Optional

import pdfplumber

from flagging import judge, parse_reference, parse_value
from patterns import Pattern, find_patterns
from urgent import UrgentWarning, find_urgent

ROW_TOLERANCE = 3     # points: words this close vertically share a row
CELL_GAP = 6          # points: a wider gap starts a new cell
COLUMN_SLACK = 15     # points: cells may start slightly left of their heading
RANGE_LINE_GAP = 25   # points: max distance to a range's next line

_COLUMNS = {
    "name": r"(test|investigation|parameter)\b",
    "value": r"(results?|values?|observed)\b",
    "unit": r"units?\b",
    "reference": r".*\b(ref|reference|interval|range)\b",
}
_BLOOD_MARKERS = re.compile(
    r"h(a)?emoglobin|hematocrit|packed cell|\b(rbc|wbc|mcv|mch|mchc|esr)\b|platelet|leu[ck]ocyte|"
    r"neutrophil|lymphocyte|hba1c|glucose|blood sugar|cholesterol|triglyceride|\b(hdl|ldl|tsh)\b|"
    r"creatinine|urea|uric acid|bilirubin|\b(sgpt|sgot|alt|ast)\b|albumin|calcium|sodium|potassium|"
    r"\biron\b|ferritin|vitamin|homocysteine|\bt[34]\b", re.I)
_SIGNATURE = re.compile(r"\b(Dr|MD|M\.D|DM|DNB|Consultant|Pathologist|Biochemist|Director)\b")
_CELL_TYPES = r"(segmented )?(neutrophils|lymphocytes|monocytes|eosinophils|basophils)"


class ReportError(ValueError):
    """The upload cannot be analysed. The message is safe to show to the user."""


@dataclass
class TestResult:
    __test__ = False  # not a pytest class
    name: str
    value: str
    unit: str
    reference: list[str]
    page: int
    specimen: str = ""
    lab_flag: str = ""
    status: str = "unknown"
    category: str = ""
    note: str = ""


@dataclass
class Report:
    age: Optional[int] = None
    sex: Optional[str] = None
    results: list[TestResult] = field(default_factory=list)
    patterns: list[Pattern] = field(default_factory=list)
    urgent: list[UrgentWarning] = field(default_factory=list)
    urgent_unchecked: list[str] = field(default_factory=list)  # e.g. the unit was not recognised

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class _Cell:
    x0: float
    x1: float
    text: str


def _rows(page):
    """Yield (top, cells) for each visual row, ignoring rotated margin text."""
    upright = page.filter(lambda o: o["object_type"] != "char" or o.get("upright", True))
    words = sorted(upright.extract_words(x_tolerance=1.5), key=lambda w: w["top"])
    groups: list[list[dict]] = []
    for w in words:
        if groups and w["top"] - groups[-1][0]["top"] < ROW_TOLERANCE:
            groups[-1].append(w)
        else:
            groups.append([w])
    for group in groups:
        cells: list[_Cell] = []
        for w in sorted(group, key=lambda w: w["x0"]):
            if cells and w["x0"] - cells[-1].x1 <= CELL_GAP:
                cells[-1].text += " " + w["text"]
                cells[-1].x1 = w["x1"]
            else:
                cells.append(_Cell(w["x0"], w["x1"], w["text"]))
        yield group[0]["top"], cells


def _header(cells) -> Optional[dict[str, float]]:
    found = {}
    for cell in cells:
        for column, pattern in _COLUMNS.items():
            if column not in found and re.match(pattern, cell.text, re.I):
                found[column] = cell.x0
                break
    return found if len(found) == len(_COLUMNS) else None


def _split_flag(text: str) -> tuple[str, str]:
    """Separate the lab's high/low mark from the value: 'H 168.0' -> ('H', '168.0')."""
    m = re.fullmatch(r"(H|L|High|Low)\s+(.+)", text)
    if m:
        return m[1][0], m[2]
    m = re.fullmatch(r"(.*\d)\s*(H|L|High|Low)", text)
    return (m[2][0], m[1]) if m else ("", text)


def _table_row(cells, columns) -> dict[str, str]:
    row = {column: [] for column in columns}
    for cell in cells:
        starts = {c: x for c, x in columns.items() if x - COLUMN_SLACK <= cell.x0}
        row[max(starts, key=starts.get) if starts else "name"].append(cell.text)
    return {column: " ".join(texts) for column, texts in row.items()}


def _is_result(row) -> bool:
    """Reject signature blocks and disclaimers that happen to line up with the columns."""
    if re.search(r"\d", row["value"]) and parse_value(_split_flag(row["value"])[1]) is not None:
        return True
    return not (_SIGNATURE.search(row["name"] + " " + row["value"]) or " " in row["unit"])


def _two_tests(cells) -> bool:
    """Name, value, unit, range, then a second value, unit and range."""
    return (len(cells) == 7 and parse_value(cells[1].text) is not None
            and parse_value(cells[4].text) is not None
            and parse_reference([cells[3].text]) is not None
            and parse_reference([cells[6].text]) is not None)


def _make(name, value, unit, reference, page, specimen) -> TestResult:
    flag, value = _split_flag(value)
    if re.fullmatch(_CELL_TYPES, name, re.I) and unit != "%":
        name += " (absolute)"
    return TestResult(name, value, unit, [reference] if reference else [], page, specimen, flag)


def _parse_page(page, number: int, report: Report) -> None:
    columns, specimen, last, last_top = None, "", None, 0.0
    for top, cells in _rows(page):
        line = " ".join(c.text for c in cells)
        header = _header(cells)
        if header:
            columns, last = header, None
            continue
        if columns is None:  # patient details above the table
            if report.sex is None and (m := re.search(r"\b(male|female)\b", line, re.I)):
                report.sex = m[1].lower()
            if report.age is None and (m := re.search(r"\b(\d{1,3})\s*(?:Y|Yrs?|Years?)\b", line, re.I)):
                report.age = int(m[1])
            if m := re.search(r"Sample Type\s*:\s*(.+)", line):
                specimen = m[1].strip()
            continue
        if "|" in line or "---" in line:  # explanatory tables drawn with characters
            continue
        if _two_tests(cells):
            t = [c.text for c in cells]
            report.results += [_make(t[0], t[1], t[2], t[3], number, specimen),
                               _make(t[0], t[4], t[5], t[6], number, specimen)]
            last = None
            continue

        row = _table_row(cells, columns)
        name_cells = [c for c in cells if c.x0 < columns["value"] - COLUMN_SLACK]
        is_prose = any(c.x1 > columns["value"] for c in name_cells)
        if is_prose:
            last = None
        elif row["name"] and row["value"]:
            if row["name"].strip(" :").lower() == "interpretation" or not _is_result(row):
                last = None
                continue
            last = _make(row["name"], row["value"], row["unit"], row["reference"], number, specimen)
            last_top = top
            report.results.append(last)
        elif re.search(r"\d|:$", row["reference"]) and not row["value"] and not row["unit"] \
                and last and top - last_top <= RANGE_LINE_GAP:
            last.reference.append(row["reference"])
            last_top = top


def parse_report(data: bytes) -> Report:
    """Extract and flag every result, or raise ReportError with a clear reason."""
    if b"%PDF-" not in data[:1024]:
        raise ReportError("This file is not a PDF.")
    report = Report()
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            has_text = False
            for number, page in enumerate(pdf.pages, 1):
                has_text = has_text or bool(page.chars)
                _parse_page(page, number, report)
                page.close()
    except Exception as exc:
        raise ReportError("This PDF could not be opened. It may be damaged or password-protected.") from exc
    if not has_text:
        raise ReportError("This PDF has no readable text. Scanned reports are not supported yet.")
    if not any(_BLOOD_MARKERS.search(r.name) and "urine" not in r.specimen.lower() for r in report.results):
        raise ReportError("No blood test results were found. Either this is not a blood report, "
                          "or its layout is not supported yet.")
    for r in report.results:
        verdict = judge(r.name, r.value, r.reference, r.lab_flag, report.age, report.sex)
        r.status, r.category, r.note = verdict.status, verdict.category, verdict.note
    report.patterns = find_patterns(report.results)
    report.urgent, report.urgent_unchecked = find_urgent(report.results, report.age)
    return report
