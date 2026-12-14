import unittest
from datetime import date
from jsonschema import Draft202012Validator

from visa_v2.documents import DocumentText, Section
from visa_v2.profile import Extraction, build_profile, extract_facts


TODAY = date(2026, 11, 29)


class TimelineModel:
    def extract(self, prompt, content, schema):
        if 'records' in schema['properties']:
            return {'records': [
                {'category': 'internship', 'institution': 'Example Studio', 'title': 'QA Intern', 'specialty': '',
                 'start': '2023-09', 'end': '2023-11', 'quote': 'Sep–Nov 2023 | QA Intern | Example Studio'},
            ]}
        return {'kind': 'cv', 'facts': [], 'periods': [
            {'employer': 'Example Services', 'role': 'Quality Analyst', 'start': '2024-01', 'end': '2025-03',
             'quote': '01/2024–03/2025 | Quality Analyst | Example Services'},
            {'employer': 'Example Technical University', 'role': 'Networks and Communications', 'start': '2016', 'end': '2020',
             'quote': '2016–2020 | Networks and Communications | Example Technical University'},
            {'employer': 'Example Academy', 'role': 'QA Automation', 'start': '2021', 'end': '2022',
             'quote': '2021–2022 | QA Automation | Example Academy'},
        ]}


class ActivityTests(unittest.TestCase):
    def test_source_language_dates_do_not_discard_valid_cv_fields(self):
        quote = 'Sep–Nov 2021 | QA Intern | Example Studio'

        class Model:
            def __init__(self, start):
                self.start = start

            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    result = {'records': []}
                else:
                    result = {'kind': 'cv',
                              'facts': [{'key': 'english_level', 'value': 'B2', 'quote': 'English B2'}],
                              'periods': [{'employer': 'Example Studio', 'role': 'QA Intern',
                                           'start': self.start, 'end': 'Nov 2021', 'quote': quote}]}
                Draft202012Validator(schema).validate(result)
                return result

        fixture = DocumentText(1, [Section('page', f'Work experience\n{quote}\nLanguages\nEnglish B2')])
        for value, expected in (('Sep', [('2021-09', '2021-11')]), ('Sep 2022', []), ('2021-08', [])):
            with self.subTest(value=value):
                result = extract_facts(fixture, Model(value), work_date=TODAY)
                self.assertEqual([(row['start'], row['end']) for row in result.internships], expected)
                self.assertIn('B2', [row['value'] for row in result.facts])

    def test_cv_course_keeps_inline_details_and_printed_continuation(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'records': []} if 'records' in schema['properties'] else {'kind': 'cv', 'facts': [], 'periods': []}

        source = ('Education & Training\nSoftware testing course · Sample Skills Centre (02/2023–10/2023): '
                  'API validation and device compatibility\nPractical labs covered evidence review and test reporting.\n'
                  'Work experience\n2024–2025 | Test technician | Example Industries')
        result = extract_facts(DocumentText(1, [Section('page', source)]), Model(), work_date=TODAY)
        row, = result.credentials
        fields = {item['key']: item['value'] for item in row['fields']}
        self.assertEqual(row['category'], 'course')
        self.assertEqual(fields['institution'], 'Sample Skills Centre')
        self.assertEqual(fields['course_description'], 'API validation and device compatibility\n'
                         'Practical labs covered evidence review and test reporting.')

    def test_cv_dated_provider_rows_are_stable_across_model_predictions_and_document_order(self):
        incomplete = '04/2014–05/2016 Central Technical University, Example City — University Studies (no degree)'
        training = '03/2022–10/2022 North Skills Centre, Example City — Network Operations Program, lab assessment'
        source = f'Education & Training\n{incomplete}\n{training}\nHands-on practical exercises'

        class Model:
            def __init__(self, classify_rows):
                self.classify_rows = classify_rows

            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    if not self.classify_rows:
                        return {'records': []}
                    return {'records': [
                        dict(category='academic', institution='Central Technical University', title='University Studies',
                             specialty='', start='2014-04', end='2016-05', quote=incomplete),
                        dict(category='academic', institution='North Skills Centre', title='Network Operations Program',
                             specialty='', start='2022-03', end='2022-10', quote=training),
                    ]}
                return {'kind': 'cv', 'facts': [], 'periods': []}

        award = Extraction('degree', 1, [
            dict(key=key, value=value, kind='degree', quote='Synthetic degree', location='page')
            for key, value in {'qualification_name': 'Master of Science',
                               'institution': 'Open University', 'ects_credits': 240}.items()
        ])
        for classify_rows in (False, True):
            cv = extract_facts(DocumentText(1, [Section('page', source)]), Model(classify_rows), work_date=TODAY)
            for first_diploma in (False, True):
                with self.subTest(model_supplied_rows=classify_rows, first_diploma=first_diploma):
                    docs = [('cv', 'resume.pdf', cv), ('award', 'award.pdf', award)]
                    if first_diploma:
                        docs.reverse()
                    actual = build_profile(docs, {}, {}, {}, TODAY)['credentials']
                    self.assertCountEqual(
                        [(item['category'], item['fields']['institution'], item['fields'].get('ects_credits'))
                         for item in actual],
                        [('incomplete', 'Central Technical University', None), ('course', 'North Skills Centre', None),
                         ('academic', 'Open University', 240)],
                    )

    def test_cv_keeps_incomplete_studies_and_training_when_optional_ai_omits_them(self):
        class Model:
            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': []}
                return {'kind': 'cv', 'facts': [], 'periods': []}

        for training in ('QA-Weiterbildung · Example Institute, City (09/2021–06/2022): QA Automation',
                         'QA Automation | Example Institute, City    09/2021 – 06/2022\nPraktische Weiterbildung'):
            with self.subTest(training=training):
                source = ('Studium\n09/2015–06/2017 Example University, City — Studium Elektrotechnik (ohne Abschluss).\n'
                          'Weiterbildung & Zertifikate\n' + training)
                result = extract_facts(DocumentText(1, [Section('page', source)]), Model(), work_date=TODAY)
                rows = build_profile([('cv', 'resume.pdf', result)], {}, {}, {}, TODAY)['credentials']
                self.assertEqual({(item['category'],item['fields']['institution']) for item in rows},
                                 {('incomplete','Example University'),('course','Example Institute')})

    def test_degree_uses_awarding_institution_country_and_ects_not_earlier_studies(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'degree', 'facts': [
                    {'key': 'institution', 'value': 'National Technical University', 'quote': 'National Technical University'},
                ], 'periods': []}

        sections = [Section('p1', 'National Technical University\n«Northern School of Engineering»\nBachelor’s diploma'),
                    Section('p2', 'Name and status of the higher education institution awarding the qualification\n'
                            'National Technical University «Northern School of Engineering». State-owned.\n'
                            'Accredited for the degree by the Ministry of Education and Science of Armenia.\n'
                            '4 years, full-time form of studies (240.00 credits ECTS)\nMathematics: 7 ECTS'),
                    Section('p3', 'Previous studies at Central State University (City, Republic of Moldova).')]
        result = extract_facts(DocumentText(3, sections), Model(), work_date=TODAY)
        facts = {item['key']: item['value'] for item in result.facts}
        self.assertEqual(facts['institution'], 'National Technical University «Northern School of Engineering»')
        self.assertEqual(facts['study_country'], 'Armenia')
        self.assertEqual(facts['ects_credits'], 240)

    def test_unfinished_cv_studies_do_not_become_a_qualification(self):
        class Model:
            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': [{'category': 'academic', 'institution': 'Sample Institute',
                        'title': 'Studium Elektrotechnik', 'specialty': '', 'start': '2015-09', 'end': '2017-06',
                        'quote': 'Studium Elektrotechnik | Sample Institute'}]}
                return {'kind': 'cv', 'facts': [], 'periods': []}

        source = 'Studium & Weiterbildung\nStudium Elektrotechnik | Sample Institute\n09/2015 – 06/2017\nStudium ohne Abschluss.'
        extraction = extract_facts(DocumentText(1, [Section('page', source)]), Model(), work_date=TODAY)
        docs = [('cv', 'resume.pdf', extraction)]
        entry, = build_profile(docs, {}, {}, {}, TODAY)['credentials']
        self.assertEqual(entry['category'], 'incomplete')
        self.assertEqual(entry['fields']['study_period'], '2015-09/2017-06')
        self.assertNotIn('education_type', build_profile(docs, {entry['id']: 'confirmed'}, {}, {}, TODAY)['facts'])

    def test_cv_language_goal_in_parentheses_does_not_replace_current_level(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'cv', 'facts': [
                    {'key': 'german_level', 'value': 'B1', 'quote': 'Deutsch A2 (B1 in Arbeit)'},
                ], 'periods': []}

        source = 'Sprachen\nDeutsch A2 (B1 in Arbeit) · Englisch C1'
        extraction = extract_facts(DocumentText(1, [Section('page', source)]), Model(), work_date=TODAY)
        self.assertEqual({(item['key'], item['value']) for item in extraction.facts}, {('german_level', 'A2'), ('english_level', 'C1')})

    def test_cv_recovers_two_languages_written_on_one_line(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'cv', 'facts': [], 'periods': []}

        source = 'Languages\nEnglish — C1 (advanced) | German — A2 (beginner)\nGerman B2 target'
        result = extract_facts(DocumentText(1, [Section('page 1', source)]), Model(), work_date=TODAY)
        self.assertEqual([(item['key'], item['value']) for item in result.facts], [('english_level', 'C1'), ('german_level', 'A2')])

    def test_diploma_recovers_degree_commission_date_and_nominal_program_term(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'degree', 'facts': [], 'periods': []}

        source = ('Диплом о высшем образовании\nРеспублика Армения\nРешением Государственной экзаменационной комиссии\n'
                  'от 19 июня 2019 г. присвоена квалификация\nДата выдачи 02.07.2020\n'
                  'Нормативный срок освоения образовательной программы — 4 года 10 месяцев')
        result = extract_facts(DocumentText(1, [Section('page 1', source)]), Model(), work_date=TODAY)
        self.assertEqual({item['key']: item['value'] for item in result.facts},
                         {'study_country': 'Республика Армения', 'graduate_date': '2019-06-19', 'training_duration_years': 4.83})

    def test_completion_day_requires_matching_study_record_not_just_issue_date(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'degree', 'facts': [], 'periods': []}

        for issued, expected in (('15.06.2019', '2019-06-15'), ('26.07.2019', None)):
            with self.subTest(matches_study_end=expected is not None):
                sections = [Section('page 1', 'Bachelor’s diploma\nIn 2019 completed the full course of studies'),
                            Section('page 2', f'Date of issue of the diploma\n{issued}\n4 years, full-time form of studies'),
                            Section('page 3', '01.09.2015 – 15.06.2019 | State University (City, Republic of Armenia)\n'
                                    'Successfully completed educational programme and obtained bachelor’s degree.')]
                result = extract_facts(DocumentText(3, sections), Model(), work_date=TODAY)
                fields = {item['key']: item['value'] for item in result.facts}
                self.assertEqual(fields.get('graduate_date'), expected)
                self.assertEqual(fields.get('training_duration_years'), 4)
                self.assertEqual(fields.get('study_country'), 'Republic of Armenia' if expected else None)

    def test_diploma_explicit_country_normative_term_and_award_date_win_over_issue_date(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'degree', 'facts': [
                    {'key': 'graduate_date', 'value': '2020', 'quote': 'Abschlussdatum: 20.06.2020'},
                ], 'periods': []}

        source = ('Abschlusszeugnis\nAbschlussdatum: 20.06.2020\nAusstellungsdatum: 04.08.2021\n'
                  'Ausbildungsland: Österreich\nRegelstudienzeit – 7 Semester')
        output = extract_facts(DocumentText(1, [Section('page 1', source)]), Model(), work_date=TODAY)
        actual = {row['key']: row['value'] for row in output.facts}
        self.assertEqual(actual, {'graduate_date': '2020-06-20', 'study_country': 'Österreich', 'training_duration_years': 3.5})

    def test_language_certificate_uses_explicit_overall_cefr_across_lines(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'language_certificate', 'facts': [], 'periods': []}

        for text, key, level in (
            (('Language certificate', 'Examination language: English', 'Overall CEFR level: C1', 'Speaking: B2'), 'english_level', 'C1'),
            (('Sprachzertifikat', 'Pruefungssprache: Deutsch', 'Gesamtergebnis: B2', 'Lesen: C1'), 'german_level', 'B2'),
        ):
            with self.subTest(language=key):
                sections = [Section(f'paragraph {n}', value) for n, value in enumerate(text)]
                output = extract_facts(DocumentText(None, sections), Model(), work_date=TODAY)
                row, = output.facts
                self.assertEqual((row['key'], row['value'], row['location']), (key, level, 'paragraph 1–paragraph 2'))

    def test_work_ranges_use_the_precision_of_the_verified_source(self):
        row = '01.01.2022 - 31.01.2025 | Systems Engineer | Example Devices Ltd'
        month_only = '2022-01-15 - 2022-01 | Engineer | Sample Research'

        class Model:
            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': []}
                return {'kind': 'cv', 'facts': [], 'periods': [
                    {'employer': 'Example Devices Ltd', 'role': 'Systems Engineer',
                     'start': '2022-01', 'end': '2025-01', 'quote': row},
                    {'employer': 'Sample Research', 'role': 'Engineer',
                     'start': '2022-01-15', 'end': '2022-01', 'quote': month_only},
                ]}

        result = extract_facts(DocumentText(1, [Section('page 1', f'Work experience\n{row}\n{month_only}')]), Model(), work_date=TODAY)
        self.assertEqual([(item['start'], item['end']) for item in result.periods],
                         [('2022-01-01', '2025-01-31'), ('2022-01-15', '2022-01')])

    def test_cv_credential_recovers_years_from_the_same_dated_row(self):
        class Model:
            start = ''
            end = ''

            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': [{'category': 'academic', 'institution': 'ETU', 'title': 'B.Sc.',
                         'specialty': '', 'start': self.start, 'end': self.end, 'quote': 'B.Sc. | ETU'}]}
                return {'kind': 'cv', 'facts': [], 'periods': []}

        source = 'Education\n2016-2020 | B.Sc. | ETU'
        for start, end in (('', ''), ('2016-01', '2020-12')):
            with self.subTest(start=start, end=end):
                model = Model()
                model.start, model.end = start, end
                result = extract_facts(DocumentText(1, [Section('page 1', source)]), model, work_date=TODAY)
                record, = result.credentials
                periods = [(field['value'], field['quote']) for field in record['fields'] if field['key'] == 'study_period']
                self.assertEqual(periods, [('2016/2020', source.splitlines()[1])])

    def test_diploma_recovers_unambiguous_printed_degree_institution_and_duration(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'degree', 'facts': [], 'periods': []}

        lines = ('UNIVERSITY DIPLOMA', 'Example Technical University (ETU)', 'Bachelor of Science',
                 'Standard duration of study: 4 years and 6 months.')
        sections = [Section(f'paragraph {index}', line) for index, line in enumerate(lines)]
        result = extract_facts(DocumentText(None, sections), Model(), work_date=TODAY)
        facts = {field['key']: (field['value'], field['quote']) for field in result.facts}
        self.assertEqual(facts['qualification_name'], (lines[2], lines[2]))
        self.assertEqual(facts['institution'], (lines[1], lines[1]))
        self.assertEqual(facts['training_duration_years'], (4.5, lines[3]))

    def test_course_label_alias_merges_without_combining_different_courses(self):
        provider = 'Example Academy'
        issued = self.credential('course', 'QA Automation Course', provider)
        cv = self.credential('course', 'Kurs QA Automation Course', provider, period='2020/2021')
        separate = self.credential('course', 'Product Design Course', provider, period='2020/2021')
        docs = [('certificate', 'course.docx', Extraction('course_certificate', None, credentials=[issued])),
                ('cv', 'cv-de.pdf', Extraction('cv', 1, credentials=[cv, separate]))]
        profile = build_profile(docs, {}, {}, {}, TODAY)
        self.assertEqual(len(profile['credentials']), 2)
        course = next(entry for entry in profile['credentials'] if entry['label'] == 'QA Automation Course')
        self.assertEqual(course['fields']['study_period'], '2020/2021')
        self.assertEqual({part['document_id'] for part in course['evidence']}, {'certificate', 'cv'})

    def test_labelled_cv_language_is_recovered_as_oral_claim_without_counting_a_goal(self):
        class Model:
            def extract(self, prompt, content, schema):
                return {'kind': 'cv', 'facts': [
                    {'key': 'german_level', 'value': 'C1', 'quote': 'German C1 (target level).'},
                ], 'periods': []}
        source = 'Languages\nEnglish B2 (self-reported).\nGerman C1 (target level).'
        result = extract_facts(DocumentText(1, [Section('стр. 1', source)]), Model(), work_date=TODAY)
        profile = build_profile([('cv', 'cv.pdf', result)], {}, {}, {}, TODAY)
        language, = profile['candidates']
        self.assertEqual((language['key'], language['value'], language['evidence'][0]['level']), ('english_level', 'B2', 'claim'))
        reviewed = build_profile([('cv', 'cv.pdf', result)], {language['id']: 'confirmed'}, {}, {}, TODAY)
        self.assertNotIn('english_level', reviewed['facts'])

    def test_cv_dated_education_and_courses_do_not_become_work(self):
        document = DocumentText(1, [Section('стр. 1',
            'Professional experience\n01/2024–03/2025 | Quality Analyst | Example Services\n'
            'Sep–Nov 2023 | QA Intern | Example Studio\nAusbildung & Studium\n'
            '2016–2020 | Networks and Communications | Example Technical University\n'
            '2021–2022 | QA Automation | Example Academy')])
        extraction = extract_facts(document, TimelineModel(), work_date=TODAY)
        result = build_profile([('cv', 'synthetic.pdf', extraction)], {}, {}, {}, TODAY)
        self.assertEqual([item['employer'] for item in result['experience']['periods']], ['Example Services'])
        internship, = result['internships']
        self.assertEqual((internship['employer'], internship['start'], internship['end']), ('Example Studio', '2023-09', '2023-11'))
        reviewed = build_profile([('cv', 'synthetic.pdf', extraction)], {internship['id']: 'confirmed'}, {}, {}, TODAY)
        self.assertEqual(reviewed['experience']['total_months'], 0)

    def test_shared_year_does_not_invent_an_end_for_a_single_month(self):
        class InventedMonth(TimelineModel):
            def extract(self, prompt, content, schema):
                data = super().extract(prompt, content, schema)
                if 'records' in data:
                    data['records'][0]['quote'] = 'Sep 2023 | QA Intern | Example Studio'
                return data
        document = DocumentText(1, [Section('стр. 1', 'Work experience\nSep 2023 | QA Intern | Example Studio')])
        extraction = extract_facts(document, InventedMonth(), work_date=TODAY)
        self.assertEqual(build_profile([('cv', 'synthetic.pdf', extraction)], {}, {}, {}, TODAY)['internships'], [])

    def test_compound_internship_marker_governs_job_quote_without_the_marker(self):
        class Model:
            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': []}
                return {'kind': 'cv', 'facts': [], 'periods': [
                    {'employer': 'Example Studio', 'role': 'QA Analyst', 'start': '2023-09', 'end': '2023-11',
                     'quote': 'Sep–Nov 2023 | QA Analyst | Example Studio'},
                ]}
        source = 'Sep–Nov 2023 | QA Analyst | Example Studio | Automatisierungspraktikum'
        extraction = extract_facts(DocumentText(1, [Section('стр. 1', source)]), Model(), work_date=TODAY)
        self.assertEqual(extraction.periods, [])
        self.assertEqual(len(extraction.internships), 1)
        self.assertEqual(extraction.internships[0]['quote'], source)

    def test_classification_uses_complete_source_row_even_when_model_omits_education_label(self):
        class Model:
            def extract(self, prompt, content, schema):
                if 'records' in schema['properties']:
                    return {'records': [
                        {'category': 'course', 'institution': 'Fictional University', 'title': 'Information Systems',
                         'specialty': '', 'start': '2015', 'end': '2020', 'quote': '2015–2020 | Information Systems | Fictional University'},
                    ]}
                return {'kind': 'cv', 'facts': [], 'periods': []}
        source = 'Education\n2015–2020 | Information Systems | Fictional University | Higher Education Degree'
        output = extract_facts(DocumentText(1, [Section('стр. 1', source)]), Model(), work_date=TODAY)
        self.assertEqual(output.credentials[0]['category'], 'academic')

    @staticmethod
    def credential(category, title, institution, *, graduate=None, period=None):
        data = {'qualification_name': title, 'institution': institution}
        if graduate:
            data['graduate_date'] = graduate
        if period:
            data['study_period'] = period
        return {'category': category, 'fields': [{'key': key, 'value': value, 'quote': f'Synthetic source: {value}',
                                                 'location': 'стр. 1', 'kind': 'degree' if graduate else 'cv'}
                                                for key, value in data.items()]}

    def test_courses_and_diplomas_are_separate_records_without_global_conflicts(self):
        academic = self.credential('academic', 'Bachelor of Science', 'Example Technical University', graduate='2020-06-30')
        course = self.credential('course', 'QA Automation Course', 'Example Academy', period='2021/2022')
        docs = [('d', 'degree.pdf', Extraction('degree', 1, credentials=[academic])),
                ('c', 'course.pdf', Extraction('course_certificate', 1, credentials=[course]))]
        profile = build_profile(docs, {}, {}, {}, TODAY)
        self.assertEqual({item['category'] for item in profile['credentials']}, {'academic', 'course'})
        self.assertEqual(profile['conflicts'], [])
        course_id = next(item['id'] for item in profile['credentials'] if item['category'] == 'course')
        self.assertNotIn('education_type', build_profile(docs, {course_id: 'confirmed'}, {}, {}, TODAY)['facts'])

    def test_aliases_and_translations_share_a_single_review_decision(self):
        english = self.credential('academic', 'Bachelor of Science', 'Example Technical University (ETU)', graduate='2020-06-30')
        german = self.credential('academic', 'B.Sc.', 'ETU', period='2016/2020')
        docs = [('d', 'degree.pdf', Extraction('degree', 1, credentials=[english])),
                ('c', 'cv.pdf', Extraction('cv', 1, credentials=[german]))]
        profile = build_profile(docs, {}, {}, {}, TODAY)
        entry, = profile['credentials']
        self.assertEqual(profile['conflicts'], [])
        self.assertEqual({part['document_id'] for part in entry['evidence']}, {'d', 'c'})
        self.assertEqual(profile['candidates'], [])
        reviewed = build_profile(docs, {entry['id']: 'confirmed'}, {}, {}, TODAY)
        self.assertEqual(reviewed['facts']['education_type'], 'academic')
        self.assertIs(reviewed['facts']['graduated_within_3_years'], False)

    def test_generic_certificate_joins_its_course_by_provider_and_subject(self):
        official = self.credential('education', 'Diploma', 'Example Academy (EAQ)')
        official['fields'].append({'key': 'field_of_study', 'value': 'Manual Automation Testing',
                                   'quote': 'Manual Automation Testing', 'location': 'стр. 1', 'kind': 'degree'})
        listed = self.credential('course', 'QA Manual and Automation Testing', 'EAQ', period='2021/2022')
        docs = [('pdf', 'certificate.pdf', Extraction('degree', 1, credentials=[official])),
                ('cv', 'cv.pdf', Extraction('cv', 1, credentials=[listed]))]
        item, = build_profile(docs, {}, {}, {}, TODAY)['credentials']
        self.assertEqual(item['category'], 'course')
        self.assertNotIn('education_type', item['fields'])
        self.assertEqual({row['document_id'] for row in item['evidence']}, {'cv', 'pdf'})

    def test_separate_programmes_at_one_institution_stay_separate(self):
        institution = 'Example Technical University'
        first = self.credential('academic', 'Bachelor of Physics', institution, graduate='2020-06-30')
        second = self.credential('academic', 'Bachelor of Economics', institution, graduate='2020-07-31')
        docs = [('a', 'a.pdf', Extraction('degree', 1, credentials=[first])),
                ('b', 'b.pdf', Extraction('degree', 1, credentials=[second]))]
        profile = build_profile(docs, {}, {}, {}, TODAY)
        self.assertEqual(len(profile['credentials']), 2)
        self.assertEqual(profile['conflicts'], [])
