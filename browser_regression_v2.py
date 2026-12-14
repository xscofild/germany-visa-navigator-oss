"""Exercise the document-first workflow in Chromium with synthetic files."""

from __future__ import annotations

import argparse
import io
import json
import os
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zipfile import ZipFile


class SyntheticOllama(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/api/chat":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = request["messages"][-1]["content"]
        result = {"kind": "other", "facts": [], "periods": []}
        if "records" in request["format"]["properties"]:
            result = {"records": [
                {"category": "academic", "institution": "ETU", "title": "B.Sc.", "specialty": "",
                 "start": "2018", "end": "2022", "quote": "2018-2022 | B.Sc. | ETU"},
                {"category": "course", "institution": "Example Academy", "title": "QA Automation Course", "specialty": "",
                 "start": "2023", "end": "2024", "quote": "2023-2024 | QA Automation Course | Example Academy"},
                {"category": "internship", "institution": "Example Studio", "title": "QA Intern", "specialty": "",
                 "start": "2023-09", "end": "2023-11", "quote": "Sep-Nov 2023 | QA Intern | Example Studio"},
            ]}
        elif "Example Technical University" in text:
            result["kind"] = "degree"
            result["facts"] = [
                {"key": "institution", "value": "Example Technical University (ETU)", "quote": "Example Technical University (ETU)"},
                {"key": "education_type", "value": "academic", "quote": "Bachelor of Science"},
                {"key": "qualification_name", "value": "Bachelor of Science", "quote": "Bachelor of Science"},
                {"key": "field_of_study", "value": "Electrical Engineering", "quote": "Field of study: Electrical Engineering"},
                {"key": "graduate_date", "value": "2022-06-30", "quote": "Degree awarded June 30, 2022"},
            ]
        elif "SYNTHETIC CV" in text:
            result["kind"] = "cv"
            result["facts"] = [{"key": "english_level", "value": "B2", "quote": "English language skills: B2."}]
        payload = json.dumps({
            "done": True, "done_reason": "stop", "message": {"content": json.dumps(result)},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


@contextmanager
def serve_fixture():
    import uvicorn

    from visa_v2.app import create_app
    from visa_v2.local_ai import OllamaClient

    with ThreadingHTTPServer(("127.0.0.1", 0), SyntheticOllama) as ollama, socket.socket() as listener:
        ollama_thread = threading.Thread(target=ollama.serve_forever, daemon=True)
        ollama_thread.start()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        model = OllamaClient(endpoint=f"http://127.0.0.1:{ollama.server_port}", model="synthetic-fixture")
        app = create_app(model=model, password="", require_auth=False, public_origin="")
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        app_thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        app_thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and app_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started, "Local fixture app did not start"
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            app_thread.join(timeout=3)
            ollama.shutdown()
            ollama_thread.join(timeout=3)


def synthetic_documents():
    import pymupdf

    school = "Example Technical University (ETU)"
    content_types = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
        </Types>"""
    relationships = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
        </Relationships>"""
    diploma = f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p><w:r><w:t>{school}</w:t></w:r></w:p>
        <w:p><w:r><w:t>Bachelor of Science</w:t></w:r></w:p>
        <w:p><w:r><w:t>Field of study: Electrical Engineering</w:t></w:r></w:p>
        <w:p><w:r><w:t>Degree awarded June 30, 2022</w:t></w:r></w:p></w:body>
        </w:document>"""
    docx = io.BytesIO()
    with ZipFile(docx, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", diploma)

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((48, 72), "SYNTHETIC CV: systems engineer, Example Engineering Co.", fontsize=12)
        page.insert_text((48, 92), "Worked from July 1, 2022 to June 30, 2025.", fontsize=12)
        page.insert_text((48, 112), "Professional experience", fontsize=12)
        page.insert_text((48, 132), "Sep-Nov 2023 | QA Intern | Example Studio", fontsize=12)
        page.insert_text((48, 152), "Education", fontsize=12)
        page.insert_text((48, 172), "2018-2022 | B.Sc. | ETU", fontsize=12)
        page.insert_text((48, 192), "2023-2024 | QA Automation Course | Example Academy", fontsize=12)
        page = pdf.new_page()
        page.insert_text((48, 72), "English language skills: B2. This is a self-reported CV entry.", fontsize=12)
        page.insert_text((48, 92), "Work included monitoring and maintenance of IT systems.", fontsize=12)
        pdf_bytes = pdf.tobytes()

    return (
        {"name": "Диплом.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "buffer": docx.getvalue()},
        {"name": "CV.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes},
        {"name": "Пустой <b>тестовый.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-broken synthetic fixture"},
    )


def check_workflow(browser, url, viewport, require_ai, screenshots):
    import pymupdf
    from playwright.sync_api import expect

    context = browser.new_context(viewport=viewport)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    pending_workspace = []
    def hold_first_workspace(route):
        pending_workspace.append(route)

    page.route("**/api/workspace", hold_first_workspace)
    page.goto(url, wait_until="domcontentloaded")
    expect(page.locator("#file-input")).to_be_disabled()
    assert len(pending_workspace) == 1
    pending_workspace[0].continue_()
    page.unroute("**/api/workspace", hold_first_workspace)
    expect(page.get_by_role("heading", name="Ваш маршрут в Германию", exact=True)).to_be_visible()
    expect(page.locator("#analyze")).to_be_disabled()
    if screenshots:
        page.screenshot(path=str(screenshots / f"upload-{viewport['width']}.png"), full_page=True)
    docx, pdf, invalid = synthetic_documents()
    files = page.locator("#file-input")
    expect(files).to_be_enabled()
    files.set_input_files(docx)
    expect(page.locator("#document-list")).to_contain_text(docx["name"])
    files.set_input_files([pdf, invalid])
    expect(page.locator("#document-list")).to_contain_text(pdf["name"])
    expect(page.locator("#document-list")).to_contain_text(invalid["name"])
    expect(page.locator("#document-list b")).to_have_count(0)
    page.locator("#analyze").click()
    expect(page.locator("#review-panel")).to_be_visible(timeout=180_000)
    page.locator('#profile-detail > summary').click()
    expect(page.locator("#analysis-summary")).to_contain_text(docx["name"])
    expect(page.locator("#analysis-summary")).to_contain_text("Страниц: 2")
    expect(page.locator("#analysis-summary")).to_contain_text("Ошибка обработки")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.get_by_text("SYNTHETIC CV: systems engineer", exact=False).count() == 0
    if require_ai:
        card = page.locator("#education-list .candidate").filter(has_text="Example Technical University")
        expect(card).to_have_count(1)
        expect(page.locator("#education-list .candidate")).to_have_count(1)
        expect(page.locator("#course-list .candidate")).to_have_count(1)
        expect(page.locator("#internship-list .candidate")).to_have_count(1)
        expect(page.locator("#experience-list")).not_to_contain_text("Example Studio")
        expect(page.locator("#conflict-list .notice")).to_have_count(0)
        expect(card).to_contain_text("Диплом.docx")
        card.get_by_role("button", name="Подтвердить", exact=True).click()
        expect(card).to_contain_text("Сверено вами")
        expect(card).to_contain_text("Electrical Engineering")
        expect(page.locator("#education-list button", has_text="Подтвердить")).to_have_count(0)
    national = page.locator("#question-third_country_national")
    expect(national).to_be_visible()
    national.select_option("true")
    page.locator("#question-filing_abroad").select_option("true")
    page.locator("#question-age").fill("30")
    expect(page.locator("#question-qualification_recognized_germany")).to_have_count(0)
    if require_ai:
        expect(page.locator("#question-graduated_within_3_years")).to_have_count(0)
        expect(page.locator("#question-education_type")).to_have_count(0)
    controls = page.locator("#question-form [name]")
    before = [control.get_attribute("name") for control in controls.all()]
    assert set(before) == {"age", "filing_abroad", "third_country_national"}
    page.get_by_role("button", name="Сохранить ответы").click()
    expect(page.locator("#question-feedback")).to_have_text("Ответы сохранены")
    expect(national).to_have_value("true")
    after = [control.get_attribute("name") for control in controls.all()]
    assert set(before).issubset(after) and len(set(after)) == len(after)

    page.get_by_role("button", name="К маршрутам").click()
    expect(page.locator("#results-panel")).to_be_visible()
    lead_route = page.locator("#route-list > .route-card").first
    expect(lead_route).to_be_visible()
    expect(page.locator("#route-list > .route-card")).to_have_count(3)
    lead_route.get_by_text("Требования и источники", exact=True).click()
    expect(lead_route.get_by_role("link").first).to_have_attribute("href", __import__("re").compile(r"^https://"))
    if screenshots:
        page.screenshot(path=str(screenshots / f"results-{viewport['width']}.png"), full_page=True)
    export = page.get_by_role("button", name="Сохранить PDF")
    expect(export).to_be_enabled()
    pdf_format = page.get_by_label("Формат PDF")
    expect(pdf_format).to_have_value("short")
    for mode, heading in (("short", "Три перспективных маршрута"), ("full", "Все 12 маршрутов")):
        pdf_format.select_option(mode)
        with page.expect_download() as downloaded:
            export.click()
        assert downloaded.value.suggested_filename == f"Germany-Visa-AI-{mode}.pdf"
        with pymupdf.open(downloaded.value.path()) as report:
            text = "\n".join(document_page.get_text() for document_page in report)
            assert heading in text and "Chancenkarte" in text
            assert report.page_count in range(3, 6) if mode == "short" else report.page_count > 1

    page.get_by_role("button", name="К проверке сведений").click()
    goal = page.get_by_label("Ваша цель в Германии")
    expect(goal).to_have_value("")
    goal.select_option("study")
    page.get_by_role("button", name="К маршрутам").click()
    expect(lead_route).to_have_attribute("data-route-id", "study")
    page.get_by_role("button", name="К проверке сведений").click()
    expect(goal).to_have_value("study")

    other = browser.new_context()
    other_page = other.new_page()
    other_page.goto(url)
    expect(other_page.locator("#document-list")).not_to_contain_text(docx["name"])
    other.close()

    page.locator('#steps [data-step="upload"]').click()
    page.get_by_role("button", name=f"Удалить файл {pdf['name']}").click()
    expect(page.locator("#document-list")).not_to_contain_text(pdf["name"])
    files.set_input_files(pdf)
    expect(page.locator("#document-list")).to_contain_text(pdf["name"])

    page.get_by_role("button", name="Очистить", exact=True).click()
    page.get_by_role("button", name="Очистить данные", exact=True).click()
    expect(page.locator("#upload-panel")).to_be_visible()
    expect(page.locator("#document-list")).not_to_contain_text(docx["name"])
    assert not errors, errors
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Use an already running application instead of the isolated fixture server")
    parser.add_argument("--require-ai", action="store_true", help="Require the exact synthetic university suggestion")
    parser.add_argument("--screenshots", type=Path, help="Optional destination for synthetic workflow screenshots")
    args = parser.parse_args()

    static = Path(__file__).with_name("visa_v2") / "static" / "index.html"
    assert static.exists(), "The v2 workflow HTML has not been implemented"
    from playwright.sync_api import sync_playwright

    def run(url, require_ai):
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser_options = {}
            chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
            if os.name == "nt" and chrome.exists() and not Path(playwright.chromium.executable_path).exists():
                browser_options["executable_path"] = str(chrome)
            browser = playwright.chromium.launch(**browser_options)
            for viewport in ({"width": 1400, "height": 900}, {"width": 390, "height": 844}):
                check_workflow(browser, url, viewport, require_ai, args.screenshots)
                print(f"Browser workflow passed at {viewport['width']} px")
            browser.close()

    if args.url:
        run(args.url, args.require_ai)
    else:
        with serve_fixture() as url:
            run(url, require_ai=True)


if __name__ == "__main__":
    main()
