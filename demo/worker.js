// Runs the project's own Python parser in the browser, off the main thread.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
importScripts(PYODIDE + "pyodide.js");

const SETUP = `
import json, sys, micropip
# pdfplumber only needs pypdfium2 to draw page images, which this demo never does.
micropip.add_mock_package("pypdfium2", "4.30.0", modules={"pypdfium2": "", "pypdfium2.raw": ""})
await micropip.install("pdfplumber==0.11.7")
sys.path.insert(0, "/home/pyodide")

from flagging import parse_reference, parse_value
from report_parser import ReportError, parse_report

def analyse(data):
    try:
        report = parse_report(data.to_bytes())
    except ReportError as exc:
        return json.dumps({"error": str(exc)})
    out = report.to_dict()
    for r in out["results"]:
        bands, value = parse_reference(r["reference"]), parse_value(r["value"])
        r["scale"] = None
        if value and not value[0] and bands and len(bands) == 1 and not bands[0].label:
            low, high = bands[0].low, bands[0].high
            if low is not None and high is not None and high > low:
                r["scale"] = (value[1] - low) / (high - low)
    return json.dumps(out)
`;

async function start() {
  const py = await loadPyodide({ indexURL: PYODIDE });
  for (const name of ["flagging.py", "urgent.py", "patterns.py", "report_parser.py"]) {
    // Check for updates, so a cached copy is never mixed with a newer page.
    const response = await fetch("../" + name, { cache: "no-cache" });
    if (!response.ok) throw new Error("Could not load " + name);
    py.FS.writeFile("/home/pyodide/" + name, await response.text());
  }
  await py.loadPackage("micropip");
  await py.runPythonAsync(SETUP);
  return py.globals.get("analyse");
}

const ready = start();
ready.then(() => postMessage({ type: "ready" }), (e) => postMessage({ type: "failed", detail: String(e) }));

onmessage = async ({ data }) => {
  try {
    const analyse = await ready;
    postMessage({ type: "result", report: JSON.parse(analyse(data)) });
  } catch (e) {
    postMessage({ type: "failed", detail: String(e) });
  }
};
