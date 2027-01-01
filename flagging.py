"""Decide whether a result is normal, using only the range printed on the report.

No AI is involved here. When the printed range cannot settle the question, the
status is "unknown" rather than a guess.
"""
import re
from dataclasses import dataclass
from typing import Optional

NORMAL, LOW, HIGH, ABNORMAL, UNKNOWN = "normal", "low", "high", "abnormal", "unknown"

_NUM = r"\d[\d,]*(?:\.\d+)?|\.\d+"
_NORMAL_LABELS = {
    "normal", "desirable", "optimal", "sufficiency", "sufficient", "non diabetes",
    "non diabetic", "non reactive", "negative",
}
_ABSENT_WORDS = {"absent", "nil", "negative", "not detected", "none", "non reactive"}


@dataclass(frozen=True)
class Band:
    """One line of a reference range, e.g. 'Borderline High : 200-239'."""
    low: Optional[float] = None
    high: Optional[float] = None
    low_inclusive: bool = True
    high_inclusive: bool = True
    label: str = ""

    def contains(self, v: float) -> bool:
        if self.low is not None and (v < self.low or (v == self.low and not self.low_inclusive)):
            return False
        if self.high is not None and (v > self.high or (v == self.high and not self.high_inclusive)):
            return False
        return True


@dataclass(frozen=True)
class Verdict:
    status: str
    category: str = ""  # the lab's own wording for the matched band, e.g. "Deficiency"
    note: str = ""


def to_number(text: str) -> float:
    return float(text.replace(",", ""))


def parse_value(text: str):
    """Return (comparator, number), or None when the result is not numeric."""
    m = re.fullmatch(rf"(<=|>=|<|>|≤|≥)?\s*({_NUM})\s*%?", text.strip())
    return ((m[1] or "")[:1].replace("≤", "<").replace("≥", ">"), to_number(m[2])) if m else None


def _clean(text: str) -> str:
    return re.sub(r"[\s\-]+", " ", text).strip(" .:").lower()


def _parse_band(text: str) -> Optional[Band]:
    text = text.replace("–", "-").replace("—", "-").replace("%", "").strip()
    label = ""
    if not re.match(r"up\s*to\b", text, re.I):
        m = re.match(r"([A-Za-z][^:<>=≤≥\d]*?)\s*:?\s*(?=[<>=≤≥\d]|up\s*to\b)", text, re.I)
        if m:
            label, text = m[1].strip(), text[m.end():].strip()
    m = re.fullmatch(rf"({_NUM})\s*(?:-|to)\s*({_NUM})", text, re.I)
    if m:
        low, high = to_number(m[1]), to_number(m[2])
        return Band(low, high, label=label) if low <= high else None
    m = re.fullmatch(rf"(<=|>=|<|>|≤|≥|=|up\s*to)\s*({_NUM})", text, re.I)
    if not m:
        return None
    op, n = m[1].lower(), to_number(m[2])
    if op in ("<", "<=", "≤") or op.startswith("up"):
        return Band(high=n, high_inclusive=op != "<", label=label)
    # A lone "=190" is how some PDFs garble "≥190", but only "Very High" makes that safe.
    if op == "=" and "high" not in label.lower():
        return None
    return Band(low=n, low_inclusive=op != ">", label=label)


def parse_reference(lines: list[str]) -> Optional[list[Band]]:
    """Parse the printed range. Returns None if any part of it is not understood."""
    merged: list[str] = []
    for line in (l.strip() for l in lines):
        if not line:
            continue
        wraps = merged and re.match(r"[<>=≤≥\d]", line) and re.search(r"[-–:]\s*$", merged[-1])
        if wraps:
            merged[-1] += " " + line
        else:
            merged.append(line)

    bands: list[Band] = []
    for line in merged:
        if re.fullmatch(r"for\b.*:", line, re.I):
            if bands:  # e.g. "For Diabetic Patient:" after "For Screening:"
                break
            continue
        band = _parse_band(line)
        if band is None:
            return None
        bands.append(band)
    return bands or None


def _demographic(label: str):
    words = set(re.findall(r"[a-z]+", label.lower()))
    sex = "female" if words & {"female", "females", "women", "woman"} else (
        "male" if words & {"male", "males", "men", "man"} else None)
    group = "child" if words & {"child", "children"} else (
        "adult" if words & {"adult", "adults"} else None)
    return sex, group


def _for_patient(bands: list[Band], age: Optional[int], sex: Optional[str]) -> Optional[list[Band]]:
    """Pick the band for this patient when a range is split by age or sex."""
    if not any(any(_demographic(b.label)) for b in bands):
        return bands
    group = None if age is None else ("child" if age < 18 else "adult")
    fits = []
    for b in bands:
        b_sex, b_group = _demographic(b.label)
        if (b_sex and sex is None) or (b_group and group is None):
            return None
        if (b_sex in (None, sex)) and (b_group in (None, group)):
            fits.append(b)
    return [Band(fits[0].low, fits[0].high, fits[0].low_inclusive, fits[0].high_inclusive)] \
        if len(fits) == 1 else None


