"""Read related results together. No AI is involved, and nothing here is a diagnosis.

Each rule states only what its cited source says. Combinations that could not be
checked against a source (such as vitamin D with calcium) are left out on purpose.
Sources were read in January 2027.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from flagging import ABNORMAL, HIGH, LOW, NORMAL, parse_value

_NIDDK = "https://www.niddk.nih.gov/health-information/"
_MEDLINE = "https://medlineplus.gov/lab-tests/"
DIABETES = ("NIDDK: Diabetes tests and diagnosis", _NIDDK + "diabetes/overview/tests-diagnosis")
THYROID = ("NIDDK: Thyroid tests", _NIDDK + "diagnostic-tests/thyroid")
KIDNEY = ("NIDDK: Kidney disease tests", _NIDDK + "kidney-disease/chronic-kidney-disease-ckd/tests-diagnosis")
GGT = ("MedlinePlus: GGT test", _MEDLINE + "gamma-glutamyl-transferase-ggt-test/")
HOMOCYSTEINE = ("MedlinePlus: Homocysteine test", _MEDLINE + "homocysteine-test/")
MCV = ("MedlinePlus: MCV test", _MEDLINE + "mcv-mean-corpuscular-volume/")
IRON = ("MedlinePlus: Iron tests", _MEDLINE + "iron-tests/")


@dataclass(frozen=True)
class Pattern:
    title: str
    meaning: str
    next_step: str
    evidence: list[str]
    source: str
    source_url: str
    cautions: list[str] = field(default_factory=list)


_BLOOD = {
    "a1c": r"hba1c|\ba1c\b|glycated|glycosylated",
    "fasting": r"fasting.*(?:glucose|sugar)|(?:glucose|sugar).*fasting|\bf(?:bs|pg|bg)\b",
    "b12": r"\bb[- ]?12\b|cobalamin",
    "folate": r"\bfolate\b|\bfolic acid\b",
    "homocysteine": r"\bhomocysteine\b",
    "mcv": r"\bmcv\b|\bmean (?:corpuscular|cell) volume\b",
    "hb": r"^(?:total )?(?:ha?emoglobin|hb|hgb)\b(?!\s*[-:]?\s*(?:a|c|d|e|f|s)\d?c?\b)",
    "variant": r"^(?:hb|ha?emoglobin)[ -]?(?:a2?|c|d|e|f|s)\b|\bfo?etal h",
    "ferritin": r"\bferritin\b",
    "iron": r"^(?:serum )?iron\b(?!.*binding)",
    "saturation": r"\btransferrin sat|\biron saturation\b",
    "tsh": r"\btsh\b|\bthyroid stimulating hormone\b",
    "t4": r"\bf?t4\b|\bthyroxine\b",
    "t3": r"\bf?t3\b|\btriiodothyronine\b",
    "alp": r"\balkaline phosphatase\b|\balp\b",
    "ggt": r"\bggtp?\b|\bgamma[- ]glutamyl",
    "alt": r"\balt\b|\bsgpt\b",
    "ast": r"\bast\b|\bsgot\b",
    "bilirubin": r"\btotal bilirubin\b|\bbilirubin,? total\b",
    "egfr": r"\be?gfr\b",
}
_URINE = {
    "urine_glucose": r"\bglucose\b|\bsugar\b",
    "urine_albumin": r"\b(?:micro)?albumin|\bacr\b|\bprotein\b",
}
_NOT_THESE = re.compile(r"\baverage\b|\bmean blood\b|\bantibod|\breceptor\b|\buptake\b|\breverse\b|\bcategory\b", re.I)
_OTHER_SPECIMEN = re.compile(r"\bcsf\b|cerebrospinal|\bfluid\b|\bstool\b", re.I)


def _find(results) -> dict:
    """Map each role to its result. A role with conflicting results is left out."""
    found: dict = {}
    for r in results:
        where = f"{r.specimen} {r.name}"
        if _NOT_THESE.search(r.name) or _OTHER_SPECIMEN.search(where):
            continue
        # Albumin-to-creatinine ratios are always measured in urine.
        urine = re.search(r"\burin|\bu?acr\b|albumin.*creatinine", where, re.I)
        for role, pattern in (_URINE if urine else _BLOOD).items():
            if re.search(pattern, r.name, re.I):
                found.setdefault(role, []).append(r)
    chosen = {}
    for role, matches in found.items():
        if role in ("t4", "t3"):  # the free hormone is preferred when both are reported
            matches = [m for m in matches if re.search(r"\bfree\b|\bf(?:t[34])\b", m.name, re.I)] or matches
        if role in ("variant", "urine_albumin"):  # any abnormal one is enough
            matches = [m for m in matches if m.status in (LOW, HIGH, ABNORMAL)][:1]
        if matches and len({m.status for m in matches}) == 1:
            chosen[role] = matches[0]
    return chosen


def _show(*results) -> list[str]:
    return [f"{r.name}: {r.value} {r.unit}".rstrip() + f" ({r.status})" for r in results if r]


def _is(result, *statuses) -> bool:
    return result is not None and result.status in statuses


def _number(result, factors: dict) -> Optional[float]:
    """The exact value in the rule's unit, or None if it or its unit is not understood."""
    if result is None:
        return None
    value = parse_value(result.value)
    factor = factors.get(re.sub(r"\s+", "", result.unit).lower())
    return value[1] * factor if value and not value[0] and factor else None


