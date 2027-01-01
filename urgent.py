"""Find results that may need urgent medical attention. No AI is involved.

Limits come from the Royal College of Pathologists, "The communication of critical
and unexpected pathology results" (G158, version 2, May 2026), appendices A and B:
https://www.rcpath.org/asset/BB86B370-1545-4C5A-B5826A2C431934F5/

They are the points at which UK laboratories are advised to contact a clinician. They
are not the printed reference range, and a result inside them is not proven safe.
"""
import re
from dataclasses import dataclass
from typing import Optional

from flagging import parse_reference, parse_value

NOW, SOON = "now", "within_24_hours"
ACTIONS = {
    NOW: "Contact a doctor or go to an emergency department now, even if you feel well. "
         "In an emergency call your local number (112 in India). A repeat test may be needed to confirm this result.",
    SOON: "Contact a doctor within 24 hours, or sooner if you feel unwell.",
}


@dataclass(frozen=True)
class UrgentWarning:
    test: str
    value: str
    unit: str
    level: str
    reason: str
    action: str


@dataclass(frozen=True)
class Rule:
    """Limits are (operator, number, level), strictest first, in the rule's own unit."""
    label: str
    pattern: str
    unit: str
    factors: dict  # printed unit -> multiplier that converts it to `unit`
    limits: tuple
    child_limits: tuple = ()  # replaces `limits` under 16, where the guidance gives one


def _per_mg_dl(factor, **other):
    return {"mmol/l": 1, "mg/dl": factor, "mg%": factor, **other}


_ION = {"mmol/l": 1, "meq/l": 1}
_ENZYME = {"u/l": 1, "iu/l": 1}
_COUNT = {
    **dict.fromkeys(("/cmm", "/cumm", "/mm3", "/ul", "cells/cmm", "cells/cumm", "cells/mm3", "cells/ul"), 0.001),
    **dict.fromkeys(("10^9/l", "10^3/ul", "10^3/mm3", "10^3/cmm", "10^3/cumm", "k/ul", "k/mm3", "thou/mm3", "thou/ul",
                     "thousand/ul", "thousand/mm3", "thousand/cumm"), 1),
    **dict.fromkeys(("lakh/cmm", "lakh/cumm", "lakh/mm3", "lakh/ul", "lakhs/cmm", "lakhs/cumm", "lakhs/mm3",
                     "lakhs/ul"), 100),
}
_NOT_VARIANT = r"\b(?!\s*[-:]?\s*(?:a|c|d|e|f|s)\d?c?\b)"  # not "Hb A2" or "Hemoglobin A1c"

