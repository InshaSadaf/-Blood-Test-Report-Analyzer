import pytest
from conftest import ROOT
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)
REPORT = (ROOT / "data/blood_test_report.pdf").read_bytes()


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF containing one line of text."""
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode() if text else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref


def post(data, query="What stands out?"):
    return client.post("/analyze", files={"file": ("r.pdf", data, "application/pdf")}, data={"query": query})


def test_returns_results_and_every_section(monkeypatch):
    sections = {"explanation": "a", "nutrition": "b", "exercise": "c"}
    monkeypatch.setattr(main, "run_crew", lambda query, report: sections)
    body = post(REPORT).json()
    assert body["analysis"] == sections
    assert body["summary"] == {"normal": 47, "low": 5, "high": 2, "unknown": 3}
    assert len(body["patterns"]) == 2 and all(p["source_url"] for p in body["patterns"])
    assert len(body["results"]) == 57 and body["warning"] is None and body["disclaimer"]


def test_results_survive_an_ai_failure(monkeypatch):
    def fail(query, report):
        raise RuntimeError("secret-key")
    monkeypatch.setattr(main, "run_crew", fail)
    response = post(REPORT)
    assert response.status_code == 200 and len(response.json()["results"]) == 57
    assert response.json()["warning"] and "secret-key" not in response.text


@pytest.mark.parametrize("data, message", [
    (b"chocolate cake recipe", "not a PDF"),
    (make_pdf("Chocolate cake: 200 g flour"), "No blood test results"),
    (make_pdf(""), "no readable text"),
])
def test_rejects_other_files_without_calling_the_ai(monkeypatch, data, message):
    monkeypatch.setattr(main, "run_crew", lambda *a: pytest.fail("AI was called"))
    response = post(data)
    assert response.status_code == 422 and message in response.json()["detail"]


def test_rejects_large_files(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)
    assert post(REPORT).status_code == 413


def test_urgent_results_are_returned_even_if_the_ai_fails(monkeypatch):
    def fail(query, report):
        raise RuntimeError
    monkeypatch.setattr(main, "run_crew", fail)
    body = post((ROOT / "data/urgent_example.pdf").read_bytes()).json()
    assert [w["level"] for w in body["urgent"]] == ["now"] * 4 + ["within_24_hours"]
    assert all(w["reason"] and w["action"] for w in body["urgent"]) and body["analysis"] is None