def _make(title, meaning, next_step, evidence, source, cautions=()) -> Pattern:
    return Pattern(title, meaning, next_step, evidence, source[0], source[1], list(cautions))


def _sugar(f) -> Optional[Pattern]:
    a1c = _number(f.get("a1c"), {"%": 1})
    fasting = _number(f.get("fasting"), {"mg/dl": 1, "mmol/l": 18.016})
    if a1c is None or fasting is None:
        return None
    # NIDDK ranges: 0 = normal, 1 = prediabetes, 2 = diabetes
    levels = (2 if a1c >= 6.5 else 1 if a1c >= 5.7 else 0, 2 if fasting >= 126 else 1 if fasting >= 100 else 0)
    if max(levels) == 0:
        return None
    urine = f.get("urine_glucose")
    evidence = _show(f["a1c"], f["fasting"], urine if _is(urine, HIGH, ABNORMAL) else None)
    cautions = ["These ranges do not apply during pregnancy, and the fasting test needs at least 8 hours without food."]
    if _is(f.get("hb"), LOW) or f.get("variant") or _is(f.get("ferritin"), LOW) or _is(f.get("iron"), LOW):
        cautions.insert(0, "HbA1c can be inaccurate with anemia, low iron or unusual hemoglobin types, and this report "
                           "has a result outside the range in that group. Ask whether it affects your HbA1c.")
    if levels == (2, 2):
        return _make("Two blood sugar tests agree: both are in the diabetes range",
                     "HbA1c reflects roughly the past three months and fasting glucose reflects one day. Doctors usually "
                     "want a second test to confirm diabetes, and here two different tests point the same way.",
                     "See a doctor soon to confirm this and discuss what to do. If you already have diabetes, ask "
                     "whether your treatment needs changing.", evidence, DIABETES, cautions)
    if 2 in levels:
        return _make("Blood sugar tests do not fully agree",
                     "One test is in the diabetes range and the other is not. When they do not match, HbA1c may not be "
                     "a reliable test for that person.",
                     "Ask a doctor about repeating the tests.", evidence, DIABETES, cautions)
    both = levels == (1, 1)
    return _make("Blood sugar is in the prediabetes range" + (" on both tests" if both else " on one of two tests"),
                 "Prediabetes means blood sugar is higher than normal but below the diabetes range.",
                 "Ask a doctor when to repeat the test and how to lower your risk.", evidence, DIABETES, cautions)


def _vitamins(f) -> Optional[Pattern]:
    low = [f[k] for k in ("b12", "folate") if _is(f.get(k), LOW)]
    homocysteine, mcv = f.get("homocysteine"), f.get("mcv")
    homocysteine = homocysteine if _is(homocysteine, HIGH) else None
    mcv = mcv if _is(mcv, HIGH) else None
    if not low or not (homocysteine or mcv):
        return None
    names = " and ".join("vitamin B12" if r is f.get("b12") else "folate" for r in low)
    effects = " and ".join(t for t, r in (("homocysteine is high", homocysteine), ("red cells are large", mcv)) if r)
    cautions = ["Kidney disease, an underactive thyroid, smoking and age can also raise homocysteine."] if homocysteine \
        else ["Liver disease can also make red cells larger."]
    return _make(f"Low {names}, with other results that fit",
                 f"{names[0].upper() + names[1:]} is low and {effects}. Too little B12 or folate can cause this, so "
                 "these results support each other.",
                 "Ask a doctor to confirm the shortage and look for its cause before you start supplements.",
                 _show(*low, homocysteine, mcv), HOMOCYSTEINE if homocysteine else MCV, cautions)


