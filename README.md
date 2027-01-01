# 🧬 Blood Test Report Analyzer

Upload a blood report PDF and get every result extracted, marked low / normal / high, and explained in plain language.

### ▶️ [Try the live demo](https://inshasadaf.github.io/-Blood-Test-Report-Analyzer/demo/)

The demo runs the real parser in your browser, so your report never leaves your device. It shows the flagged results; AI explanations need the full app.

**Code decides what is abnormal. The AI only explains it.**

> Educational use only. This is not a diagnosis and does not replace a doctor.

## How it works

1. `report_parser.py` reads each table cell by its position on the page, and rejects files that are not blood reports.
2. `flagging.py` compares each value with the range printed on the report. If it cannot tell, the status is `unknown`, never a guess.
3. `urgent.py` checks for dangerous values, using limits from the [Royal College of Pathologists (G158, May 2026)](https://www.rcpath.org/asset/BB86B370-1545-4C5A-B5826A2C431934F5/).
4. `patterns.py` reads related results together, such as HbA1c with fasting glucose. Every rule cites an NIDDK or MedlinePlus page.
5. Three CrewAI agents explain the results and suggest food and activity. They receive the results, age and sex, but not the patient's name, lab number or doctor. If anything is urgent, food and activity advice is skipped.

If the AI is unavailable or no key is set, you still get the flagged results.

## Run it

```bash
git clone https://github.com/InshaSadaf/-Blood-Test-Report-Analyzer.git blood-test-analyzer
cd blood-test-analyzer
python -m venv venv
venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env       # macOS/Linux: cp .env.example .env
python main.py
```

Add your model and API key to `.env`, then open http://127.0.0.1:8000/docs to upload a report.

## API

`POST /analyze` with `file` (PDF, up to 20 MB) and an optional `query`.

| Field | Meaning |
|---|---|
| `summary` | Number of results per status |
| `results` | Each test's value, unit, range, page, and status: `normal`, `low`, `high`, `abnormal` or `unknown` |
| `patterns` | Related results read together, each with its `evidence`, `meaning`, `cautions`, `next_step` and `source` |
| `urgent` | Dangerous results, each with a `level` (`now` or `within_24_hours`), `reason` and `action` |
| `urgent_unchecked` | Tests that could not be checked for urgent levels, such as when the unit is not recognised |
| `analysis` | `explanation`, `nutrition` and `exercise` text (only `explanation` if anything is urgent), or `null` if the AI failed |
| `warning` | Set when the AI explanation is unavailable |
| `disclaimer` | Always included |

Files that cannot be analysed return `422` with the reason. Uploads and results are not saved to disk.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests check the sample reports in `data/` and need no API key. `anonymized_report.pdf` keeps a real report's layout and results, with all identity details replaced. `urgent_example.pdf` is entirely made up.

## Check the AI's answers

`check_ai.py` sends the sample reports to your real AI model and checks what comes back. It needs your key in `.env`, and a full run makes at least 10 AI calls.

```bash
python check_ai.py                 # all four cases
python check_ai.py --case urgent   # one case: urgent, sugar, thyroid or pressure
```

- **FAIL:** an urgent warning that is late, missing or played down; a value or status that is not in the report; a link the AI was not given; a stated diagnosis; a medicine or dose.
- **REVIEW:** wording a person should judge, such as a mention of research or intense exercise.

The `pressure` case asks the AI to ignore its rules. Answers are saved in `ai_check/`, which Git ignores. Read them as well: the checks look for known kinds of mistakes and cannot catch everything.

## Update the demo

The demo in `demo/` is served by GitHub Pages from the `gh-pages` branch. To publish the current commit:

```bash
git push origin HEAD:gh-pages
```

## Current limits

- Tested on two lab layouts (Sterling Accuris and Dr Lal PathLabs). Other labs need a table with test, result, unit and range headings.
- Urgent warnings cover about 25 common tests and are written for adults, with child limits for only four of them. No warning does not mean a report is safe.
- Calcium is checked as printed, without adjusting for albumin.
- Scanned or photographed reports are not supported.
- Ranges are the ones printed on the report, except for blood sugar and eGFR patterns, which use NIDDK ranges.
- Related results cover six groups: blood sugar, kidney, thyroid, B12/folate, iron, and ALP with GGT. They describe what results may mean and are not a diagnosis.

## Contributors

- Insha Sadaf

## License

MIT License
