# 🧬 Blood Test Report Analyzer

Upload a blood report PDF and get every result extracted, marked low / normal / high, and explained in plain language.

### ▶️ [Try the live demo](https://inshasadaf.github.io/-Blood-Test-Report-Analyzer/demo/)

The demo runs the real parser in your browser, so your report never leaves your device. It shows the flagged results; AI explanations need the full app.

**Code decides what is abnormal. The AI only explains it.**

> Educational use only. This is not a diagnosis and does not replace a doctor.

## How it works

1. `report_parser.py` reads each table cell by its position on the page, and rejects files that are not blood reports.
2. `flagging.py` compares each value with the range printed on the report. If it cannot tell, the status is `unknown`, never a guess.
3. Three CrewAI agents explain the results and suggest food and activity. They receive the results, age and sex, but not the patient's name, lab number or doctor.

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
| `analysis` | `explanation`, `nutrition` and `exercise` text, or `null` if the AI failed |
| `warning` | Set when the AI explanation is unavailable |
| `disclaimer` | Always included |

Files that cannot be analysed return `422` with the reason. Uploads and results are not saved to disk.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests check both sample reports in `data/` and need no API key. `anonymized_report.pdf` keeps a real report's layout and results, with all identity details replaced.

## Update the demo

The demo in `demo/` is served by GitHub Pages from the `gh-pages` branch. To publish the current commit:

```bash
git push origin HEAD:gh-pages
```

## Current limits

- Tested on two lab layouts (Sterling Accuris and Dr Lal PathLabs). Other labs need a table with test, result, unit and range headings.
- Scanned or photographed reports are not supported.
- Ranges are the ones printed on the report; related results are not yet interpreted together in code.

## Contributors

- Insha Sadaf

## License

MIT License
