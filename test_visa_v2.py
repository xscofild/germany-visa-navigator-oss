import os
import io
import shutil
import subprocess
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from visa_v2.app import create_app, parse_in_worker
from visa_v2.documents import DocumentError, DocumentText, Section, read_document
from visa_v2.local_ai import OllamaOutputError
from visa_v2.profile import Extraction, build_profile, complete_experience_months, extract_facts, quote_location


def docx(text):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr('word/document.xml', f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{text}</w:body></w:document>')
    return output.getvalue()


class DocumentTests(unittest.TestCase):
    def test_parent_removes_ocr_scratch_on_timeout(self):
        scratch = []

        def expire(data=None, timeout=None):
            if timeout is None:
                return b'', b''
            (scratch[0] / 'synthetic-ocr.txt').write_text('test fixture', encoding='utf-8')
            raise subprocess.TimeoutExpired('parser_worker', timeout)

        with patch('visa_v2.app.subprocess.Popen') as start, patch('visa_v2.app.os.killpg', create=True):
            worker = start.return_value.__enter__.return_value
            worker.communicate.side_effect = expire
            start.side_effect = lambda *args, **kwargs: (scratch.append(Path(kwargs['env']['TMPDIR']))
                                                           or start.return_value)
            with self.assertRaises(DocumentError):
                parse_in_worker(b'fixture', '.pdf')
            self.assertNotIn('VISA_V2_PASSWORD', start.call_args.kwargs['env'])
        self.assertEqual(len(scratch), 1)
        self.assertFalse(scratch[0].exists())
    def test_document_table_retains_row_evidence(self):
        document = read_document(docx('<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Qualifikation</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Master of Science</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'), 'table.docx')
        self.assertIn('Qualifikation | Master of Science', document.sections[0].text)
        self.assertIn('строка 1', document.sections[0].location)

    def test_extension_does_not_convert_arbitrary_data(self):
        with self.assertRaises(DocumentError):
            read_document(b'arbitrary', 'photo.webp')

    def test_docx_rejects_active_content_parts_without_reading_them(self):
        base = docx('<w:p><w:r><w:t>Fictional qualification</w:t></w:r></w:p>')
        for name in ('word/vbaProject.bin', 'word/activeX/placeholder.xml', 'word/embeddings/placeholder.bin'):
            with self.subTest(name=name):
                document = io.BytesIO(base)
                with zipfile.ZipFile(document, 'a', zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(name, 'inert fixture')
                with self.assertRaisesRegex(DocumentError, 'без макросов и вложенных объектов'):
                    read_document(document.getvalue(), 'fixture.docx')

    def test_pdf_reads_visible_pages_without_processing_attachments(self):
        page_text = 'Synthetic CV page with an employment history, education, and readable qualifications.'
        hidden = b'SYNTHETIC_ATTACHMENT_CONTENT_MUST_STAY_OUT_OF_ANALYSIS'
        for attachment_location in ('catalog', 'annotation'):
            with self.subTest(attachment_location=attachment_location), pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text((35, 50), page_text)
                if attachment_location == 'catalog':
                    pdf.embfile_add('fixture.txt', hidden)
                else:
                    page.add_file_annot((35, 90), hidden, 'annotation-fixture.txt')
                data = pdf.tobytes()
                document = parse_in_worker(data, '.pdf')
                self.assertEqual(document.page_count, 1)
                self.assertEqual([section.text for section in document.sections], [page_text])
                self.assertTrue(any('Вложения PDF пропущены' in warning for warning in document.warnings))

    def test_pdf_with_editing_restrictions_opens_without_an_opening_password(self):
        page_text = 'Synthetic PDF with owner editing restrictions and an accessible text layer.'
        for with_attachment in (False, True):
            with self.subTest(with_attachment=with_attachment), pymupdf.open() as pdf:
                pdf.new_page().insert_text((35, 50), page_text)
                if with_attachment:
                    pdf.embfile_add('fixture.txt', b'SYNTHETIC_ATTACHMENT')
                data = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='synthetic-owner', user_pw='',
                                   permissions=pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_PRINT)
                with pymupdf.open(stream=data, filetype='pdf') as restricted:
                    self.assertFalse(restricted.needs_pass)
                    self.assertFalse(restricted.permissions & pymupdf.PDF_PERM_MODIFY)
                result = parse_in_worker(data, '.pdf')
                self.assertEqual(result.sections[0].text, page_text)

    def test_pdf_requiring_an_opening_password_is_rejected(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((35, 50), 'Synthetic page with a password required to open it.')
            data = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw='synthetic-owner', user_pw='synthetic-reader')
        with self.assertRaisesRegex(DocumentError, 'пароль для открытия'):
            parse_in_worker(data, '.pdf')

    def test_pdf_traverses_all_fifty_pages_and_rejects_fifty_one(self):
        with pymupdf.open() as pdf:
            for number in range(1, 51):
                pdf.new_page().insert_text((35, 50), f'Page marker {number}. Synthetic academic diploma supplement text.')
            start = time.perf_counter()
            document = parse_in_worker(pdf.tobytes(), '.pdf')
            self.assertEqual(document.page_count, 50)
            self.assertIn('Page marker 50', document.sections[-1].text)
            self.assertLess(time.perf_counter() - start, 15)
            pdf.new_page()
            with self.assertRaises(DocumentError):
                read_document(pdf.tobytes(), 'too-long.pdf')

    def test_docx_document_type_is_rejected(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types/>')
            archive.writestr('word/document.xml', '<!DOCTYPE document><document/>')
        with self.assertRaises(DocumentError):
            read_document(output.getvalue(), 'unsafe.docx')

    @unittest.skipUnless(shutil.which('tesseract'), 'requires Tesseract and DejaVu Sans')
    def test_ocr_reads_multilingual_photos_and_mixed_pdf(self):
        image = Image.new('RGB', (1800, 640), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(os.getenv('VISA_TEST_FONT', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'), 58)
        draw.multiline_text((55, 90), 'SPRACHZERTIFIKAT B2\nMASTER OF SCIENCE\nДИПЛОМ МАГИСТРА', fill='black', font=font, spacing=18)
        for format, extension in [('PNG', 'png'), ('JPEG', 'jpg'), ('WEBP', 'webp')]:
            with self.subTest(format=format):
                stream = io.BytesIO()
                image.save(stream, format=format)
                document = read_document(stream.getvalue(), f'certificate.{extension}')
                self.assertIn('MASTER OF SCIENCE', document.sections[0].text)
        stream = io.BytesIO()
        image.save(stream, format='PNG')
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((40, 72), 'A synthetic cover page with a typed education record and a scan.')
            page = pdf.new_page(width=900, height=320)
            page.insert_image(page.rect, stream=stream.getvalue())
            result = parse_in_worker(pdf.tobytes(), '.pdf')
        self.assertEqual(result.page_count, 2)
        self.assertIn('SPRACHZERTIFIKAT B2', result.sections[1].text)
        self.assertIn('МАГИСТРА', result.sections[1].text)


class SyntheticModel:
    def extract(self, prompt, content, schema):
        return {'kind': 'cv', 'facts': [
            {'key': 'qualification_name', 'value': 'Master of Science', 'quote': 'Master of Science'},
            {'key': 'gross_annual_salary_eur', 'value': 99999, 'quote': 'Master of Science'},
            {'key': 'qualification_name', 'value': 'Imaginary degree', 'quote': 'Imaginary degree'},
        ], 'periods': [
            {'employer': 'Firma A', 'role': 'Engineer', 'start': '2022-01', 'end': '2023-12', 'quote': 'Firma A Engineer 2022-01–2023-12'},
            {'employer': 'Firma B', 'role': 'Engineer', 'start': '2023-01', 'end': '2024-12', 'quote': 'Firma B Engineer 2023-01–2024-12'},
        ]}


class ProfileTests(unittest.TestCase):
    @staticmethod
    def fixed_model(kind, facts=(), periods=()):
        class FixedModel:
            def extract(self, prompt, content, schema):
                return {'kind': kind, 'facts': facts, 'periods': periods}
        return FixedModel()

    def test_diploma_keeps_field_award_date_and_explicit_duration(self):
        text = ('Degree awarded: Master of Science, 20 June 2018.\n'
                'Field of study: Applied Physics\n'
                'Standard duration of study: 4 years and 6 months.\n'
                'Translation issued on 12 January 2024.')
        facts = [
            {'key': 'field_of_study', 'value': 'Applied Physics', 'quote': 'Field of study: Applied Physics'},
            {'key': 'graduate_date', 'value': '2018-06-20', 'quote': 'Degree awarded: Master of Science, 20 June 2018.'},
            {'key': 'graduate_date', 'value': '2024-01-12', 'quote': 'Translation issued on 12 January 2024.'},
            {'key': 'training_duration_years', 'value': 4.5, 'quote': 'Standard duration of study: 4 years and 6 months.'},
        ]
        extraction = extract_facts(DocumentText(1, [Section('стр. 1', text)]), self.fixed_model('degree', facts), work_date=date(2026, 11, 29))
        self.assertEqual({item['key']: item['value'] for item in extraction.facts}, {
            'field_of_study': 'Applied Physics', 'graduate_date': '2018-06-20', 'training_duration_years': 4.5,
        })

    def test_work_dates_are_paired_and_year_only_dates_keep_their_precision(self):
        first = 'Muster GmbH · Engineer\n09/2018 – 2022'
        second = 'Test GmbH · Analyst\n01/2023 – 07/2025'
        periods = [
            {'employer': 'Muster GmbH', 'role': 'Engineer', 'start': '2018-09', 'end': '2022', 'quote': first},
            {'employer': 'Muster GmbH', 'role': 'Engineer', 'start': '2018-09', 'end': '2025-07', 'quote': first + '\n' + second},
        ]
        profile = extract_facts(DocumentText(1, [Section('стр. 1', first + '\n' + second)]), self.fixed_model('cv', periods=periods), work_date=date(2026, 11, 29))
        self.assertEqual([(item['start'], item['end']) for item in profile.periods], [('2018-09', '2022')])

    def test_dated_education_is_excluded_but_paid_roles_at_a_university_are_kept(self):
        university = 'Fictional University'
        education = '2018–2021 | Bachelor of Engineering | Fictional University'
        employment = '09/2021–08/2023 | Student Research Assistant | Fictional University'
        periods = [
            {'employer': university, 'role': 'Bachelor of Engineering', 'start': '2018', 'end': '2021', 'quote': education},
            {'employer': university, 'role': 'Student Research Assistant', 'start': '2021-09', 'end': '2023-08', 'quote': employment},
        ]
        document = DocumentText(1, [Section('стр. 1', education + '\n' + employment)])
        output = extract_facts(document, self.fixed_model('cv', periods=periods), work_date=date(2026, 11, 29))
        self.assertEqual([item['role'] for item in output.periods], ['Student Research Assistant'])

    def test_explicit_study_years_are_kept_separate_from_program_duration(self):
        text = 'Bachelor of Engineering, Technical University, 2015–2019\nTechnical Consultant 2020–2023'
        result = extract_facts(DocumentText(1, [Section('стр. 1', text)]), self.fixed_model('cv'), work_date=date(2026, 11, 29))
        self.assertEqual([(item['key'], item['value']) for item in result.facts], [('study_period', '2015/2019')])
        profile = build_profile([('cv', 'cv.pdf', result)], {}, {}, {}, date(2026, 11, 29))
        self.assertEqual(profile['candidates'][0]['duration_months'], [36, 59])
        self.assertNotIn('training_duration_years', profile['facts'])

    def test_focused_diploma_pass_recovers_fields_from_separate_pages(self):
        class Model:
            def extract(self, prompt, content, schema):
                facts = []
                if 'excerpts were selected' in prompt:
                    facts = [
                        {'key': 'field_of_study', 'value': 'Applied Physics', 'quote': 'Field of study: Applied Physics'},
                        {'key': 'graduate_date', 'value': '2018-06-20', 'quote': 'Degree awarded 20 June 2018'},
                    ]
                return {'kind': 'degree', 'facts': facts, 'periods': []}
        document = DocumentText(2, [Section('стр. 1', 'Degree awarded 20 June 2018'), Section('стр. 2', 'Field of study: Applied Physics')])
        result = extract_facts(document, Model(), work_date=date(2026, 11, 29))
        self.assertCountEqual([(item['key'], item['location']) for item in result.facts], [('graduate_date', 'стр. 1'), ('field_of_study', 'стр. 2')])

    def test_invalid_structured_reply_gets_one_compact_retry(self):
        result = {'kind': 'cv', 'facts': [], 'periods': []}
        model = self.fixed_model('cv')
        with patch.object(model, 'extract', side_effect=[OllamaOutputError('invalid'), result]) as extract:
            output = extract_facts(DocumentText(1, [Section('стр. 1', 'Synthetic resume')]), model, work_date=date(2026, 11, 29))
        self.assertEqual(output.kind, 'cv')
        self.assertEqual(extract.call_count, 2)
        self.assertIn('Keep output compact', extract.call_args.args[0])

    def test_bilingual_cv_copies_and_pending_periods_do_not_duplicate_experience(self):
        today = date(2026, 11, 29)
        first = {'employer': 'Muster GmbH', 'role': 'Engineer', 'start': '2022-01-01', 'end': '2025-01-31',
                 'quote': 'Synthetic work record', 'location': 'стр. 1', 'kind': 'cv'}
        second = first | {'role': 'Ingenieur'}
        other = first | {'employer': 'Test GmbH', 'start': '2025-02-01', 'end': '2025-03-01'}
        docs = [('en', 'cv-en.pdf', Extraction('cv', 1, periods=[first])),
                ('de', 'cv-de.pdf', Extraction('cv', 1, periods=[second, other]))]
        candidates = build_profile(docs, {}, {}, {}, today)['experience']['periods']
        self.assertEqual(len(candidates), 2)
        self.assertEqual(len(candidates[0]['evidence']), 2)
        identifier = candidates[0]['id']
        reviewed = build_profile(docs, {identifier: 'confirmed'}, {}, {identifier: True}, today)
        self.assertEqual(reviewed['facts']['relevant_experience_years_last_5'], 37 / 12)
        self.assertEqual(len(reviewed['experience']['periods']), 2)

    def test_confirmed_diploma_date_resolves_the_recent_graduate_question(self):
        today = date(2026, 11, 29)
        evidence = {'location': 'стр. 1', 'kind': 'degree'}
        entries = [evidence | {'key': 'education_type', 'value': 'academic', 'quote': 'Master of Science'},
                   evidence | {'key': 'graduate_date', 'value': '2018-06-20', 'quote': 'Degree awarded 20 June 2018'}]
        docs = [('degree', 'degree.pdf', Extraction('degree', 1, entries))]
        candidates = build_profile(docs, {}, {}, {}, today)['credentials']
        decisions = {item['id']: 'confirmed' for item in candidates}
        self.assertIs(build_profile(docs, decisions, {}, {}, today)['facts']['graduated_within_3_years'], False)

    def test_evidence_can_cross_adjacent_paragraphs_without_skipping_text(self):
        sections = [Section(f'абзац {index}', value) for index, value in enumerate(('Muster GmbH', 'Ingenieur', '01.04.2020 – 30.06.2022'), 1)]
        self.assertEqual(quote_location('Muster GmbH Ingenieur 01.04.2020 – 30.06.2022', sections), 'абзац 1–абзац 3')
        self.assertIsNone(quote_location('Muster GmbH 01.04.2020 – 30.06.2022', sections))

    def test_evidence_rejects_hallucination_and_unrelated_salary(self):
        extraction = self.extract_sample()
        profile = build_profile([('d1', 'cv.docx', extraction)], {}, {}, {}, date(2026, 11, 29))
        self.assertEqual([candidate['value'] for candidate in profile['candidates']], ['Master of Science'])

    def test_months_are_merged_and_only_reviewed_periods_count(self):
        documents = [('d1', 'cv.docx', self.extract_sample())]
        before = build_profile(documents, {}, {}, {}, date(2026, 11, 29))
        decisions = {item['id']: 'confirmed' for item in before['experience']['periods']}
        relevance = {key: True for key in decisions}
        self.assertEqual(before['experience']['total_months'], 0)
        after = build_profile(documents, decisions, {}, relevance, date(2026, 11, 29))
        self.assertEqual(after['experience']['total_months'], 34)
        self.assertEqual(after['experience']['documented_months'], 0)
        self.assertEqual(after['experience']['relevant_months_last_5'], 34)
        self.assertEqual(after['experience']['credited_months_last_5'], 34)
        self.assertEqual(after['facts']['relevant_experience_years_last_5'], 34 / 12)
        self.assertEqual(after['fact_basis']['relevant_experience_years_last_5'], 'user')

    def test_corrected_dates_are_not_counted_as_employer_evidence(self):
        date_of_check = date(2026, 12, 3)
        interval = {'start': '2024-01-15', 'end': '2026-01-15', 'employer': 'Example Lab',
                    'role': 'Technician', 'quote': 'Example Lab Technician 2024-01-15 — 2026-01-15',
                    'location': 'стр. 1', 'kind': 'employment_reference'}
        documents = [('ref', 'reference.pdf', Extraction('employment_reference', 1, periods=[interval]))]
        period, = build_profile(documents, {}, {}, {}, date_of_check)['experience']['periods']
        decisions = {period['id']: 'confirmed'}
        checked = build_profile(documents, decisions, {}, {}, date_of_check)['experience']
        self.assertEqual(checked['total_months'], 24)
        self.assertEqual(checked['documented_months'], 24)
        corrected = build_profile(documents, decisions, {}, {}, date_of_check,
                                  corrections={period['id']: {'end': '2026-02-15'}})['experience']
        self.assertEqual(corrected['total_months'], 25)
        self.assertEqual(corrected['documented_months'], 0)

    def test_short_intervals_cannot_become_two_months_of_employment(self):
        self.assertEqual(complete_experience_months([{'start':'2026-01-31', 'end':'2026-02-01'}], date(2026, 11, 29), 5), 0)

    def test_reviewed_cv_language_is_a_claim_until_proof_or_answer(self):
        work_date = date(2026, 11, 29)
        entry = {'key': 'german_level', 'value': 'B2', 'quote': 'Deutsch B2', 'location': 'стр. 1', 'kind': 'cv'}
        cv = ('cv', 'cv.pdf', Extraction('cv', 1, [entry]))
        candidate, = build_profile([cv], {}, {}, {}, work_date)['candidates']
        decision = {candidate['id']: 'confirmed'}
        self.assertNotIn('german_level', build_profile([cv], decision, {}, {}, work_date)['facts'])
        cert = ('certificate', 'cert.pdf', Extraction('language_certificate', 1, [entry | {'kind': 'language_certificate'}]))
        self.assertEqual(build_profile([cv, cert], decision, {}, {}, work_date)['facts']['german_level'], 'B2')

    def test_declared_current_salary_is_requested_with_multiple_offers(self):
        work_date = date(2026, 11, 29)
        entry = {'key': 'gross_annual_salary_eur', 'value': 52320, 'quote': 'Bruttojahresgehalt: 52320 EUR',
                 'location': 'абзац 3', 'kind': 'job_offer'}
        first = ('one', 'first.docx', Extraction('job_offer', None, [entry]))
        second = ('two', 'second.docx', Extraction('job_offer', None))
        candidate, = build_profile([first], {}, {}, {}, work_date)['candidates']
        decision = {candidate['id']: 'confirmed'}
        self.assertEqual(build_profile([first], decision, {}, {}, work_date)['facts']['gross_annual_salary_eur'], 52320)
        self.assertNotIn('gross_annual_salary_eur', build_profile([first, second], decision, {}, {}, work_date)['facts'])

    def extract_sample(self):
        data = docx('<w:p><w:r><w:t>Master of Science\nFirma A Engineer 2022-01–2023-12\nFirma B Engineer 2023-01–2024-12</w:t></w:r></w:p>')
        return extract_facts(read_document(data, 'cv.docx'), SyntheticModel(), work_date=date(2026, 11, 29))


class WorkspaceTests(unittest.TestCase):
    base = 'http://127.0.0.1'
    mutation = {'X-Visa-Workspace': '1'}

    def setUp(self):
        self.app = create_app(model=SyntheticModel(), password='', require_auth=False, public_origin='')
        self.client = self.enterContext(TestClient(self.app, base_url=self.base))
        self.assertEqual(self.client.get('/api/workspace').status_code, 200)
        self.resume = docx('<w:p><w:r><w:t>Master of Science</w:t></w:r></w:p>')

    def upload(self, name='resume.docx', content=None, **headers):
        return self.client.post('/api/documents', content=self.resume if content is None else content,
                                headers=self.mutation | {'X-Document-Name': name} | headers)

    def test_pdf_export_defaults_to_short_and_uses_only_the_current_session(self):
        self.assertEqual(self.client.get('/api/report.pdf').status_code, 409)
        reviewed = self.client.patch('/api/review', headers=self.mutation, json={'answers': {'age': 37, 'visa_goal': 'training'}})
        self.assertEqual(reviewed.status_code, 200)
        for endpoint, mode, heading in (
            ('/api/report.pdf', 'short', 'Краткий отчёт'),
            ('/api/report.pdf?format=full', 'full', 'Полный отчёт'),
        ):
            with self.subTest(format=mode):
                result = self.client.get(endpoint)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.headers['Content-Type'], 'application/pdf')
                self.assertEqual(result.headers['Cache-Control'], 'no-store')
                self.assertIn(f'Germany-Visa-AI-{mode}.pdf', result.headers['Content-Disposition'])
                with pymupdf.open(stream=result.content, filetype='pdf') as pdf:
                    text = ' '.join(' '.join(page.get_text().split()) for page in pdf)
                    self.assertIn(heading, text)
                    self.assertIn('Возраст — 37', text)
                    self.assertNotIn('127.0.0.1', text)
                    if mode == 'short':
                        self.assertTrue(3 <= len(pdf) <= 5)
        self.assertEqual(self.client.get('/api/report.pdf?format=unknown').status_code, 422)
        other = TestClient(self.app, base_url=self.base)
        self.addCleanup(other.close)
        self.assertEqual(other.get('/api/report.pdf').status_code, 409)
        self.assertEqual(other.get('/api/workspace').status_code, 200)
        self.assertEqual(other.get('/api/report.pdf').status_code, 409)

    def test_job_isolates_unreadable_file_and_allows_review_and_reset(self):
        self.assertEqual(self.upload('bad.pdf', b'%PDF-invalid test input').status_code, 201)
        self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.client.post('/api/analyze', headers=self.mutation).status_code, 202)
        deadline = time.monotonic() + 12
        while (state := self.client.get('/api/workspace').json())['busy'] and time.monotonic() < deadline:
            time.sleep(0.04)
        self.assertFalse(state['busy'])
        self.assertEqual([item['status'] for item in state['documents']], ['error', 'analyzed'])
        candidate, = state['candidates']
        self.assertEqual(candidate['status'], 'pending')
        self.assertEqual(candidate['evidence'][0]['name'], 'resume.docx')
        self.assertNotIn('text', state['documents'][1])
        response = self.client.patch('/api/review', json={'decisions': {candidate['id']: 'confirmed'}, 'answers': {'age': 30}}, headers=self.mutation)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['candidates'][0]['status'], 'confirmed')
        other = TestClient(self.app, base_url=self.base)
        self.addCleanup(other.close)
        self.assertEqual(other.get('/api/workspace').json()['documents'], [])
        self.assertEqual(other.delete('/api/documents/' + state['documents'][1]['id'], headers=self.mutation).status_code, 404)
        removed = self.client.delete('/api/documents/' + state['documents'][1]['id'], headers=self.mutation)
        self.assertEqual(removed.json()['candidates'], [])
        self.assertEqual(self.client.delete('/api/workspace', headers=self.mutation).json()['documents'], [])

    def test_negative_requests_and_type_checks(self):
        self.assertEqual(self.upload(name='%2Ftmp%2Fresume.docx').status_code, 400)
        self.assertEqual(self.upload(content=b'not a docx').status_code, 422)
        self.assertEqual(self.upload(**{'Content-Length': str(25 * 1024 * 1024 + 1)}).status_code, 413)
        self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.upload().status_code, 409)
        for fields in ({'third_country_national': 1}, {'age': True}, {'age': 120.01}, {'age': {}}, {'unknown': 1}):
            response = self.client.patch('/api/review', json={'answers': fields}, headers=self.mutation)
            self.assertEqual(response.status_code, 422)
        response = self.client.patch('/api/review', json={'answers': {'age': 35, 'job_offer': False}}, headers=self.mutation)
        self.assertEqual(response.json()['answers'], {'age': 35, 'job_offer': False})

    def test_field_corrections_are_validated_and_preserve_the_source(self):
        period = {'employer': 'Example Laboratory', 'role': 'Technician', 'start': '2019', 'end': '2021',
                  'quote': 'Technician | Example Laboratory | 2019–2021', 'location': 'page 1', 'kind': 'cv'}
        certificate = {'key': 'german_level', 'value': 'B2', 'quote': 'Gesamtergebnis Deutsch B2',
                       'location': 'page 2', 'kind': 'language_certificate'}
        with patch('visa_v2.app.extract_facts', return_value=Extraction('cv', 2, facts=[certificate], periods=[period])):
            self.assertEqual(self.upload().status_code, 201)
            self.assertEqual(self.client.post('/api/analyze', headers=self.mutation).status_code, 202)
            deadline = time.monotonic() + 12
            while (state := self.client.get('/api/workspace').json())['busy'] and time.monotonic() < deadline:
                time.sleep(0.04)
        original, = state['experience']['periods']
        language, = state['candidates']
        self.assertEqual(original['missing_months'], ['start', 'end'])
        change = lambda payload: self.client.patch('/api/review', json=payload, headers=self.mutation)
        invalid = change({'corrections': {original['id']: {'start': '2023-02', 'end': '2021-07'}}, 'answers': {'age': 30}})
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(self.client.get('/api/workspace').json()['answers'], {})
        reviewed = change({'decisions': {original['id']: 'confirmed', language['id']: 'confirmed'},
                           'corrections': {original['id']: {'start': '2019-03', 'end': '2021-07'}, language['id']: {'german_level': 'C1'}}})
        self.assertEqual(reviewed.status_code, 200)
        updated = reviewed.json()
        self.assertEqual(updated['experience']['total_months'], 27)
        self.assertEqual(updated['experience']['periods'][0]['evidence'], original['evidence'])
        self.assertEqual(updated['experience']['periods'][0]['original'], {'start': '2019', 'end': '2021'})
        corrected = updated['candidates'][0]
        self.assertEqual((corrected['value'], corrected['basis'], corrected['original']), ('C1', 'user', {'german_level': 'B2'}))
        self.assertEqual(updated['fact_basis']['german_level'], 'user')
        restored = change({'corrections': {language['id']: {'german_level': None}}}).json()
        self.assertEqual(restored['fact_basis']['german_level'], 'record')
        self.assertEqual(restored['candidates'][0]['value'], 'B2')

    def test_rejects_foreign_hosts_sites_and_mutations_without_header(self):
        self.assertEqual(self.client.get('/', headers={'Host':'attacker.invalid'}).status_code, 400)
        self.assertEqual(self.client.delete('/api/workspace').status_code, 403)
        self.assertEqual(self.client.delete('/api/workspace', headers=self.mutation | {'Origin':'https://other.invalid'}).status_code, 403)
        response = self.client.get('/api/workspace')
        self.assertIn('HttpOnly', response.headers['Set-Cookie'])
        self.assertIn('SameSite=strict', response.headers['Set-Cookie'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertNotIn('unsafe-inline', response.headers['Content-Security-Policy'])

    def test_required_auth_and_secure_session_cookie_for_tls_origin(self):
        password = 'synthetic-password-for-unit-test'
        with self.assertRaises(RuntimeError):
            create_app(password='weak', require_auth=True)
        app = create_app(password=password, require_auth=True, public_origin='https://visa.example')
        with TestClient(app, base_url='https://visa.example') as client:
            self.assertEqual(client.get('/api/workspace').status_code, 401)
            response = client.get('/api/workspace', auth=('family', password))
            self.assertEqual(response.status_code, 200)
            self.assertIn('Secure', response.headers['Set-Cookie'])

    def test_exhausted_workspaces_are_bounded(self):
        with patch('visa_v2.app.SESSION_LIMIT', 1):
            other = TestClient(self.app, base_url=self.base)
            self.addCleanup(other.close)
            self.assertEqual(other.get('/api/workspace').status_code, 429)

    def test_pending_data_budget_applies_across_workspaces(self):
        with patch('visa_v2.app.GLOBAL_PENDING_LIMIT', len(self.resume)):
            self.assertEqual(self.upload().status_code, 201)
            other = TestClient(self.app, base_url=self.base)
            self.addCleanup(other.close)
            self.assertEqual(other.get('/api/workspace').status_code, 200)
            response = other.post('/api/documents', content=self.resume, headers=self.mutation | {'X-Document-Name': 'other.docx'})
            self.assertEqual(response.status_code, 429)
