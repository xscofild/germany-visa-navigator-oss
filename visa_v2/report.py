"""Render the existing workspace assessment as a local, downloadable PDF."""

import os
from html import escape
from pathlib import Path

import pymupdf


PAGE = pymupdf.paper_rect('a4')
BODY = pymupdf.Rect(43, 42, PAGE.width - 43, PAGE.height - 42)
FORMATS = {'short': 'Краткий отчёт', 'full': 'Полный отчёт'}
STATUS = {
    'eligible': 'Предварительно подходит', 'needs_information': 'Нужно уточнить',
    'not_eligible': 'Есть невыполненные условия', 'met': 'Выполнено',
    'unmet': 'Не выполнено', 'unknown': 'Нужно подтвердить', 'not_applicable': 'Не требуется',
}
ORIGIN = {'record': 'документ', 'claim': 'резюме или самооценка', 'user': 'ваш ответ'}
EDUCATION = {
    'academic': 'Высшее образование', 'vocational': 'Профессиональное образование',
    'incomplete': 'Незавершённое образование · без диплома', 'course': 'Профессиональный курс',
}
FIELD_NAMES = {
    'field_of_study': 'Специальность', 'study_country': 'Страна обучения', 'graduate_date': 'Дата выпуска',
    'training_duration_years': 'Нормативный срок, лет', 'study_period': 'Период обучения',
    'ects_credits': 'Объём программы', 'english_level': 'Английский', 'german_level': 'Немецкий',
    'qualification_recognized_germany': 'Признание в Германии, anabin / ZAB',
    'visa_goal': 'Цель в Германии', 'age': 'Возраст', 'job_offer': 'Предложение работы',
    'job_title': 'Предлагаемая должность', 'gross_annual_salary_eur': 'Годовая зарплата брутто, €',
}
SHARED_REQUIREMENTS = {'scope', 'passport', 'general_review'}

CSS = """
html, body { margin: 0; padding: 0; font-family: sans-serif; font-size: 10.5pt; color: #15243b; }
h1 { color: #183872; font-size: 25pt; margin: 2pt 0 7pt; }
h2 { color: #183872; font-size: 16pt; margin: 13pt 0 6pt; page-break-after: avoid; }
h3 { color: #183872; font-size: 12.5pt; margin: 10pt 0 3pt; page-break-after: avoid; }
p { margin: 0 0 5pt; }
ul, ol { margin: 4pt 0 8pt; padding-left: 19pt; }
li { margin: 0 0 3pt; page-break-inside: avoid; }
.muted { color: #40516b; }
.meta { color: #40516b; font-size: 9pt; margin-bottom: 12pt; }
.entry { border-top: 0.6pt solid #d5deed; padding-top: 5pt; margin: 0 0 7pt; page-break-inside: avoid; }
.status { color: #294c89; font-weight: bold; }
.source-index { font-size: 9.5pt; }
a { color: #214f91; text-decoration: underline; }
"""


def display(value):
    if type(value) is bool:
        return 'Да' if value else 'Нет'
    if isinstance(value, (int, float)):
        return f'{value:,}'.replace(',', '\u00a0').replace('.', ',')
    return {'native': 'Родной язык', 'none': 'Уровень не указан', 'present': 'по настоящее время'}.get(value, value or 'Неизвестно')


def money(amount):
    precision = 0 if amount == int(amount) else 2
    return f'{amount:,.{precision}f}'.replace(',', '\u00a0').replace('.', ',') + ' €'


