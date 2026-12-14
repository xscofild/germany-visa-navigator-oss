"""Run a data-driven browser UAT against the real loopback API and its local Ollama.

Uses fictional documents generated in memory. Never point this script at personal files.
"""

import argparse
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright

from ollama_regression_v2 import job_offer


ROOT = Path(__file__).parent


def pdf_lines(lines, *, prevent_editing=False):
    with pymupdf.open() as doc:
        page = doc.new_page()
        for index, line in enumerate(lines):
            page.insert_text((44, 50 + index * 23), line, fontsize=12)
        if prevent_editing:
            return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='synthetic-owner', user_pw='',
                               permissions=pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_PRINT)
        return doc.tobytes()


def docx_lines(lines):
    parts = ''.join(f'<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>' for line in lines)
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as doc:
        doc.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        doc.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + parts + '</w:body></w:document>')
    return output.getvalue()


def scanned_certificate():
    image = Image.new('RGB', (1650, 780), 'white')
    draw = ImageDraw.Draw(image)
    fonts = [Path('C:/Windows/Fonts/arial.ttf'), Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    font = ImageFont.truetype(str(next(path for path in fonts if path.exists())), 54)
    draw.multiline_text((70, 120), 'SPRACHZERTIFIKAT\nPruefungssprache: Deutsch\nGesamtergebnis: B2\nLesen: C1',
                        fill='black', font=font, spacing=24)
    output = io.BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


def examples():
    return {
        'cv-en.pdf': pdf_lines([
            'CURRICULUM VITAE', 'Professional Experience',
            '2022-01-01 - 2025-01-31 | Systems Engineer | Example Devices Ltd',
            '2019 - 2021 | Technical Assistant | Example Laboratory',
            'Sep-Nov 2021 | QA Intern | Example Studio', 'Education',
            '2016-2020 | B.Sc. | ETU', '2020-2021 | QA Automation Course | Example Academy',
            'Languages', 'English - Upper intermediate (B2)',
        ]),
        'cv-de.pdf': pdf_lines([
            'LEBENSLAUF', 'Berufserfahrung',
            '01.01.2022 - 31.01.2025 | Systemingenieur | Example Devices Ltd',
            'Sep-Nov 2021 | QA-Praktikant | Example Studio', 'Ausbildung & Studium',
            '2016-2020 | Bachelor of Science | ETU', '2020-2021 | Kurs QA Automation Course | Example Academy',
        ], prevent_editing=True),
        'degree.docx': docx_lines([
            'UNIVERSITY DIPLOMA', 'Example Technical University (ETU)', 'Bachelor of Science',
            'Field of study: Applied Physics', 'Date of graduation: 20 June 2020.',
            'Country of study: Austria.', 'Regelstudienzeit: 9 Semester.', 'Total number of ECTS credits: 240.',
        ]),
        'course.docx': docx_lines([
            'PROFESSIONAL COURSE CERTIFICATE', 'Training provider: Example Academy',
            'Course title: QA Automation Course', 'Certificate of completion for short professional training.',
        ]),
        'german-scan.png': scanned_certificate(),
        'offer.docx': job_offer(),
        'broken.pdf': b'%PDF-1.7\nSynthetic malformed file',
    }


def source_names(item):
    return sorted({source['name'] for source in item.get('evidence', [])})


def folded(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split()) if isinstance(value, str) else value


class Report:
    def __init__(self):
        self.rows = []

    def check(self, field, expected, actual, *, text=False):
        if text and isinstance(expected, list) and isinstance(actual, list):
            equal = sorted(map(folded, expected)) == sorted(map(folded, actual))
        else:
            equal = (folded(expected) == folded(actual)) if text else expected == actual
        self.rows.append({'field': field, 'expected': expected, 'actual': actual, 'result': 'PASS' if equal else 'FAIL'})

    def write(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.rows, indent=2, ensure_ascii=False), encoding='utf-8')
        passed = sum(row['result'] == 'PASS' for row in self.rows)
        print(json.dumps({'passed': passed, 'failed': len(self.rows) - passed, 'report': str(path)}, ensure_ascii=False))
        for row in self.rows:
            if row['result'] == 'FAIL':
                print(json.dumps(row))


