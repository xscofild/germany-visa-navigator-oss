"""Opt-in live smoke test for a loopback Visa v2 app and real local Ollama."""

import argparse
import base64
import io
import json
import os
import time
import zipfile
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from xml.sax.saxutils import escape

import pymupdf


def job_offer():
    lines = [
        "VERBINDLICHES ARBEITSANGEBOT",
        "Arbeitgeber: Musterwerk Nord GmbH",
        "Stelle: Softwareentwicklerin",
        "Bruttojahresgehalt: 52.320 EUR",
        "Das angebotene Arbeitsverhältnis ist unbefristet.",
    ]
    paragraphs = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in lines)
    content_types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    contents = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{paragraphs}</w:body></w:document>'
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", contents)
    return output.getvalue()


def language_certificate():
    with pymupdf.open() as document:
        cover = document.new_page()
        cover.insert_text(
            (60, 70),
            "SPRACHZERTIFIKAT\nPruefungsstelle Musterstadt\nDas Ergebnis steht auf der zweiten Seite.",
        )
        results = document.new_page()
        results.insert_text(
            (60, 70),
            "PRUEFUNGSERGEBNIS SPRACHZERTIFIKAT\nDeutsch B2 (GER)\nSprachpruefung Deutsch erfolgreich bestanden.",
        )
        return document.tobytes()


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def run(port, timeout):
    origin = f"http://127.0.0.1:{port}"
    session = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def request(path, *, method="GET", data=None, headers=None, expected=200):
        password = os.environ.get('VISA_V2_PASSWORD')
        authorization = {'Authorization': 'Basic ' + base64.b64encode(f'family:{password}'.encode()).decode()} if password else {}
        request = Request(origin + path, data=data, method=method, headers={
            "Accept": "application/json", "X-Visa-Workspace": "1", "Origin": origin, **authorization, **(headers or {}),
        })
        try:
            with session.open(request, timeout=10) as response:
                check(response.status == expected, f"{method} {path} returned {response.status}, expected {expected}.")
                return json.load(response)
        except HTTPError as error:
            raise AssertionError(f"{method} {path} returned {error.code}, expected {expected}.") from None

    check(not request("/api/workspace")["documents"], "A fresh workspace contains old documents.")
    uploads = {"synthetic-offer.docx": job_offer(), "synthetic-certificate.pdf": language_certificate()}
    started = time.monotonic()
    for name, payload in uploads.items():
        request("/api/documents", method="POST", data=payload, expected=201, headers={
            "Content-Type": "application/octet-stream", "X-Document-Name": quote(name),
        })
    check(request("/api/analyze", method="POST", expected=202)["busy"], "Analysis was not accepted.")
    while True:
        report = request("/api/workspace")
        if not report["busy"]:
            break
        check(time.monotonic() - started < timeout, "Local model analysis timed out.")
        time.sleep(0.5)

    doc_statuses = {item["name"]: item["status"] for item in report["documents"]}
    check(all(doc_statuses.get(name) == "analyzed" for name in uploads), f"Document analysis: {doc_statuses}")
    candidates = {item["key"]: item for item in report["candidates"]}
    salary, german = candidates.get("gross_annual_salary_eur"), candidates.get("german_level")
    check(salary is not None and salary["value"] == 52320, f"German yearly salary missing or incorrect. Fields: {sorted(candidates)}")
    check(german is not None and german["value"] == "B2", f"CEFR level missing or incorrect. Fields: {sorted(candidates)}")
    check(salary["status"] == german["status"] == "pending", "Model facts bypassed review.")
    check(salary["evidence"][0]["name"] == "synthetic-offer.docx", "Salary evidence points to the wrong document.")
    check(german["evidence"][0]["location"] == "стр. 2", "German level evidence points to the wrong page.")

    def blue_card_salary(assessment):
        route = next(route for route in assessment["routes"] if route["id"] == "blue_card")
        return next(item for item in route["requirements"] if item["id"] == "salary")

    check(blue_card_salary(report["assessment"])["status"] == "unknown", "Unreviewed salary affected legal assessment.")
    reviewed = request("/api/review", method="PATCH", headers={"Content-Type": "application/json"}, data=json.dumps({
        "decisions": {salary["id"]: "confirmed", german["id"]: "confirmed"},
        "answers": {"job_offer": True, "job_is_permanent": True, "age": 33,
                    "third_country_national": True, "filing_abroad": True},
    }).encode("utf-8"))
    assessment = reviewed["assessment"]
    check(assessment["fresh"], "This live assertion needs an in-force legal dataset.")
    requirement = blue_card_salary(assessment)
    check(requirement["status"] == "met" and requirement["source"].startswith("https://") and requirement["checked_on"],
          "Confirmed salary did not produce a sourced Blue Card assessment.")
    check(not request("/api/workspace", method="DELETE")["documents"], "The synthetic workspace was not cleared.")
    print(f"PASS: live Ollama DOCX and two-page PDF, evidence, review, legal assessment and cleanup ({time.monotonic() - started:.1f}s)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8014)
    parser.add_argument("--timeout", type=float, default=240)
    args = parser.parse_args()
    run(args.port, args.timeout)
