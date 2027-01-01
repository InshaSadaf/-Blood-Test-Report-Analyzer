import logging
from collections import Counter

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from report_parser import Report, ReportError, parse_report

# Set up before CrewAI loads: it hides console output that mentions "litellm", including AI errors.
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
DEFAULT_QUERY = "Summarise my Blood Test Report"
DISCLAIMER = (
    "This is educational information, not a diagnosis. Results are compared only with the ranges "
    "printed on your report. Urgent warnings cover only some tests, so a report without one is not proof that "
    "all is well. Discuss your results with a doctor, and seek medical care promptly if you feel unwell."
)

app = FastAPI(title="Blood Test Report Analyser")


def describe_results(report: Report) -> str:
    """The only report content sent to the AI: no name, lab number or doctor."""
    lines = []
    for r in report.results:
        line = f"- {r.name}: {r.value} {r.unit}".rstrip()
        if r.specimen:
            line += f" [{r.specimen}]"
        line += f" | range: {'; '.join(r.reference) or 'none printed'} | status: {r.status}"
        if r.category:
            line += f" ({r.category})"
        lines.append(line)
    return "\n".join(lines)


def describe_urgent(report: Report) -> str:
    return "\n".join(f"- {w.test}: {w.value} {w.unit}. {w.reason} {w.action}" for w in report.urgent) or "None"


def describe_patterns(report: Report) -> str:
    return "\n".join(
        f"- {p.title}. Based on: {'; '.join(p.evidence)}. {p.meaning} {' '.join(p.cautions)} Next step: {p.next_step} "
        f"(Source: {p.source}, {p.source_url})" for p in report.patterns) or "None"


def run_crew(query: str, report: Report) -> dict[str, str]:
    """Return each agent's answer, keyed by section."""
    from crewai import Crew, Process  # slow to import, so the API can start without it

    from agents import build_agents, build_llm
    from task import build_tasks

    agents = build_agents(build_llm())
    if report.urgent:  # diet and exercise tips would distract from getting care
        agents = {"explanation": agents["explanation"]}
    tasks = build_tasks(agents)
    crew = Crew(agents=list(agents.values()), tasks=list(tasks.values()), process=Process.sequential)
    output = crew.kickoff(inputs={
        "query": query,
        "patient": f"age {report.age or 'unknown'}, sex {report.sex or 'unknown'}",
        "results": describe_results(report),
        "urgent": describe_urgent(report),
        "patterns": describe_patterns(report),
    })
    return {section: task.raw for section, task in zip(tasks, output.tasks_output)}


@app.get("/")
def root():
    """Health check endpoint"""
    return {"message": "Blood Test Report Analyser API is running"}


# A plain "def" endpoint runs in a worker thread, so a slow analysis does not block other requests.
@app.post("/analyze")
def analyze_blood_report(file: UploadFile = File(...), query: str = Form(default=DEFAULT_QUERY)):
    """Extract and flag results in code, then ask the AI to explain them."""
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 20 MB.")
    try:
        report = parse_report(data)
    except ReportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    query = query.strip() or DEFAULT_QUERY
    analysis, warning = None, None
    try:
        analysis = run_crew(query, report)
    except Exception:
        # The flagged results are still correct and useful without the AI explanation.
        logger.exception("AI explanation failed")
        warning = "The AI explanation is unavailable right now. The results below are unaffected."

    return {
        "status": "success",
        "query": query,
        "file_processed": file.filename,
        "summary": Counter(r.status for r in report.results),
        **report.to_dict(),
        "analysis": analysis,
        "warning": warning,
        "disclaimer": DISCLAIMER,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