def check_profile(report, expected, state):
    documents = {item['name']: item for item in state['documents']}
    for name, fields in expected['documents'].items():
        doc = documents.get(name, {})
        for key, value in fields.items():
            report.check(f'{name}.{key}', value, doc.get('page_count' if key == 'pages' else key))
    groups = {
        'education': [item for item in state['credentials'] if item['category'] != 'course'],
        'course': [item for item in state['credentials'] if item['category'] == 'course'],
        'internship': state['internships'], 'employment': state['experience']['periods'],
    }
    for key, group in groups.items():
        target = expected[key]
        report.check(f'{key}.count', target['count'], len(group))
        if key == 'employment':
            entry = next((item for item in group if item['employer'] == target['fields']['employer']), {})
            incomplete = next((item for item in group if item['employer'] == target['incomplete']['employer']), {})
            for field, value in target['incomplete'].items():
                report.check(f'employment.incomplete.{field}', value, incomplete.get(field))
        else:
            entry = group[0] if len(group) == 1 else {}
        fields = entry.get('fields', entry)
        for field, value in target['fields'].items():
            report.check(f'{key}.{field}', value, fields.get(field), text=isinstance(value, str))
        report.check(f'{key}.sources', target['sources'], source_names(entry))
        if 'roles' in target:
            report.check(f'{key}.roles', target['roles'], entry.get('roles'), text=True)
    report.check('profiles.credential_conflicts', expected['workflow']['credential_conflicts'],
                 sorted({item['key'] for item in state['conflicts']}))
    for key, fields in expected['facts'].items():
        candidates = [item for item in state['candidates'] if item['key'] == key]
        report.check(f'{key}.count', 1, len(candidates))
        entry = candidates[0] if len(candidates) == 1 else {}
        report.check(f'{key}.value', fields['value'], entry.get('value'), text=isinstance(fields['value'], str))
        report.check(f'{key}.sources', fields['sources'], source_names(entry))
        levels = sorted({source['level'] for source in entry.get('evidence', [])})
        report.check(f'{key}.basis', [fields['basis']], levels)


def answer_questionnaire(page):
    answers = {
        'third_country_national': 'true', 'filing_abroad': 'true', 'age': '30', 'passport_valid': 'true',
        'job_offer': 'true', 'qualification_recognized_germany': 'true', 'job_is_permanent': 'true',
        'job_matches_qualification': 'true', 'regulated_profession': 'false',
    }
    answered = set()
    for _ in range(6):
        sent = set()
        for key, value in answers.items():
            control = page.locator(f'#question-{key}')
            if key in answered or not control.count():
                continue
            optional = page.locator('#questions-relevant').filter(has=control)
            if optional.count() and optional.get_attribute('open') is None:
                optional.locator(':scope > summary').click()
            if control.get_attribute('type') == 'number':
                control.fill(value)
            else:
                control.select_option(value)
            sent.add(key)
        if not sent:
            break
        page.get_by_role('button', name='Сохранить ответы').click()
        expect(page.locator('#question-feedback')).to_have_text('Ответы сохранены')
        answered.update(sent)
    return answered