RULES = (
    Rule("Sodium", r"\bsodium\b", "mmol/L", _ION, (("<=", 120, NOW), (">=", 160, NOW)),
         (("<=", 130, NOW), (">=", 160, NOW))),
    Rule("Potassium", r"\bpotassium\b", "mmol/L", _ION, (("<=", 2.5, NOW), (">=", 6.5, NOW))),
    Rule("Urea nitrogen", r"\burea nitrogen\b|\bbun\b", "mmol/L", _per_mg_dl(1 / 2.801), ((">=", 30, NOW),),
         ((">=", 10, NOW),)),
    Rule("Urea", r"\burea\b", "mmol/L", _per_mg_dl(1 / 6.006), ((">=", 30, NOW),), ((">=", 10, NOW),)),
    Rule("Creatinine", r"\bcreatinine\b", "µmol/L", {"umol/l": 1, "mg/dl": 88.42, "mg%": 88.42},
         ((">=", 354, NOW),), ((">=", 200, NOW),)),
    Rule("Glucose", r"\bglucose\b|\bblood sugar\b|\b(?:fbs|rbs|ppbs)\b", "mmol/L", _per_mg_dl(1 / 18.016),
         (("<=", 2.5, NOW), (">=", 25, NOW)), (("<=", 2.5, NOW), (">=", 15, NOW))),
    # The guidance uses albumin-adjusted calcium; most reports print total calcium.
    Rule("Calcium", r"\bcalcium\b", "mmol/L", _per_mg_dl(1 / 4.008, **{"meq/l": 0.5}),
         (("<=", 1.5, NOW), (">=", 3.5, NOW))),
    Rule("Magnesium", r"\bmagnesium\b", "mmol/L", _per_mg_dl(1 / 2.431, **{"meq/l": 0.5}), (("<=", 0.4, SOON),)),
    Rule("Phosphate", r"\bphosph(?:orus|ate)\b", "mmol/L", _per_mg_dl(1 / 3.097), (("<=", 0.3, SOON),)),
    Rule("Bicarbonate", r"\bbicarbonate\b|\bhco3\b|\btotal co2\b", "mmol/L", _ION, (("<=", 10, NOW),)),
    Rule("Triglyceride level", r"\btriglycerides?\b", "mmol/L", _per_mg_dl(1 / 88.57), ((">=", 30, NOW),)),
    Rule("Creatine kinase", r"\bcreatine (?:phospho)?kinase\b|\bcpk\b|\bck\b", "U/L", _ENZYME, ((">=", 5000, NOW),)),
    Rule("CRP", r"\bc[- ]reactive protein\b|\bcrp\b", "mg/L", {"mg/l": 1, "mg/dl": 10}, ((">=", 300, NOW),)),
    Rule("Hemoglobin", rf"^(?:total )?(?:ha?emoglobin|hb|hgb){_NOT_VARIANT}", "g/L",
         {"g/l": 1, "g/dl": 10, "gm/dl": 10, "g%": 10, "gm%": 10}, (("<", 70, NOW), (">", 190, SOON))),
    Rule("Neutrophil count", r"\bneutrophils?\b", "x10^9/L", _COUNT, (("<", 0.5, NOW), (">", 50, NOW))),
    Rule("Lymphocyte count", r"\blymphocytes?\b", "x10^9/L", _COUNT, ((">", 50, SOON),)),
    Rule("Platelet count", r"\bplatelets? count\b|^platelets?$|^plt\b", "x10^9/L", _COUNT,
         (("<", 30, NOW), (">", 1000, SOON))),
    Rule("INR", r"\binr\b|international normali[sz]ed ratio", "", {"": 1, "ratio": 1}, ((">", 5, NOW),)),
)
# Limits set as a multiple of the upper end of the printed range.
_MULTIPLES = (
    ("AST", r"\bast\b|\bsgot\b|\baspartate\b", 15),
    ("ALT", r"\balt\b|\bsgpt\b|\balanine\b", 15),
    ("Amylase", r"\bamylase\b", 5),
    ("Lipase", r"\blipase\b", 5),
)
_OTHER_SPECIMEN = re.compile(r"\burin|\bcsf\b|cerebrospinal|\bfluid\b|\bstool\b|\bsweat\b", re.I)
_OTHER_TEST = re.compile(
    r"\bratio\b(?<!normalized ratio)(?<!normalised ratio)|\bmean\b|\baverage\b|\bestimated\b|\bclearance\b|\begfr\b|"
    r"\bioni[sz]ed\b|\bfree\b|\bck[- ]?mb\b|\bmb\b|\bantibod", re.I)
_WORDS = {"<": "below", "<=": "at or below", ">": "above", ">=": "at or above"}


def _unit(text: str) -> str:
    text = re.sub(r"\s+", "", text).lower().replace("µ", "u").replace("μ", "u").replace("³", "3").replace("⁹", "^9")
    text = text.replace("mcl", "ul").replace("microl", "ul").replace("micromol", "umol").replace("cu.mm", "cumm")
    text = re.sub(r"^[x*]?10[\^*]?([39])/", r"10^\1/", text)
    return text.replace("litre", "l").replace("liter", "l")


def _breaks(op: str, comparator: str, value: float, limit: float) -> bool:
    """A result printed as '<20' or '>500' only counts in the direction it proves."""
    if op[0] == "<":
        return comparator != ">" and (value < limit or (value == limit and (op == "<=" or comparator == "<")))
    return comparator != "<" and (value > limit or (value == limit and (op == ">=" or comparator == ">")))


def _number(x: float) -> str:
    return f"{x:.3g}" if x < 1000 else f"{x:,.0f}"