def shorten(text, limit):
    if len(text) <= limit:
        return text
    boundary = text.rfind(' ', limit // 2, limit)
    return text[:boundary if boundary >= 0 else limit].rstrip() + '…'


def official_link(text, url):
    label = escape(text)
    return f'<a href="{escape(url, quote=True)}">{label}</a>' if url and url.startswith('https://') else label


def list_html(items, tag='ul'):
    return f'<{tag}>' + ''.join(f'<li>{item}</li>' for item in items) + f'</{tag}>' if items else ''


def unique_by(items, key):
    seen = set()
    for item in items:
        identity = key(item)
        if identity not in seen:
            seen.add(identity)
            yield item


def route_title(route):
    title, _, basis = route['title'].partition(' (§')
    return title, ('§' + basis[:-1]) if basis else ''


def profile_html(workspace, short):
    body = ['<h2>Профиль</h2>']
    credentials = [item for item in workspace['credentials'] if item['status'] != 'rejected']
    categories = list(EDUCATION)
    credentials.sort(key=lambda item: categories.index(item['category']) if item['category'] in EDUCATION else len(categories))
    for entry in credentials[:5] if short else credentials:
        fields = entry['fields']
        title = fields.get('qualification_name', '')
        institution = fields.get('institution', '')
        category = EDUCATION.get(entry['category'], 'Образование')
        origin = 'документ' if entry['formally_documented'] else 'резюме'
        review = 'сверено вами' if entry['status'] == 'confirmed' else 'ожидает сверки'
        values = [value + (' · ваш ответ' if entry['field_basis'].get(key) == 'user' else '')
                  for key, value in (('institution', institution), ('qualification_name', title)) if value]
        extra = []
        description = fields.get('course_description', '')
        for key in ('field_of_study', 'study_country', 'graduate_date', 'training_duration_years', 'ects_credits', 'study_period'):
            if key not in fields:
                continue
            value = display(fields[key])
            if key == 'field_of_study' and description and value.casefold() in description.casefold():
                continue
            if key == 'ects_credits':
                value += ' ECTS'
            field_basis = entry['field_basis'].get(key)
            source = ORIGIN.get(field_basis, '')
            inline_origin = f' · {source}' if source and (not short or field_basis == 'user'
                                                           or entry['formally_documented'] and field_basis == 'claim') else ''
            extra.append(f'{FIELD_NAMES[key]} — {shorten(value, 80) if short and entry["category"] != "course" else value}{inline_origin}')
        main = ' · '.join(values)
        description_source = entry['field_basis'].get('course_description')
        description_note = f' · {ORIGIN[description_source]}' if entry['formally_documented'] and description_source in {'claim', 'user'} else ''
        body.append(f'<div class="entry"><p><b>{escape(category)}</b> · {escape(origin)} · {escape(review)}</p>'
                    f'<p>{escape(main)}</p>'
                    + (f'<p class="muted">{escape("  •  ".join(extra))}</p>' if extra else '')
                    + (f'<p>{escape(description + description_note)}</p>' if description else '') + '</div>')
    if short and len(credentials) > 5:
        body.append('<p class="muted">Остальные записи об образовании — в полном отчёте.</p>')

    facts = []
    answers = workspace['answers']
    for key in ('english_level', 'german_level', 'job_title', 'gross_annual_salary_eur'):
        values = []
        for item in workspace['candidates']:
            if item['key'] != key or item['status'] == 'rejected':
                continue
            source = 'user' if item['basis'] == 'user' else 'record' if any(
                evidence['level'] == 'record' for evidence in item['evidence']) else 'claim'
            review = ' · сверено вами' if item['status'] == 'confirmed' else ' · ожидает сверки'
            values.append(f'{display(item["value"])} · {ORIGIN[source]}{review}')
        if key in answers:
            values.insert(0, f'{display(answers[key])} · ваш ответ')
        if short and len(values) > 2:
            values = [*values[:2], 'другие значения — в полном отчёте']
        if values or key.endswith('_level'):
            facts.append(f'{FIELD_NAMES[key]} — {" / ".join(shorten(value, 110) if short else value for value in values) or "неизвестно"}')
    if not workspace['fact_basis'].get('qualification_recognized_germany'):
        facts.append('Признание в Германии, anabin / ZAB — неизвестно')
    experience = workspace['experience']
    if experience['periods']:
        facts.append(f'Сверенный опыт — {experience["total_months"]} полн. мес. · по справкам — {experience["documented_months"]} '
                     f'полн. мес. · отмечено релевантным за пять лет — {experience["relevant_months_last_5"]} полн. мес.')
    body.append(list_html([escape(item) for item in facts]))
    body.append(experience_html(experience['periods'], workspace['internships'], short))
    declarations = []
    for field in workspace['answer_fields']:
        key = field['key']
        if key in {'english_level', 'german_level', 'gross_annual_salary_eur'}:
            continue
        if short and key not in {'visa_goal', 'age', 'job_offer', 'qualification_recognized_germany'}:
            continue
        label = FIELD_NAMES.get(key, field['label'])
        value = answers[key]
        declarations.append(escape(f'{label} — {field.get("option_labels", {}).get(value, display(value))}'))
    if declarations:
        body.extend(('<h3>Ваши ответы</h3>', list_html(declarations)))
    return ''.join(body)


def experience_html(work, internships, short):
    groups = []
    for entries, heading, limit in ((work, 'Периоды работы', 8), (internships, 'Стажировки', 4)):
        visible = [entry for entry in entries if entry['status'] != 'rejected']
        if not visible:
            continue
        rows = []
        for entry in visible[-limit:] if short else visible:
            source = 'с вашей правкой' if entry.get('original') else 'справка' if any(
                item['kind'] == 'employment_reference' for item in entry['evidence']) else 'резюме'
            review = 'сверено вами' if entry['status'] == 'confirmed' else 'ожидает сверки'
            rows.append(escape(f'{entry["start"]} — {display(entry["end"])} · {entry["employer"]} · {entry["role"]} · {source} · {review}'))
        groups.extend((f'<h3>{heading}</h3>', list_html(rows)))
        if short and len(visible) > limit:
            groups.append(f'<p class="muted">Ещё {len(visible) - limit} периодов — в полном отчёте.</p>')
    return ''.join(groups)


def gap_documents(routes):
    items = (item for route in routes for item in route['documents'] if item['status'] in {'unmet', 'unknown'})
    ranked = sorted(items, key=lambda item: item['status'] != 'unmet')
    return list(unique_by(ranked, lambda item: item['label']))


def cost_html(routes, *, skip=()):
    items = unique_by((item for route in routes for item in route['costs'] if item not in skip),
                      lambda item: (item['label'], item['kind'], item['amount_eur'], item['amount_max_eur']))
    rows = []
    for item in items:
        amount = item['amount_eur']
        suffix = 'сумма зависит от случая' if amount is None else money(amount)
        if item['amount_max_eur'] is not None:
            suffix = f'{money(amount)}–{money(item["amount_max_eur"])}'
        if item['kind'] == 'conditional_fee':
            suffix += ' · если применимо'
        if item['kind'] == 'proof_of_funds':
            suffix += ' · подтверждение средств'
        note = ' ' + escape(item['detail']) if item['detail'] else ''
        rows.append(f'{official_link(item["label"], item["source"])} — {suffix}.{note}')
    return list_html(rows)


def action_steps(route):
    # These generic prompts already appear as conditions or documents in the report.
    return [step for step in route['steps'] if not step.startswith(
        ('Подготовьте документы по требованию', 'Откройте Auslandsportal'))]


def short_sections(workspace, header):
    assessment = workspace['assessment']
    routes = assessment['routes'][:3]
    profile = header + profile_html(workspace, short=True)
    overview = ['<h2>Три перспективных маршрута</h2>']
    if assessment['scope_label']:
        overview.append(f'<p class="muted">{escape(assessment["scope_label"])}</p>')
    gaps_by_route = {
        route['id']: [item for item in route['requirements'] if not item['authority_review']
                      and item['status'] in {'unmet', 'unknown'} and item['id'] not in SHARED_REQUIREMENTS]
        for route in routes
    }
    common_gaps = [item for item in gaps_by_route[routes[0]['id']]
                   if all(item in gaps for gaps in gaps_by_route.values())]
    if common_gaps:
        overview.extend(('<h3>Общие условия для этих маршрутов</h3>', list_html([
            escape(f'{item["label"]} — {STATUS[item["status"]]}') for item in common_gaps
        ])))
    more_conditions = False
    for route in routes:
        title, _ = route_title(route)
        overview.append(f'<h3>{official_link(title, route["source"])}</h3>'
                        f'<p class="status">{STATUS[route["status"]]}</p>')
        gaps = [item for item in gaps_by_route[route['id']] if item not in common_gaps]
        gaps.sort(key=lambda item: item['status'] != 'unmet')
        overview.append(list_html([escape(f'{item["label"]} — {STATUS[item["status"]]}') for item in gaps[:5]]))
        more_conditions = more_conditions or len(gaps) > 5
        if route['id'] == 'opportunity_points':
            points = assessment['opportunity_points']
            overview.append(f'<p>Баллы Chancenkarte — {points["min"]}–{points["max"]} из необходимых {points["required"]}.</p>')
    if more_conditions:
        overview.append('<p class="muted">Остальные условия указаны в полном отчёте.</p>')
    overview.append('<h3>Зарплатные пороги Blue Card</h3>')
    for item in assessment['threshold_schedule']:
        label = f'{item["from"]} — {item["through"]}'
        standard, reduced = map(money, item['annual_eur'][:2])
        status = '' if item['verified'] else ' · расчётные суммы, публикация ещё не подтверждена'
        overview.append(f'<p>{official_link(label, item["source"])}{status}. '
                        f'Брутто в год · основной — {standard} · пониженный — {reduced}.</p>')

    actions = ['<h2>Недостающие документы</h2>']
    missing = gap_documents(routes)
    actions.append(list_html([f'{official_link(item["label"], item["source"])} · {STATUS[item["status"]]}'
                              for item in missing]) or '<p>По текущим сведениям список недостающих документов пуст.</p>')
    actions.extend(('<h2>Расходы и подтверждение средств</h2>', cost_html(routes),
                    '<h2>Персональный план действий</h2>'))
    plan = []
    questions = assessment['scope_questions'] or routes[0]['next_questions']
    if questions:
        labels = [FIELD_NAMES.get(item['key'], item['label']) for item in questions[:2]]
        plan.append('Уточните сведения, которые влияют на оценку. ' + ' '.join(labels))
    for route in routes:
        if step := next((item for item in action_steps(route) if item not in plan), None):
            plan.append(step)
    actions.append(list_html([escape(step) for step in plan], 'ol'))
    links = {item['url']: item['label'] for item in assessment['official_links']}
    filing = next((official_link(label, url) for url, label in links.items() if 'digital.diplo.de' in url), 'официальное представительство')
    actions.append(f'<p>Перед подачей сверьте список документов своего консульства. {filing}.</p>')
    return profile, ''.join(overview), ''.join(actions)


def requirement_html(items, cite):
    return list_html([
        f'<b>{escape(item["label"])}</b> · {"Проверяет ведомство" if item["authority_review"] and item["status"] == "unknown" else STATUS[item["status"]]}. '
        f'{escape(item["detail"])} {cite(item)}'
        for item in items
    ])


def full_sections(workspace, header):
    assessment = workspace['assessment']
    routes = assessment['routes']
    shared = [item for item in routes[0]['requirements'] if item['id'] in SHARED_REQUIREMENTS]
    common_costs = [item for item in routes[0]['costs'] if all(item in route['costs'] for route in routes)]
    sources = {}

    def cite(entry):
        url = entry['source']
        number, _ = sources.setdefault(url, (len(sources) + 1, entry['source_title']))
        return official_link(f'[{number}]', url)

    body = [header, profile_html(workspace, short=False), '<h2>Общие условия и расходы</h2>',
            requirement_html(shared, cite), cost_html([{'costs': common_costs}]),
            '<h2>Все 12 маршрутов</h2>']
    for route in routes:
        title, basis = route_title(route)
        body.append(f'<h3>{escape(title)}</h3><p class="status">{STATUS[route["status"]]}</p>')
        body.append(f'<p>{escape(basis)} · {cite(route)}</p>')
        body.append(requirement_html([item for item in route['requirements'] if item not in shared], cite))
        docs = [item for item in route['documents'] if item['label'] not in {entry['document'] for entry in shared}]
        if docs:
            body.append('<p><b>Документы</b> · ' + ' • '.join(
                f'{escape(item["label"])} — {STATUS[item["status"]]}' for item in docs) + '</p>')
        if route['id'] == 'opportunity_points':
            points = assessment['opportunity_points']
            body.append(f'<p><b>Баллы Chancenkarte</b> · {points["min"]}–{points["max"]} из необходимых {points["required"]}.</p>')
            body.append(list_html([f'{escape(item["label"])} — {item["min"]}–{item["max"]} {cite(item)}'
                                   for item in points['items']]))
        body.append(cost_html([route], skip=common_costs))
        body.append(list_html([escape(step) for step in action_steps(route)], 'ol'))
    appendix = ['<h2>Пороги по датам</h2>']
    for item in assessment['threshold_schedule']:
        standard, reduced, experience, pension = map(money, item['annual_eur'])
        label = f'{item["from"]} — {item["through"]}'
        status = 'Действующие суммы' if item['verified'] else 'Расчётные суммы · публикация ещё не подтверждена'
        appendix.append(f'<p><b>{official_link(label, item["source"])}</b> · {status}. Blue Card — {standard}, '
                        f'пониженный порог — {reduced}. По опыту — {experience}. Применимый порог 45+ — {pension}. Суммы в год.</p>')
        if item['monthly_eur']:
            search, study = item['monthly_eur']
            appendix.append(f'<p>В месяц · поиск работы или Ausbildung — {money(search)} · учёба — {money(study)}.</p>')
        else:
            appendix.append('<p>Суммы для подтверждения средств на проживание не проверены.</p>')
    references = ' • '.join(official_link(f'[{number}] {label}', url) for url, (number, label) in sources.items())
    services = ' • '.join(official_link(item['label'], item['url'])
                          for item in assessment['official_links'] if item['url'] not in sources)
    appendix.extend(('<h2>Официальные источники</h2>', f'<p class="source-index">{references}</p>',
                     '<h3>Официальные сервисы</h3>', f'<p class="source-index">{services}</p>'))
    return (''.join(body + appendix),)


def render_report(workspace, report_format):
    assessment = workspace['assessment']
    header = (f'<h1>{FORMATS[report_format]}</h1>'
              f'<p class="meta">Germany Visa AI 2.0 · Дата расчёта {escape(assessment["as_of"])} · '
              f'Источники проверены {escape(assessment["checked_on"])}</p>'
              '<p>Предварительная оценка. Подтверждение условий и решение о выдаче остаются за компетентным ведомством.</p>')
    sections = short_sections(workspace, header) if report_format == 'short' else full_sections(workspace, header)
    # Use the PDF engine sans-serif font to keep Unicode mappings platform-independent.

    def rectangle(_page, _filled):
        return PAGE, BODY, None

    with pymupdf.open() as pdf:
        # The short format separates its three sections. The full report flows through the appendix.
        for contents in sections:
            story = pymupdf.Story(contents, user_css=CSS)
            with story.write_with_links(rectangle) as pages:
                pdf.insert_pdf(pages, links=True)
        for index, page in enumerate(pdf, 1):
            page.draw_line((BODY.x0, PAGE.height - 29), (BODY.x1, PAGE.height - 29), color=(0.80, 0.85, 0.91), width=0.5)
            foot_y = PAGE.height - 17
            foot_color = (0.25, 0.32, 0.42)
            page.insert_text((BODY.x0, foot_y), 'Germany Visa AI 2.0', fontsize=8, color=foot_color)
            numbering = f'{index} / {len(pdf)}'
            page.insert_text((BODY.x1 - pymupdf.get_text_length(numbering, fontsize=8), foot_y),
                             numbering, fontsize=8, color=foot_color)
        pdf.set_metadata({'title': f'Germany Visa AI 2.0 — {FORMATS[report_format]}'})
        return pdf.tobytes(garbage=4, deflate=True)