def run(url, password, expected, report, viewport, snapshot_path):
    workflow = expected['workflow']
    budget_ms = 450_000
    outer_errors, page_errors = [], []
    with sync_playwright() as playwright:
        chrome = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
        arguments = {'executable_path': str(chrome)} if chrome.exists() and not Path(playwright.chromium.executable_path).exists() else {}
        browser = playwright.chromium.launch(**arguments)
        context = browser.new_context(viewport=viewport, http_credentials={'username': 'family', 'password': password, 'origin': url})

        def only_loopback(route):
            if route.request.url.startswith(url + '/'):
                route.continue_()
            else:
                outer_errors.append(urlsplit(route.request.url).hostname)
                route.abort()

        context.route('**/*', only_loopback)
        page = context.new_page()
        page.on('pageerror', lambda error: page_errors.append(str(error)))

        def workspace():
            response = page.request.get(url + '/api/workspace')
            if not response.ok:
                raise RuntimeError(f'Workspace returned HTTP {response.status}')
            return response.json()

        try:
            page.goto(url + '/', wait_until='domcontentloaded')
            page.locator('#file-input').wait_for()
            theme = page.locator('#theme')
            report.check('theme.default', 'auto', theme.input_value())
            page.emulate_media(color_scheme='dark')
            auto_dark = page.locator('html').evaluate('(node) => getComputedStyle(node).backgroundColor')
            theme.select_option('light')
            light = page.locator('html').evaluate('(node) => getComputedStyle(node).backgroundColor')
            theme.select_option('dark')
            page.reload(wait_until='domcontentloaded')
            expect(theme).to_have_value('dark')
            report.check('theme.persisted', 'dark', theme.input_value())
            report.check('theme.auto_uses_os', True, light != auto_dark and auto_dark == page.locator('html').evaluate('(node) => getComputedStyle(node).backgroundColor'))
            theme.select_option('auto')
            page.emulate_media(color_scheme='light')
            if workspace()['documents']:
                raise RuntimeError('UAT must start with its own empty workspace')
            files = examples()
            media = {'.pdf': 'application/pdf', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.png': 'image/png'}
            chooser = page.locator('#file-input')
            for names in (list(files)[:2], list(files)[2:]):
                chooser.set_input_files([{'name': name, 'buffer': files[name], 'mimeType': media[Path(name).suffix]} for name in names])
                page.locator('#document-list').get_by_text(names[-1], exact=True).wait_for()
                expect(page.locator('#analyze')).to_be_enabled(timeout=30_000)
            page.locator('#analyze').click()
            page.locator('#review-panel').wait_for(timeout=budget_ms)
            state = workspace()
            snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            snapshot_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')
            check_profile(report, expected, state)
            expect(page.locator('#profile-summary')).to_contain_text('Английский')
            page.locator('#profile-detail > summary').click()
            for group, expected_count in workflow['confirmation_buttons'].items():
                buttons = page.locator(f'#{group}-list').get_by_role('button', name='Подтвердить', exact=True)
                count = buttons.count()
                report.check(f'review.{group}_confirmation_buttons', expected_count, count)
                for _ in range(count):
                    buttons.first.click()
                    expect(page.locator('#review-next')).to_be_enabled(timeout=10_000)
            state = workspace()
            report.check('employment.before_months', expected['employment']['initial_months'], state['experience']['total_months'])
            incomplete = page.locator('#experience-list .candidate').filter(has_text=expected['employment']['incomplete']['employer'])
            incomplete.locator('select[name=start]').select_option('03')
            incomplete.locator('select[name=end]').select_option('07')
            incomplete.get_by_role('button', name='Сохранить месяцы').click()
            expect(incomplete.locator('.months-form')).to_have_count(0)
            state = workspace()
            updated_period = next(item for item in state['experience']['periods'] if item['employer'] == expected['employment']['incomplete']['employer'])
            report.check('employment.refined_dates', ['2019-03', '2021-07'], [updated_period['start'], updated_period['end']])
            report.check('employment.original_source_dates', {'start': '2019', 'end': '2021'}, updated_period['original'])
            report.check('employment.confirmed_months', expected['employment']['completed_months'], state['experience']['total_months'])
            education = page.locator('#education-list .candidate').first
            education.get_by_role('button', name='Исправить', exact=True).click()
            page.locator('#edit-study_country').fill('Austria (уточнение)')
            page.get_by_role('button', name='Сохранить правку').click()
            expect(page.locator('#edit-dialog')).to_be_hidden()
            edited = next(item for item in workspace()['credentials'] if item['category'] == 'academic')
            report.check('review.edited_country', 'Austria (уточнение)', edited['fields']['study_country'])
            report.check('review.country_provenance', ['user', 'Austria'], [edited['field_basis']['study_country'], edited['original']['study_country']])
            education.get_by_role('button', name='Исправить', exact=True).click()
            page.get_by_role('button', name='Вернуть исходное значение (Austria)', exact=True).click()
            page.get_by_role('button', name='Сохранить правку').click()
            expect(page.locator('#edit-dialog')).to_be_hidden()
            state = workspace()
            report.check('review.restored_country', 'record', state['fact_basis']['study_country'])
            keys = sorted(control.get_attribute('name') for control in page.locator('#question-list input, #question-list select').all())
            report.check('questions.initial', workflow['initial_questions'], keys)
            all_controls = page.locator('#question-form select, #question-form input')
            asked = [control.get_attribute('name') for control in all_controls.all()]
            answered = answer_questionnaire(page)
            after_keys = [control.get_attribute('name') for control in all_controls.all()]
            report.check('questions.saved_remain_editable', True, answered.issubset(after_keys))
            report.check('questions.duplicated_keys', [], sorted(key for key in set(asked) if asked.count(key) > 1))
            report.check('questions.user_provenance', sorted(answered), sorted(key for key in answered if workspace()['fact_basis'].get(key) == 'user'))
            confirmed = {item['key'] for item in state['candidates'] if item['status'] == 'confirmed'
                         and any(source['level'] == 'record' for source in item['evidence'])}
            for entry in state['credentials']:
                if entry['status'] == 'confirmed' and entry['category'] in ('academic', 'vocational'):
                    confirmed.update(entry['fields'])
                    if entry['formally_documented'] and 'graduate_date' in entry['fields']:
                        confirmed.add('graduated_within_3_years')
            report.check('questions.confirmed_document_fields_requested_again', workflow['confirmed_document_fields_requested_again'],
                         sorted(set(asked) & confirmed))
            page.get_by_role('button', name='К маршрутам').click()
            page.locator('#results-panel').wait_for()
            final = workspace()
            blue = next(item for item in final['assessment']['routes'] if item['id'] == 'blue_card')
            report.check('route.BlueCard', workflow['blue_card_final'], blue['status'])
            salary = next(item for item in blue['requirements'] if item['id'] == 'salary')
            report.check('route.salary_requirement', workflow['salary_requirement_final'], salary['status'])
            report.check('route.official_source', workflow['official_source'], salary['source'].startswith('https://www.make-it-in-germany.com/') and bool(salary['checked_on']))
            visible_route_ids = [card.get_attribute('data-route-id') for card in page.locator('#route-list > .route-card').all()]
            report.check('route.recommended_at_top', [item['id'] for item in final['assessment']['routes'][:3]], visible_route_ids)
            more = page.locator('#other-routes')
            expect(more).not_to_have_attribute('open', '')
            more.locator('summary').first.click()
            expect(more.locator('article').first).to_be_visible()
            more.locator('summary').first.click()
            page.go_back()
            expect(page.locator('#review-panel')).to_be_visible()
            page.go_forward()
            expect(page.locator('#results-panel')).to_be_visible()
            report.check('navigation.retains_answers', sorted(answered), sorted(workspace()['answers']))
            report.check('browser.no_horizontal_overflow', True, page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            export = page.get_by_role('button', name='Сохранить PDF')
            selector = page.get_by_label('Формат PDF')
            route_names = [route['title'].partition(' (§')[0] for route in final['assessment']['routes']]
            report.check('pdf.default_is_short', 'short', selector.input_value())
            for mode in ('short', 'full'):
                selector.select_option(mode)
                with page.expect_download() as event:
                    export.click()
                download = event.value
                report.check(f'pdf.{mode}.filename', f'Germany-Visa-AI-{mode}.pdf', download.suggested_filename)
                with pymupdf.open(download.path()) as document:
                    printable = ' '.join(' '.join(part.get_text().split()) for part in document)
                    links = {item.get('uri', '') for part in document for item in part.get_links()}
                    pages = len(document)
                    if mode == 'short':
                        # This fixture is deliberately content-rich. Reject a mostly empty carry-over page.
                        utilization = []
                        for part in document:
                            body = pymupdf.Rect(0, 0, part.rect.width, part.rect.height - 26)
                            words = part.get_text('words', clip=body)
                            used = max((word[3] for word in words), default=0) - min(
                                (word[1] for word in words), default=0)
                            utilization.append(len(words) >= 120 and used >= (part.rect.height - 100) * 0.5)
                        report.check('pdf.short.no_sparse_pages', True, all(utilization))
                    report.check(f'pdf.{mode}.text_inside_margins', True, all(
                        25 <= word[0] < word[2] <= part.rect.width - 25
                        and 25 <= word[1] < word[3] <= part.rect.height - 10
                        for part in document for word in part.get_text('words')
                    ))
                report.check(f'pdf.{mode}.page_count', True, 2 <= pages <= 5 if mode == 'short' else 1 < pages < 39)
                headings = route_names[:3] if mode == 'short' else route_names
                report.check(f'pdf.{mode}.route_headings', headings, [title for title in route_names if title in printable])
                report.check(f'pdf.{mode}.no_local_address', True, not re.search(r'localhost|127\.0\.0\.1', printable, re.I))
                report.check(f'pdf.{mode}.profile_and_cyrillic', True, all(
                    word in printable for word in ('Профиль', 'Ваши ответы', '240 ECTS', 'резюме или самооценка', 'документ')
                ) and '\ufffd' not in printable)
                report.check(f'pdf.{mode}.clickable_official_links', True,
                             salary['source'] in links and all(url.startswith('https://') for url in links))
                report.check(f'pdf.{mode}.common_fee_once', 1, printable.count('Национальная виза'))
                if mode == 'short':
                    report.check('pdf.short.actions_documents_and_expenses', True,
                                 all(label in printable for label in ('Недостающие документы', 'Расходы', 'Персональный план действий')))
                    report.check('pdf.short.work_and_internships', True,
                                 all(label in printable for label in ('Периоды работы', 'Стажировки', 'Example Laboratory',
                                                                       'Example Studio', '2021-09', '2021-11')))
                    current, future = final['assessment']['threshold_schedule']
                    standard, reduced = current['annual_eur'][:2]
                    expected = (f'{standard:,.0f}'.replace(',', ' ') + ' €',
                                f'{reduced:,.2f}'.replace(',', ' ').replace('.', ',') + ' €')
                    report.check('pdf.short.blue_card_thresholds', True, all(
                        value in printable for value in ('Зарплатные пороги Blue Card', *expected, future['from'],
                                                          'расчётные суммы, публикация ещё не подтверждена')))
                else:
                    report.check('pdf.full.study_funding_arithmetic', True, bool(re.search(r'11\s*904\s*€', printable)))
                    report.check('pdf.full.distinct_validity_dates', True, all(value in printable for value in ('2026-12-31', '2027-01-01')))
                    report.check('pdf.full.legal_bases', True, '§ 18g(2)' in printable and '§ 16d(3)' in printable
                                 and any('bmas.de/' in link for link in links))
                    with pymupdf.open(download.path()) as document:
                        report.check('pdf.full.no_sparse_page', True, min(
                            sum(bool(line.strip()) for line in part.get_text().splitlines()) - 2 for part in document
                        ) >= 10)
            page.get_by_role('button', name='Очистить', exact=True).click()
            page.get_by_role('button', name='Очистить данные', exact=True).click()
            page.locator('#upload-panel').wait_for()
            reset = workspace()
            report.check('workspace.reset', workflow['reset_clears_workspace'], not (reset['documents'] or reset['credentials'] or reset['answers']))
        finally:
            report.check('browser.external_requests', workflow['external_browser_requests'], outer_errors)
            report.check('browser.page_errors', workflow['page_errors'], page_errors)
            context.close()
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8012')
    parser.add_argument('--result', type=Path, required=True)
    parser.add_argument('--mobile', action='store_true')
    args = parser.parse_args()
    url = args.url.rstrip('/')
    parts = urlsplit(url)
    if parts.scheme != 'http' or parts.hostname != '127.0.0.1' or parts.path or parts.query or parts.username or parts.fragment:
        parser.error('UAT accepts a loopback HTTP origin only')
    password = os.environ.get('VISA_V2_PASSWORD')
    if not password:
        parser.error('Set VISA_V2_PASSWORD for the preview before running')
    expected = json.loads((ROOT / 'uat_expected_v2.json').read_text(encoding='utf-8'))
    report = Report()
    try:
        run(url, password, expected, report, {'width': 390, 'height': 844} if args.mobile else {'width': 1400, 'height': 900},
            args.result.with_suffix('.snapshot.json'))
    except Exception as exc:
        report.check('workflow.completed', True, f'{type(exc).__name__}: {exc}')
    finally:
        report.write(args.result)
    return int(any(row['result'] != 'PASS' for row in report.rows))


if __name__ == '__main__':
    sys.exit(main())