def _iron(f) -> Optional[Pattern]:
    hb, mcv = f.get("hb"), f.get("mcv")
    low_iron = [f[k] for k in ("ferritin", "iron", "saturation") if _is(f.get(k), LOW)]
    effects = [r for r in (hb, mcv) if _is(r, LOW)]
    if low_iron and effects:
        return _make("Low iron results, with red cell changes that fit",
                     "Low iron tests together with low hemoglobin or small red cells may mean iron deficiency anemia. "
                     "Other kinds of anemia, or thalassemia, can look similar.",
                     "Ask a doctor to confirm this and find out why iron is low.", _show(*low_iron, *effects), IRON)
    checked = [f[k] for k in ("ferritin", "iron") if k in f]
    if _is(mcv, LOW) and checked and all(r.status == NORMAL for r in checked):
        return _make("Small red cells, but iron results are in range",
                     "Small red cells are often caused by low iron, which these iron results do not show. Thalassemia, "
                     "an inherited condition, is another cause.",
                     "Ask a doctor whether a hemoglobin test for thalassemia would help.", _show(mcv, *checked), MCV)
    return None


def _thyroid(f) -> Optional[Pattern]:
    tsh, t4, t3 = f.get("tsh"), f.get("t4"), f.get("t3")
    hormones = [r for r in (t4, t3) if r and r.status in (LOW, NORMAL, HIGH)]
    if not _is(tsh, LOW, NORMAL, HIGH) or not hormones:
        return None
    off = [r for r in hormones if r.status != NORMAL]
    if tsh.status == NORMAL and not off:
        return None
    evidence = _show(tsh, *hormones)
    total = [r for r in off if not re.search(r"\bfree\b|\bft[34]\b", r.name, re.I)]
    cautions = ["Total T4 can be changed by pregnancy, the contraceptive pill, steroids or serious illness without a "
                "thyroid problem. A free T4 test avoids this."] if t4 in total else []
    if tsh.status == HIGH and _is(t4, LOW):
        return _make("Results that fit an underactive thyroid",
                     "TSH is high and T4 is low. Together these may mean the thyroid is making too little hormone.",
                     "See a doctor to confirm this and discuss treatment.", evidence, THYROID, cautions)
    if tsh.status == LOW and off and all(r.status == HIGH for r in off):
        return _make("Results that fit an overactive thyroid",
                     "TSH is low and thyroid hormone is high. Together these may mean the thyroid is making too much "
                     "hormone.",
                     "See a doctor to confirm this and discuss treatment.", evidence, THYROID, cautions)
    if tsh.status != NORMAL and not off:
        return _make(f"TSH is {tsh.status}, but thyroid hormone is in range",
                     "An abnormal TSH needs at least one other test to find the cause.",
                     "Ask a doctor whether to repeat or add thyroid tests.", evidence, THYROID)
    return _make("Thyroid results that do not follow the usual pattern",
                 "TSH and thyroid hormones normally move in opposite directions. These do not, so they cannot be read "
                 "simply as an overactive or underactive thyroid.",
                 "Ask a doctor whether to repeat the tests. Mention any medicines, pregnancy or recent illness.",
                 evidence, THYROID, cautions)


def _liver_or_bone(f) -> Optional[Pattern]:
    alp, ggt = f.get("alp"), f.get("ggt")
    if not _is(alp, HIGH) or not _is(ggt, LOW, NORMAL, HIGH):
        return None
    caution = ["Pregnancy and growing bones in children and teenagers also raise ALP."]
    if ggt.status == HIGH:
        return _make("ALP and GGT are both high",
                     "ALP comes from the liver and from bone, but GGT does not rise in bone disease. Both being high "
                     "makes a liver or bile duct cause more likely.",
                     "Ask a doctor about liver checks. Mention alcohol and any medicines.", _show(alp, ggt), GGT, caution)
    others = [f[k] for k in ("alt", "ast", "bilirubin") if k in f]
    if any(r.status == HIGH for r in others):
        return None  # other liver results disagree, so this is not a clear bone pattern
    return _make("ALP is high, but GGT is not",
                 "ALP comes from the liver and from bone. With GGT not raised, a bone cause is more likely than a "
                 "liver one.",
                 "Ask a doctor whether your bones need checking.", _show(alp, ggt), GGT, caution)


def _kidney(f) -> Optional[Pattern]:
    egfr, albumin = f.get("egfr"), f.get("urine_albumin")
    value = _number(egfr, {"ml/min/1.73m2": 1, "ml/min/1.73m^2": 1, "ml/min/1.73m²": 1, "ml/min": 1,
                           "ml/min/1.73sqm": 1})
    if value is None or value >= 60 or albumin is None or albumin.status == LOW:
        return None
    return _make("Two kidney tests are outside the healthy range",
                 "An eGFR below 60 and extra protein in the urine may each be a sign of kidney disease, and here both "
                 "are present.",
                 "See a doctor soon. They may repeat both tests to confirm the results.",
                 _show(egfr, albumin), KIDNEY)


def find_patterns(results) -> list[Pattern]:
    found = _find(results)
    return [p for rule in (_sugar, _kidney, _thyroid, _vitamins, _iron, _liver_or_bone) if (p := rule(found))]