def _warn(result, level: str, reason: str) -> UrgentWarning:
    return UrgentWarning(result.name, result.value, result.unit, level, reason, ACTIONS[level])


def _check_rule(rule: Rule, result, factor: float, child: bool) -> Optional[UrgentWarning]:
    comparator, number = parse_value(result.value)
    for op, limit, level in (rule.child_limits if child and rule.child_limits else rule.limits):
        # Convert the limit, not the result, so the reader sees the unit on their report.
        printed_limit = limit / factor
        if _breaks(op, comparator, round(number * factor, 6), limit):
            return _warn(result, level, f"{rule.label} is {_WORDS[op]} the urgent limit of "
                                        f"{_number(printed_limit)} {result.unit}".rstrip() + ".")
    return None


def _check_multiple(label: str, times: int, result) -> Optional[UrgentWarning]:
    bands, value = parse_reference(result.reference), parse_value(result.value)
    upper = bands[0].high if bands and len(bands) == 1 else None
    if value and upper and _breaks(">=", value[0], value[1], upper * times):
        return _warn(result, NOW, f"{label} is at least {times} times the top of the printed range.")
    return None


def _neutrophils_from_percentage(results) -> Optional[UrgentWarning]:
    """Many reports print neutrophils only as a share of white cells."""
    white = percent = None
    for r in results:
        value = parse_value(r.value)
        if not value or value[0]:
            continue
        if re.search(r"\bneutrophils?\b", r.name, re.I):
            if _unit(r.unit) in _COUNT:
                return None  # the exact count is printed and already checked
            if _unit(r.unit) == "%":
                percent = (r, value[1])
        elif re.search(r"\bwbc\b|\bleu[ck]ocytes?\b|\bwhite (?:blood )?cell", r.name, re.I) and _unit(r.unit) in _COUNT:
            white = value[1] * _COUNT[_unit(r.unit)]
    if white is None or percent is None:
        return None
    count = white * percent[1] / 100
    if count < 0.5 or count > 50:
        side = "below 0.5" if count < 0.5 else "above 50"
        return _warn(percent[0], NOW, f"The neutrophil count worked out from this percentage and the white cell count "
                                      f"is {_number(count)} x10^9/L, {side}.")
    return None


def find_urgent(results, age: Optional[int] = None) -> tuple[list[UrgentWarning], list[str]]:
    """Return the warnings, most urgent first, and the tests that could not be checked."""
    child = age is not None and age < 16
    warnings, unchecked = [], []
    blood = [r for r in results
             if not _OTHER_SPECIMEN.search(f"{r.specimen} {r.name}") and not _OTHER_TEST.search(r.name)]
    for r in blood:
        if re.search(r"\bmalaria|\bparasites?\b|\bplasmodium\b", r.name, re.I):
            clear = re.search(r"\b(?:not|no|nil|absent|negative|none)\b", r.value, re.I)
            if not clear and re.search(r"\b(?:positive|detected|seen|present|reactive)\b", r.value, re.I):
                warnings.append(_warn(r, NOW, "Malaria parasites were reported."))
            continue
        if re.search(r"\btroponin\b", r.name, re.I):
            if r.status in ("high", "abnormal"):
                warnings.append(_warn(r, NOW, "Troponin is above the printed limit, which can mean heart damage."))
            elif r.status == "unknown":
                unchecked.append(r.name)
            continue
        multiple = next((m for m in _MULTIPLES if re.search(m[1], r.name, re.I)), None)
        if multiple:
            warning = _check_multiple(multiple[0], multiple[2], r)
            if warning:
                warnings.append(warning)
            continue
        rule = next((x for x in RULES if re.search(x.pattern, r.name, re.I)), None)
        if rule is None or (_unit(r.unit) == "%" and rule.factors is _COUNT):
            continue
        factor = rule.factors.get(_unit(r.unit))
        if factor is None or parse_value(r.value) is None:
            unchecked.append(r.name)
            continue
        warning = _check_rule(rule, r, factor, child)
        if warning:
            warnings.append(warning)
    derived = _neutrophils_from_percentage(blood)
    if derived:
        warnings.append(derived)
    return sorted(warnings, key=lambda w: w.level != NOW), unchecked