def _against_range(op: str, v: float, band: Band) -> str:
    if op == "<":  # the true value is somewhere below v
        if band.low is not None and v <= band.low:
            return LOW
        fits = (band.low is None or band.low <= 0) and (band.high is None or v <= band.high)
        return NORMAL if fits else UNKNOWN
    if op == ">":
        if band.high is not None and v >= band.high:
            return HIGH
        fits = band.high is None and (band.low is None or v >= band.low)
        return NORMAL if fits else UNKNOWN
    if band.contains(v):
        return NORMAL
    return LOW if band.low is not None and v <= band.low else HIGH


def _against_bands(v: float, bands: list[Band]) -> Verdict:
    normal = [b for b in bands if _clean(b.label) in _NORMAL_LABELS]
    hit = next((b for b in bands if b.contains(v)), None)
    if not normal:
        # Only the abnormal zones are listed, e.g. HDL "Low: <40, High: >60".
        directions = [LOW if "low" in b.label.lower() else HIGH if "high" in b.label.lower() else None
                      for b in bands]
        if None in directions:
            return Verdict(UNKNOWN, note="Range categories not recognised")
        return Verdict(directions[bands.index(hit)], hit.label) if hit else Verdict(NORMAL)
    if hit is None:
        # Printed bands leave small gaps (129 to 130) and edges (">6.5" and exactly 6.5).
        hit = next((b for b in bands if v in (b.low, b.high)), None)
    if hit is None:
        below = [b for b in bands if b.low is not None and b.low <= v]
        hit = max(below, key=lambda b: b.low, default=None)
    if hit is None:
        return Verdict(UNKNOWN, note="Value falls outside every printed category")
    if hit in normal:
        return Verdict(NORMAL, hit.label)
    ref = normal[0]
    is_high = ref.high is not None and (hit.low is not None and hit.low >= ref.high)
    is_low = ref.low is not None and (hit.high is not None and hit.high <= ref.low)
    return Verdict(HIGH if is_high else LOW if is_low else ABNORMAL, hit.label)


def _compute(name, value, reference, age, sex) -> Verdict:
    if not reference:
        return Verdict(UNKNOWN, note="No reference range printed")
    parsed = parse_value(value)
    bands = parse_reference(reference)

    if bands is None:  # a worded range such as "Absent"
        expected, actual = _clean(" ".join(reference)), _clean(value)
        if not re.search(r"[a-z]", expected):
            return Verdict(UNKNOWN, note="Reference range not understood")
        if actual == expected or (expected in _ABSENT_WORDS and actual in _ABSENT_WORDS):
            return Verdict(NORMAL)
        if expected in _ABSENT_WORDS and re.match(r"(present|positive|reactive|detected|trace)\b|\++$", actual):
            return Verdict(ABNORMAL)
        return Verdict(UNKNOWN, note="Cannot be compared with the printed range")

    if parsed is None:
        if _clean(value) not in {"nil", "absent"}:
            return Verdict(UNKNOWN, note="Result is not a number")
        parsed = ("", 0.0)
    bands = _for_patient(bands, age, sex)
    if bands is None:
        return Verdict(UNKNOWN, note="Range depends on age or sex, which could not be matched")
    op, v = parsed
    if len(bands) == 1:
        status = _against_range(op, v, bands[0])
        return Verdict(status, note="" if status != UNKNOWN else "Result is only a limit, not an exact value")
    if op:
        return Verdict(UNKNOWN, note="Result is only a limit, not an exact value")
    verdict = _against_bands(v, bands)
    if verdict.status == HIGH and re.search(r"\bhdl\b", name, re.I) and "ratio" not in name.lower():
        return Verdict(NORMAL, verdict.category)  # high HDL is favourable
    return verdict


def judge(name: str, value: str, reference: list[str], lab_flag: str = "",
          age: Optional[int] = None, sex: Optional[str] = None) -> Verdict:
    """Compare a result with its printed range, cross-checked with the lab's own H/L mark."""
    verdict = _compute(name, value, reference, age, sex)
    lab = {"H": HIGH, "L": LOW}.get(lab_flag)
    if lab is None or verdict.status == lab:
        return verdict
    if verdict.status in (UNKNOWN, ABNORMAL):
        return Verdict(lab, verdict.category, "Status taken from the lab's own mark")
    return Verdict(UNKNOWN, verdict.category,
                   f"The lab marked this {lab}, but the printed range suggests {verdict.status}")
