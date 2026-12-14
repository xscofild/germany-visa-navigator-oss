"""Preliminary visa screening using declared or reviewed facts and official sources."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


CHECKED_ON = "2026-12-03"
THRESHOLD_YEAR = 2026
BLUE_STANDARD = 50700
BLUE_REDUCED = 45934.20
EXPERIENCED_SALARY = 45630
PENSION_SALARY = 55770
SEARCH_FUNDS = 1091
STUDY_FUNDS = 992

LAW = "https://www.gesetze-im-internet.de/aufenthg_2004/"
GUIDE = "https://www.make-it-in-germany.com/en/visa-recognition/"
TYPES = GUIDE + "visa-types/"

SOURCES = {
    "general": ("§ 5 AufenthG", LAW + "__5.html"),
    "work_law": ("§ 18 AufenthG", LAW + "__18.html"),
    "vocational_law": ("§ 18a AufenthG", LAW + "__18a.html"),
    "academic_law": ("§ 18b AufenthG", LAW + "__18b.html"),
    "blue_law": ("§ 18g AufenthG", LAW + "__18g.html"),
    "experience_law": ("§ 6 BeschV", "https://www.gesetze-im-internet.de/beschv_2013/__6.html"),
    "experience_pension": ("§ 1(2) BeschV", "https://www.gesetze-im-internet.de/beschv_2013/__1.html"),
    "salary_base": ("§ 4 SVBezGrV 2026 — расчётная база для порогов зарплаты", "https://www.gesetze-im-internet.de/svbezgrv_2026/__4.html"),
    "salary_base_2027": ("BMAS — SVBezGrV 2027, статус публикации", "https://www.bmas.de/DE/Service/Gesetze-und-Gesetze-und-Gesetzesvorhaben/sozialversicherungs-rechengroessenverordnung-2027.html"),
    "funds_2026": ("Make it in Germany — обеспечение проживания в 2026 году", "https://www.make-it-in-germany.com/fileadmin/1_Rebrush_2022/a_Fachkraefte/PDF-Dateien/3_Visum_u_Aufenthalt/Visagrafik_EN/Lebensunterhaltssicherung_Uebersicht_EN.pdf"),
    "card_law": ("§ 20a AufenthG", LAW + "__20a.html"),
    "points_law": ("§ 20b AufenthG", LAW + "__20b.html"),
    "points_table": ("Таблица баллов к § 20b AufenthG", LAW + "anlage.html"),
    "points_manual": ("Auswärtiges Amt — Visumhandbuch, Chancenkarte", "https://www.auswaertiges-amt.de/resource/blob/207816/fcd6e66ccc3b169cc3569cec05cdebcf/visumhandbuch-data.pdf"),
    "recognition_law": ("§ 16d AufenthG", LAW + "__16d.html"),
    "training_law": ("§ 16a AufenthG", LAW + "__16a.html"),
    "training_search_law": ("§ 17 AufenthG", LAW + "__17.html"),
    "study_law": ("§ 16b AufenthG", LAW + "__16b.html"),
    "blue": ("Make it in Germany — EU Blue Card", TYPES + "eu-blue-card"),
    "work": ("Make it in Germany — qualified professionals", TYPES + "qualified-professionals"),
    "experience": ("Make it in Germany — professionally experienced workers", TYPES + "professionally-experienced-workers"),
    "card": ("Make it in Germany — Opportunity Card", GUIDE + "opportunity-card/job-search"),
    "partnership": ("Make it in Germany — recognition partnership", TYPES + "recognition-partnership"),
    "recognition_visa": ("Make it in Germany — recognition visa", TYPES + "recognition"),
    "training": ("Make it in Germany — vocational training", TYPES + "training"),
    "study": ("Make it in Germany — studying", TYPES + "studying"),
    "scope": ("Auswärtiges Amt — общая информация о визах", "https://www.auswaertiges-amt.de/de/service/visa-und-aufenthalt/visabestimmungen-allgemein"),
    "recognition": ("Anerkennung in Deutschland — Recognition Finder", "https://www.anerkennung-in-deutschland.de/html/en/index.php"),
    "recognition_cost": ("Anerkennung in Deutschland — стоимость признания", "https://www.anerkennung-in-deutschland.de/html/en/service/faq.php"),
    "anabin": ("KMK — anabin, проверка диплома", "https://anabin.kmk.org/rechercheanleitung-hochschulabschluss"),
    "zab": ("ZAB — Statement of Comparability, стоимость", "https://zab.kmk.org/en/statement-comparability/fees"),
    "dab": ("ZAB — Statement on a Foreign Vocational Qualification", "https://zab.kmk.org/en/dab/faq"),
    "ba": ("Bundesagentur für Arbeit — Erklärung zum Beschäftigungsverhältnis", "https://www.arbeitsagentur.de/unternehmen/fachkraefte-ausland/vorabzustimmung-fuer-auslaendische-beschaeftigte"),
    "fee": ("Auswärtiges Amt — визовые сборы", "https://www.auswaertiges-amt.de/de/service/visa-und-aufenthalt/visabestimmungen-allgemein"),
    "permit_fee": ("§ 45 AufenthV", "https://www.gesetze-im-internet.de/aufenthv/__45.html"),
    "apply": ("Auswärtiges Amt — Auslandsportal", "https://digital.diplo.de/"),
    "navigator": ("Auswärtiges Amt — Visa Navigator", "https://www.auswaertiges-amt.de/en/visa-service/visa-navigator-2489244"),
}


def _boolean(label):
    return {"type": "boolean", "label": label}


def _number(label, maximum, step=1):
    return {"type": "number", "label": label, "min": 0, "max": maximum, "step": step}


def _enum(label, options):
    return {"type": "enum", "label": label, "options": list(options), "option_labels": options}


LANGUAGES = {"none": "Нет подтверждённого уровня", **{level: level for level in ("A1", "A2", "B1", "B2", "C1", "C2")}, "native": "Родной язык"}

FIELDS = {
    "visa_goal": _enum("Ваша цель в Германии", {"work": "Работа по своей квалификации или опыту", "search": "Поиск квалифицированной работы", "recognition": "Признание квалификации", "training": "Профессиональное обучение (Ausbildung)", "study": "Учёба в вузе"}),
    "third_country_national": _boolean("У вас гражданство страны вне ЕС, ЕЭЗ и Швейцарии и нет дополнительного гражданства ЕС, ЕЭЗ или Швейцарии?"),
    "filing_abroad": _boolean("Вы планируете подавать заявление за пределами Германии?"),
    "age": _number("Сколько вам полных лет на дату подачи заявления?", 120),
    "passport_valid": _boolean("У вас есть действительный паспорт, который примет консульство?"),
    "education_type": _enum("Какой тип квалификации вы хотите использовать?", {"academic": "Высшее образование", "vocational": "Профессиональное образование", "tertiary_equivalent": "Третичная квалификация, эквивалентная высшему образованию", "none": "Нет завершённой квалификации"}),
    "qualification_recognized_germany": _boolean("Есть немецкий диплом или подтверждение полного признания / сопоставимости в Германии? Для anabin сверяйте и вуз, и конкретный диплом."),
    "qualification_recognized_origin": _boolean("Есть официальное подтверждение государственного признания квалификации в стране обучения, например ZAB DAB или оценка диплома?"),
    "training_duration_years": _number("Сколько лет по программе требовалось для получения квалификации?", 20, 0.01),
    "tertiary_level_6": _boolean("Есть доказательство эквивалентности третичной программы высшему образованию на уровне EQF / ISCED 6 или выше?"),
    "ahk_qualification": _boolean("Имеется соответствующая квалификация AHK с подтверждением установленных требований?"),
    "partial_recognition": _boolean("Есть официальное решение немецкого органа о необходимых квалификационных или компенсационных мерах?"),
    "german_level": _enum("Какой уровень немецкого вы можете подтвердить?", LANGUAGES),
    "english_level": _enum("Какой уровень английского вы можете подтвердить?", LANGUAGES),
    "job_offer": _boolean("У вас есть конкретное предложение работы в Германии?"),
    "qualified_job": _boolean("Работа требует профессионального или высшего образования по характеру обязанностей?"),
    "regulated_profession": _boolean("Относится ли эта работа к регулируемой профессии в Германии?"),
    "practice_permission": _boolean("Немецкий орган уже выдал или официально обещал разрешение на работу по профессии?"),
    "job_matches_qualification": _boolean("Работа соответствует вашей квалификации?"),
    "job_duration_months": _number("На какой срок предусмотрен трудовой договор, в месяцах?", 1200, 0.01),
    "job_is_permanent": _boolean("Трудовой договор бессрочный?"),
    "gross_annual_salary_eur": _number("Какая гарантированная годовая зарплата брутто по договору, в евро?", 100000000, 0.01),
    "shortage_occupation": _boolean("Должность входит в официальную группу дефицитных профессий Blue Card?"),
    "shortage_qualification": _boolean("Ваша квалификация относится к профессии из официального списка для баллов Chancenkarte?"),
    "graduated_within_3_years": _boolean("К моменту подачи с присвоения квалификации пройдёт не больше трёх лет?"),
    "it_job": _boolean("Должность в сфере IT относится к группе ISCO-08 133 или 25?"),
    "ict_job": _boolean("Должность входит в сферу информационных и коммуникационных технологий?"),
    "it_experience_years_last_7": _number("Сколько лет квалифицированного опыта в группах ISCO-08 133 или 25 за последние семь лет?", 7, 0.01),
    "it_experience_at_degree_level": _boolean("Этот опыт сопоставим с высшим образованием и необходим по предлагаемой должности?"),
    "relevant_experience_years_last_5": _number("Сколько лет квалифицированного опыта за последние пять лет непосредственно готовят вас к предлагаемой работе?", 5, 0.01),
    "qualification_experience_years_last_5": _number("Сколько лет работы по квалификации после её получения приходится на последние пять лет?", 5, 0.01),
    "qualification_experience_years_last_7": _number("Сколько лет работы по квалификации после её получения приходится на последние семь лет?", 7, 0.01),
    "previous_stay_germany": _boolean("Вы можете доказать подходящее непрерывное законное проживание в Германии не менее шести месяцев за последние пять лет?"),
    "joint_partner_application": _boolean("Квалифицированный супруг или зарегистрированный партнёр подаёт связанную заявку в том же ведомстве и планирует въезжать с вами?"),
    "adequate_retirement_provision": _boolean("Можете подтвердить достаточное пенсионное обеспечение по требованиям ведомства?"),
    "first_issuance": _boolean("Это первая выдача соответствующего рабочего ВНЖ по §§ 18a или 18b?"),
    "first_ba_approval": _boolean("Это первое согласование этой категории занятости Bundesagentur für Arbeit?"),
    "turns_45_before_issuance": _boolean("Вам исполнится 45 лет к предполагаемой дате выдачи ВНЖ?"),
    "turns_45_before_employment": _boolean("Вам исполнится 45 лет к дате начала работы по договору?"),
    "pension_threshold_exception": _boolean("Компетентное ведомство официально подтвердило применимость исключения по публичному интересу?"),
    "tariff_employer": _boolean("Работодатель официально связан коллективным тарифным соглашением?"),
    "salary_tariff_compliant": _boolean("Оплата и условия по договору соответствуют применимому тарифу?"),
    "funds_monthly_eur": _number("Какую сумму нетто в евро в месяц вы можете подтвердить на весь срок по этому маршруту?", 100000000, 0.01),
    "declaration_of_commitment": _boolean("Есть принимаемая ведомством Verpflichtungserklärung на весь срок?"),
    "recognized_route_funds": _boolean("Есть подтверждение достаточного финансирования и страхования на весь требуемый срок?"),
    "recognition_partnership_agreement": _boolean("Вы и работодатель подписали письменное соглашение о подаче на признание и предоставлении времени на меры?"),
    "suitable_employer": _boolean("Работодатель подходит для обучения или повышения квалификации?"),
    "recognition_job_exception": _boolean("Ведомство подтвердило исключение § 16d(3) для вспомогательной работы до получения профессиональной лицензии?"),
    "partnership_language_appropriate": _boolean("Ваш подтверждённый немецкий соответствует требованиям конкретной работы?"),
    "recognition_measure": _boolean("Вы приняты на подходящую меру признания квалификации в Германии?"),
    "measure_language": _boolean("Вы подтвердили требуемый для этой меры уровень немецкого (обычно A2 или выше)?"),
    "measure_funds": _boolean("Подтверждены средства по требованиям вашей квалификационной меры?"),
    "training_offer": _boolean("У вас есть подтверждённое место школьной или производственной Ausbildung?"),
    "training_language_exception": _boolean("Учреждение проверило язык или применимо другое подтверждённое исключение из стандартного B1?"),
    "training_funds": _boolean("Подтверждены средства на весь срок вашей Ausbildung?"),
    "school_access": _boolean("У вас есть аттестат немецкой школы за рубежом или аттестат, дающий доступ к высшему образованию?"),
    "admission": _boolean("Немецкий государственный или признанный вуз подтвердил зачисление?"),
    "study_language": _boolean("Выполнены языковые требования конкретной программы (или вуз подтвердил, что отдельный документ не нужен)?"),
    "study_scholarship": _boolean("Есть принимаемая консульством стипендия, покрывающая требуемую сумму?"),
}
for _key, _field in FIELDS.items():
    _field["key"] = _key


@dataclass(frozen=True)
class Decision:
    value: bool | None
    questions: tuple[str, ...] = ()


def _combine(decisions, terminal):
    if any(item.value is terminal for item in decisions):
        return Decision(terminal)
    unresolved = [item for item in decisions if item.value is None]
    if unresolved:
        return Decision(None, tuple(dict.fromkeys(key for item in unresolved for key in item.questions)))
    return Decision(not terminal)


def _and(*decisions):
    return _combine(decisions, False)


def _or(*decisions):
    return _combine(decisions, True)


def _not(decision):
    if decision.value is None:
        return decision
    return Decision(not decision.value)


class Facts:
    def __init__(self, facts):
        self.values = facts

    def validate(self, key):
        value, field = self.values.get(key), FIELDS[key]
        kind = field["type"]
        if kind == "boolean":
            return value if type(value) is bool else None
        if kind == "enum":
            return value if isinstance(value, str) and value in field["options"] else None
        if kind == "number" and type(value) in (int, float):
            if field["min"] <= value <= field["max"] and isfinite(value):
                if field["step"] != 1 or value == int(value):
                    return value
        return None

    def test(self, key, predicate):
        value = self.validate(key)
        if value is None:
            return Decision(None, (key,))
        return Decision(predicate(value))

    def yes(self, key):
        return self.test(key, bool)

    def minimum(self, key, minimum):
        return self.test(key, lambda value: value >= minimum)

    def level(self, key, minimum):
        levels = list(LANGUAGES)
        return self.test(key, lambda value: levels.index(value) >= levels.index(minimum))

    def questions(self, keys):
        return [dict(FIELDS[key]) for key in dict.fromkeys(keys)]


def _source(key):
    title, url = SOURCES[key]
    return {"source": url, "source_title": title, "checked_on": CHECKED_ON}


def _requirement(key, label, decision, source, detail, document=None, *, authority=False):
    status = {True: "met", False: "unmet", None: "unknown"}[decision.value]
    return {
        "id": key, "label": label, "status": status, "detail": detail,
        "document": document, "authority_review": authority,
        "question_keys": list(decision.questions), **_source(source),
    }


def _cost(label, kind, amount, source, detail="", *, amount_max=None):
    return {
        "label": label, "kind": kind, "amount_eur": amount, "amount_max_eur": amount_max,
        "detail": detail, **_source(source),
    }


def _points(facts):
    def tier(options):
        guaranteed = max((points for decision, points in options if decision.value is True), default=0)
        possible = max((points for decision, points in options if decision.value is not False), default=0)
        keys = tuple(key for decision, points in options if points > guaranteed for key in decision.questions)
        return guaranteed, possible, keys

    exp5 = facts.validate("qualification_experience_years_last_5")
    exp7 = facts.validate("qualification_experience_years_last_7")
    inconsistent = exp5 is not None and exp7 is not None and (exp5 > exp7 or exp7 - exp5 > 2.000000001)
    experience_keys = ("qualification_experience_years_last_5", "qualification_experience_years_last_7")
    five_in_seven = facts.minimum(experience_keys[1], 5)
    two_in_five = facts.minimum(experience_keys[0], 2)
    if inconsistent:
        five_in_seven = two_in_five = Decision(None, experience_keys)
    elif exp5 is not None and exp5 >= 5:
        five_in_seven = Decision(True)
    elif exp5 is not None and exp5 < 3:
        five_in_seven = Decision(False)
    if not inconsistent and exp7 is not None:
        if exp7 < 2:
            two_in_five = Decision(False)
        elif exp7 >= 4:
            two_in_five = Decision(True)
    if not inconsistent:
        if exp5 is None and facts.values.get('_qualification_months_last_5', 0) >= 24:
            two_in_five = Decision(True)
        if exp7 is None and facts.values.get('_qualification_months_last_7', 0) >= 60:
            five_in_seven = Decision(True)

    items = [
        ("Частичное признание", tier([(facts.yes("partial_recognition"), 4)]), "points_law"),
        ("Квалификация в дефицитной профессии", tier([(facts.yes("shortage_qualification"), 1)]), "points_law"),
        ("Опыт по квалификации после её получения", tier([(five_in_seven, 3), (two_in_five, 2)]), "points_law"),
        ("Немецкий язык", tier([(facts.level("german_level", level), points) for level, points in (("B2", 3), ("B1", 2), ("A2", 1))]), "points_law"),
        ("Английский C1 или выше", tier([(facts.level("english_level", "C1"), 1)]), "points_law"),
        ("Возраст на дату подачи", tier([(facts.test("age", lambda value: value < 35), 2), (facts.test("age", lambda value: 35 <= value < 40), 1)]), "points_manual"),
        ("Проживание в Германии", tier([(facts.yes("previous_stay_germany"), 1)]), "points_law"),
        ("Совместная заявка с партнёром", tier([(facts.yes("joint_partner_application"), 1)]), "points_law"),
    ]
    minimum = sum(bounds[0] for _, bounds, _ in items)
    maximum = sum(bounds[1] for _, bounds, _ in items)
    points = [{"label": label, "min": bounds[0], "max": bounds[1], **_source(source)} for label, bounds, source in items]
    for index, key in ((3, 'german_level'), (4, 'english_level')):
        points[index]['language_key'] = key
        points[index]['language_level'] = facts.validate(key)
    if minimum >= 6:
        decision = Decision(True)
    elif maximum < 6:
        decision = Decision(False)
    else:
        keys = tuple(dict.fromkeys(key for _, bounds, _ in items for key in bounds[2]))
        decision = Decision(None, keys)
    return {"min": minimum, "max": maximum, "required": 6, "items": points, "experience_conflict": inconsistent}, decision


def _today():
    try:
        return datetime.now(ZoneInfo("Europe/Berlin")).date()
    except ZoneInfoNotFoundError:
        return date.today()


DEGREE_DOCUMENT = "Диплом и приложение, сопоставимые записи в anabin или оценка ZAB, когда применимо"
VOCATIONAL_DOCUMENT = "Диплом о профобразовании и решение немецкого органа о полном признании"
ORIGIN_DOCUMENT = "Диплом и подтверждение страны обучения. Для профобразования обычно DAB, для высшего — anabin или ZAB"
CONTRACT_DOCUMENT = "Трудовой договор или обязательное предложение и Erklärung zum Beschäftigungsverhältnis работодателя, когда требуется"
EXPERIENCE_DOCUMENT = "Справки от работодателей с датами, должностями и обязанностями"
LANGUAGE_DOCUMENT = "Сертификат или другой принимаемый органом документ о знании языка"
FUNDS_DOCUMENT = "Документы о достаточных средствах на весь срок по перечню компетентного представительства"


def _base_costs():
    return [
        _cost("Национальная виза", "fee", 75, "fee", "Стандартный сбор для взрослых, если нужна виза. Возможны льготы и освобождение."),
        _cost("Первичная выдача ВНЖ в Германии", "conditional_fee", 100, "permit_fee", "Если после въезда подаётся отдельное заявление на ВНЖ. Проверьте льготы и местный порядок."),
        _cost("Страхование, переводы, заверения и поездки", "variable", None, "apply", "Запросите стоимость у поставщиков и сверяйтесь со списком своего консульства."),
    ]


def _recognition_costs(education, *, germany):
    costs = []
    if education in (None, "academic", "tertiary_equivalent"):
        costs.append(_cost("Оценка академического диплома ZAB", "conditional_fee", 208, "zab", "Если официальная оценка нужна и её нельзя заменить подходящими записями anabin."))
    if education in (None, "vocational"):
        if germany:
            costs.append(_cost("Признание профессиональной квалификации", "variable", None, "recognition_cost", "Сбор зависит от профессии и компетентного органа."))
        else:
            costs.append(_cost("Справка ZAB DAB", "conditional_fee", 150, "dab", "Если для маршрута нужна справка о признании профквалификации в стране обучения."))
    return costs


def _next_question_keys(scope, status, requirements, available):
    if status == 'not_eligible' or scope.value is False:
        return ()
    if scope.value is None:
        return scope.questions
    keys = {question['key'] for question in available}
    for target in ('job_offer', 'admission', 'training_offer', 'recognition_measure'):
        if target in keys:
            return (target,)
    # Ask about scope and decisive requirements before requesting alternative proof of a single requirement.
    groups = (item['question_keys'] for item in requirements if item['question_keys'])
    firsts = list(dict.fromkeys(group[0] for group in groups))
    return firsts[:3]


def evaluate_routes(facts: dict, *, as_of: date | None = None) -> dict:
    """Evaluate reviewed inputs without consulting a model or sending data out."""
    today = as_of or _today()
    f = Facts(facts)
    yes, minimum = f.yes, f.minimum
    points, points_pass = _points(f)
    education_type = f.validate("education_type")
    academic = f.test("education_type", lambda value: value == "academic")
    vocational = f.test("education_type", lambda value: value == "vocational")
    tertiary = f.test("education_type", lambda value: value == "tertiary_equivalent")
    age_adult = minimum("age", 18)
    scope = _and(yes("third_country_national"), yes("filing_abroad"), age_adult)
    scope_label = {
        True: "Для совершеннолетних заявителей из третьих стран, подающих за пределами Германии",
        False: "Профиль вне области этого расчёта. Проверьте свой порядок подачи в Visa Navigator.",
        None: "Уточните гражданство, место подачи и возраст для применения правил.",
    }[scope.value]
    fresh = today.year == THRESHOLD_YEAR
    job = yes("job_offer")
    regulated = yes("regulated_profession")
    legal_qualification = yes("qualification_recognized_germany")
    origin_qualification = _and(
        yes("qualification_recognized_origin"),
        _or(academic, _and(vocational, minimum("training_duration_years", 2))),
    )
    origin_or_ahk = _or(origin_qualification, yes("ahk_qualification"))
    duration = _or(minimum("job_duration_months", 6), yes("job_is_permanent"))
    recent_or_shortage = _or(yes("graduated_within_3_years"), yes("shortage_occupation"))
    meets_standard_blue = minimum("gross_annual_salary_eur", BLUE_STANDARD)
    meets_reduced_blue = minimum("gross_annual_salary_eur", BLUE_REDUCED)
    salary_blue = _or(meets_standard_blue, _and(meets_reduced_blue, recent_or_shortage))
    def pension_case(first_issuance_key, turns_45_key):
        age_threshold = minimum("age", 45)
        if f.validate("age") == 44:
            age_threshold = yes(turns_45_key)
        return _or(
            _not(age_threshold), _not(yes(first_issuance_key)),
            minimum("gross_annual_salary_eur", PENSION_SALARY), yes("adequate_retirement_provision"),
            yes("pension_threshold_exception"),
        )

    work_pension = pension_case("first_issuance", "turns_45_before_issuance")
    experienced_pension = pension_case("first_ba_approval", "turns_45_before_employment")
    basic_funds = _or(minimum("funds_monthly_eur", SEARCH_FUNDS), yes("declaration_of_commitment"))
    no_fixed_funds = yes("recognized_route_funds")
    german_a2 = f.level("german_level", "A2")
    german_b1 = f.level("german_level", "B1")
    partial = yes("partial_recognition")

    scope_check = _requirement("scope", "Применимость расчёта", scope, "scope", scope_label)
    passport = _requirement("passport", "Действительный паспорт", yes("passport_valid"), "general", "Уточните требования к паспорту или допустимому заменяющему документу у представительства.", "Действительный паспорт или допустимый заменяющий документ")
    general = _requirement("general_review", "Общие условия выдачи", Decision(None), "general", "Ведомство проверяет личность, условия въезда, страхование, обеспечение проживания и возможные основания для отказа.", authority=True)
    scope_questions = f.questions(scope.questions)
    results = []

    def check(key, label, decision, source, detail, document=None):
        return _requirement(key, label, decision, source, detail, document)

    def official_check(key, label, source, detail, *, resolved=False):
        requirement = _requirement(key, label, Decision(None), source, detail, authority=True)
        if resolved:
            requirement["status"] = "not_applicable"
        return requirement

    def add_route(key, title, source, checks, costs=(), steps=()):
        required = [scope_check, passport, *checks, general]
        if not fresh:
            required = [
                {**item, "status": "unknown", "question_keys": []}
                if item["id"] in {"salary", "pension", "funds"} else item
                for item in required
            ]
            required.insert(1, check(
                "freshness", "Правила на дату расчёта", Decision(None), source,
                "Суммы и правила в приложении проверены для 2026 года. Сверьте действующие условия по официальной ссылке.",
            ))
        blockers = [item for item in required if item["status"] == "unmet"]
        unknown = [item for item in required if item["status"] == "unknown" and not item["authority_review"]]
        if scope.value is False:
            status, status_detail = "needs_information", scope_label
        elif not fresh:
            status, status_detail = "needs_information", "Сверьте действующие правила на дату подачи по официальным ссылкам."
        elif blockers:
            status, status_detail = "not_eligible", "По введённым сведениям есть невыполненные условия."
        elif unknown:
            status, status_detail = "needs_information", "Нужно уточнить данные по следующим условиям."
        else:
            status, status_detail = "eligible", "Проверяемые условия предварительно выполнены. Решение принимает компетентное ведомство."

        docs = {}
        document_status_order = {"unmet": 0, "unknown": 1, "met": 2, "not_applicable": 3}
        for item in required:
            if item["document"]:
                doc = {"label": item["document"], "status": item["status"], **{name: item[name] for name in ("source", "source_title", "checked_on")}}
                current = docs.get(doc["label"])
                if current is None or document_status_order[doc["status"]] < document_status_order[current["status"]]:
                    docs[doc["label"]] = doc
        route_questions = f.questions(key for item in unknown for key in item["question_keys"])
        focus_steps = [f"Подготовьте документы по требованию «{item['label']}»." for item in blockers + unknown if item["document"]]
        if scope.value is False:
            route_questions = []
            focus_steps = ["Откройте официальный Visa Navigator и уточните порядок подачи для вашей ситуации."]
            steps = ()
        if not fresh:
            focus_steps.insert(0, "Проверьте условия и суммы на дату подачи по официальным ссылкам.")
        filing_step = "Откройте Auslandsportal, сверьте перечень документов своего консульства и подайте заявление по его инструкции."
        if scope.value is not False:
            steps = (*steps, filing_step)

        results.append({
            "id": key, "title": title, "status": status, "status_detail": status_detail,
            "requirements": required, "documents": list(docs.values()), "costs": [*_base_costs(), *(costs if fresh else [])],
            "steps": list(dict.fromkeys([*focus_steps, *steps])), "questions": route_questions,
            "next_questions": f.questions(_next_question_keys(scope, status, unknown, route_questions)),
            **_source(source),
        })

    job_offer = check("job_offer", "Конкретное предложение работы в Германии", job, "work_law", "У работодателя есть конкретная должность и подтверждённые условия работы.", CONTRACT_DOCUMENT)
    qualified_job = check("qualified_job", "Квалифицированная должность", yes("qualified_job"), "work", "Должность требует навыков уровня профобразования или высшего образования.", CONTRACT_DOCUMENT)
    permission = check("practice_permission", "Разрешение для регулируемой профессии", _or(_not(regulated), yes("practice_permission")), "work_law", "При необходимости разрешение должно быть выдано или официально обещано немецким органом.")
    if regulated.value is True:
        permission["document"] = "Профессиональная лицензия или официальное обещание её выдачи"
    elif regulated.value is False:
        permission["status"] = "not_applicable"
    contract = check("contract_duration", "Договор минимум на шесть месяцев", duration, "blue_law", "Подходит договор на шесть месяцев или дольше, в том числе бессрочный.", CONTRACT_DOCUMENT)
    work_funds = check("work_funds", "Средства на проживание и страхование", no_fixed_funds, "general", "Достаточность оценивается по составу семьи, жилью, доходу и страхованию.", FUNDS_DOCUMENT)
    ba = official_check("ba", "Согласование Bundesagentur für Arbeit", "ba", "Ведомство запрашивает согласование, когда оно требуется. Подготовьте заполненное работодателем заявление.")
    lower_blue_ba = official_check("ba", "Согласование Bundesagentur für Arbeit", "blue_law", "Согласование требуется для Blue Card по пониженному порогу. При обычном пороге применяется соответствующее освобождение.", resolved=meets_standard_blue.value is True)
    ordinary_recognition_steps = ("Сверьте документ о квалификации с официальными требованиями. Если сведений anabin недостаточно, обратитесь в ZAB или орган признания.", "Попросите работодателя подготовить договор и заявление о трудоустройстве.")
    academic_kind = _or(academic, _and(tertiary, yes("tertiary_level_6"), minimum("training_duration_years", 3)))
    add_route("blue_card", "Голубая карта ЕС — диплом или эквивалент (§ 18g)", "blue", [
        check("qualification", "Признанная академическая или эквивалентная квалификация", _and(academic_kind, legal_qualification), "blue_law", "Для альтернативной третичной программы нужна продолжительность не менее трёх лет и уровень EQF или ISCED не ниже 6.", DEGREE_DOCUMENT),
        job_offer, contract,
        check("qualification_match", "Работа соответствует квалификации", yes("job_matches_qualification"), "blue_law", "Проверьте, соответствует ли профиль работы полученной квалификации.", CONTRACT_DOCUMENT),
        check("salary", "Минимальная зарплата брутто", salary_blue, "blue", "В 2026 году стандартный порог составляет 50 700 € в год. Для квалифицируемой дефицитной должности или недавнего выпуска применяется 45 934,20 € при согласии BA.", CONTRACT_DOCUMENT),
        permission, lower_blue_ba,
    ], _recognition_costs(education_type, germany=True), ordinary_recognition_steps)

    it = yes("it_job")
    add_route("blue_card_it", "Голубая карта ЕС — подтверждённый опыт в IT (§ 18g(2))", "blue", [
        job_offer,
        check("it_job", "Должность в группе ISCO-08 133 или 25", it, "blue_law", "Проверьте официальную классификацию предлагаемой IT-должности.", CONTRACT_DOCUMENT),
        contract,
        check("it_experience", "Три года IT-опыта за последние семь лет", minimum("it_experience_years_last_7", 3), "blue_law", "Учитывается опыт в группах ISCO-08 133 или 25.", EXPERIENCE_DOCUMENT),
        check("experience_level", "Опыт уровня высшего образования и необходим для работы", yes("it_experience_at_degree_level"), "blue_law", "Роль и опыт оцениваются по содержанию работы.", EXPERIENCE_DOCUMENT),
        check("salary", "Зарплата от 45 934,20 € брутто в год", meets_reduced_blue, "blue", "Порог применяется в 2026 году.", CONTRACT_DOCUMENT), permission, ba,
    ], steps=("Соберите справки работодателей с датами и описанием IT-задач.", "Проверьте с работодателем группу должности и подготовьте договор для согласования."))

    for kind, kind_decision, law_key, evidence, title in (
        ("academic", academic, "academic_law", DEGREE_DOCUMENT, "Работа с высшим образованием (§ 18b)"),
        ("vocational", vocational, "vocational_law", VOCATIONAL_DOCUMENT, "Работа с профессиональной квалификацией (§ 18a)"),
    ):
        add_route(f"skilled_{kind}", title, "work", [
            check("qualification", "Признанная квалификация соответствующего типа", _and(kind_decision, legal_qualification), "work_law", "Немецкий диплом или официальное признание либо сопоставимость иностранного диплома, в зависимости от вида квалификации.", evidence),
            job_offer,
            check("qualified_job", "Квалифицированная должность", yes("qualified_job"), law_key, "Докажите квалифицированный характер работы. Допускается работа по иной специальности при соблюдении требований к профессии.", CONTRACT_DOCUMENT),
            permission,
            check("pension", "Условие первого ВНЖ начиная с 45 лет", work_pension, "work_law", "После достижения 45 лет при первой выдаче нужен доход от 55 770 € в год в 2026 году либо достаточное пенсионное обеспечение. Исключения по публичному интересу рассматривает ведомство."),
            work_funds, ba,
        ], _recognition_costs(kind, germany=True), ordinary_recognition_steps)

    ict = it if it.value is True else yes("ict_job")
    add_route("experienced_worker", "Работа по профессиональному опыту (§ 19c(2), § 6 BeschV)", "experience", [
        check("qualification", "Официальная квалификация или исключение для сферы ИКТ", _or(origin_or_ahk, ict), "experience_law", "За пределами ИКТ требуется признание в стране обучения или подходящая квалификация AHK. Для обычного профобразования нужен срок от двух лет.", None if ict.value is True else ORIGIN_DOCUMENT),
        check("experience", "Два года релевантного опыта за последние пять лет", minimum("relevant_experience_years_last_5", 2), "experience_law", "Опыт должен подтверждать квалификацию для конкретной должности в Германии.", EXPERIENCE_DOCUMENT),
        job_offer, qualified_job,
        check("non_regulated", "Нерегулируемая профессия", _not(regulated), "experience", "Проверьте статус профессии через Anerkennung in Deutschland."),
        check("salary", "Зарплата от 45 630 € в год либо применимый тариф", _or(minimum("gross_annual_salary_eur", EXPERIENCED_SALARY), _and(yes("tariff_employer"), yes("salary_tariff_compliant"))), "experience_law", "Порог на 2026 год. Исключение действует для работодателя, связанного тарифным договором и соблюдающего его условия.", CONTRACT_DOCUMENT),
        check("pension", "Условие первого согласования начиная с 45 лет", experienced_pension, "experience_pension", "При первом согласовании работы, начинающейся после достижения 45 лет, применяется 55 770 € брутто в 2026 году, пенсионное обеспечение или подтверждённое исключение по публичному интересу."),
        work_funds, ba,
    ], [] if ict.value is True else _recognition_costs(education_type, germany=False), ("Соберите справки со сроками работы и обязанностями, относящимися к будущей должности.", "Согласуйте с работодателем условия договора и подготовьте заявление для BA."))

    add_route("recognition_partnership", "Партнёрство по признанию квалификации (§ 16d(3))", "partnership", [
        check("qualification", "Квалификация подтверждена в стране обучения", origin_qualification, "recognition_law", "Профобразование должно требовать не менее двух лет обучения. Докажите государственное признание в стране обучения.", ORIGIN_DOCUMENT),
        job_offer,
        check("partnership_job", "Квалифицированная работа или исключение для регулируемой профессии", _or(yes("qualified_job"), _and(regulated, yes("recognition_job_exception"))), "recognition_law", "До выдачи лицензии вспомогательная работа возможна при выполнении условий закона.", CONTRACT_DOCUMENT),
        check("agreement", "Письменное соглашение о признании", yes("recognition_partnership_agreement"), "recognition_law", "Соглашение фиксирует подачу на признание и участие в необходимых мерах во время работы.", "Подписанное соглашение с работодателем"),
        check("employer", "Работодатель подходит для обучения", yes("suitable_employer"), "recognition_law", "Подготовьте сведения о возможностях обучения и повышения квалификации у работодателя."),
        check("german", "Немецкий A2 и уровень, требуемый работой", _and(german_a2, yes("partnership_language_appropriate")), "partnership", "Для конкретной работы может требоваться уровень выше A2.", LANGUAGE_DOCUMENT),
        work_funds, ba,
    ], _recognition_costs(education_type, germany=False) + [_cost("Признание квалификации после въезда", "variable", None, "recognition_cost", "Уточните сбор и расходы на обучение у компетентного органа.")], ("Согласуйте письменный порядок прохождения признания с работодателем.", "По прибытии незамедлительно начните процедуру в компетентном органе."))

    recognition_notice = check(
        "recognition_notice", "Официальное решение о необходимых мерах", partial, "recognition_law",
        "Меры должны следовать из решения компетентного органа о признании или допуске к профессии.",
        "Решение о необходимых квалификационных или компенсационных мерах",
    )
    add_route("recognition_measure", "Виза на квалификационные меры (§ 16d(1))", "recognition_visa", [
        recognition_notice,
        check("measure", "Подтверждена подходящая квалификационная мера", yes("recognition_measure"), "recognition_law", "Программа должна позволять устранить недостатки, указанные в решении органа.", "Зачисление или договор о квалификационной мере"),
        check("german", "Подтверждён немецкий по требованиям меры", yes("measure_language"), "recognition_visa", "Обычно требуется A2. Организатор может потребовать более высокий уровень.", LANGUAGE_DOCUMENT),
        check("funds", "Подтверждение средств на весь срок", yes("measure_funds"), "recognition_visa", "В 2026 году для школьной меры обычно нужно 1 091 € нетто в месяц, для производственной — 1 200 € брутто или 941 € нетто в месяц.", FUNDS_DOCUMENT),
        ba,
    ], [_cost("Подтверждение средств для школьной меры", "proof_of_funds", SEARCH_FUNDS, "recognition_visa", "Нетто в месяц в 2026 году. Для производственной меры применяются другие пороги. Это средства на проживание.")], (
        "Уточните у органа признания, какие курсы, практика или экзамены устранят указанные недостатки.",
        "Запросите письменное зачисление, длительность, цену и язык программы до оплаты.",
    ))

    card_funds = check(
        "funds", "Средства на весь срок поиска", basic_funds, "card",
        "Ориентир на 2026 год — 1 091 € нетто в месяц. Подтверждение может быть в форме блокированного счёта или принимаемой Verpflichtungserklärung. Уточняйте допустимый учёт дохода у консульства.",
        FUNDS_DOCUMENT,
    )
    card_cost = _cost("Подтверждение средств для Chancenkarte", "proof_of_funds", SEARCH_FUNDS, "card", "В месяц на заявленный срок. Порог для 12 месяцев составляет 13 092 €. Это средства на проживание.")
    card_steps = (
        "Рассчитайте количество месяцев поиска, проверьте доступные способы подтверждения средств и подготовьте подтверждение на весь срок.",
        "Подготовьте план поиска квалифицированной работы или меры признания.",
    )
    add_route("opportunity_recognized", "Chancenkarte — признанная квалификация (§ 20a)", "card", [
        check("qualification", "Признанная квалификация Fachkraft", _and(_or(academic, vocational), legal_qualification), "card_law", "Подходит немецкий или полностью признанный иностранный диплом. Для этого варианта баллы и язык не требуются.", DEGREE_DOCUMENT if education_type != "vocational" else VOCATIONAL_DOCUMENT),
        card_funds,
    ], [card_cost, *_recognition_costs(education_type, germany=True)], card_steps)

    language_basic = _or(f.level("german_level", "A1"), f.level("english_level", "B2"))
    points_detail = f"По доступным сведениям диапазон составляет {points['min']}–{points['max']}. Для этого варианта нужно не менее 6 баллов по официальной таблице."
    if points["experience_conflict"]:
        points_detail += " Указанные периоды опыта за пять и семь лет противоречат друг другу. Проверьте даты и исключите пересечения."
    add_route("opportunity_points", "Chancenkarte — по баллам (§§ 20a, 20b)", "card", [
        check("qualification", "Подтверждённая иностранная квалификация или частичное признание", _or(origin_or_ahk, partial), "points_law", "Решение немецкого органа о необходимых мерах заменяет подтверждение страны обучения для этого варианта.", "Подтверждение страны обучения, квалификация AHK или решение о частичном признании"),
        check("language", "Немецкий от A1 или английский от B2", language_basic, "card_law", "Ведомство проверяет, какой документ о языке оно принимает.", LANGUAGE_DOCUMENT),
        check("points", "Не менее шести баллов", points_pass, "points_table", points_detail, "Подтверждения использованных баллов по образованию, опыту, языкам и другим критериям"),
        card_funds,
    ], [card_cost, *_recognition_costs(education_type, germany=False)], (
        "Сверьте начисленные баллы с официальной таблицей и соберите документы только по критериям, на которые опираетесь.",
        *card_steps,
    ))

    add_route("vocational_training", "Профессиональное обучение Ausbildung (§ 16a)", "training", [
        check("training_place", "Место профессионального обучения", yes("training_offer"), "training_law", "Нужно место на подходящей программе. Школьное обучение должно приводить к признаваемому государством профессиональному документу.", "Договор Ausbildung или подтверждение зачисления"),
        check("german", "Достаточный немецкий для Ausbildung", _or(german_b1, yes("training_language_exception")), "training", "Обычно B1. Возможны подтверждение языка учебным заведением или подготовительный курс.", LANGUAGE_DOCUMENT),
        check("funds", "Средства на весь срок профессионального обучения", yes("training_funds"), "training", "В 2026 году школьное обучение — 959 € нетто в месяц. Производственное — оплата 1 048 € брутто или 822 € нетто. Возможны дополнительные средства или допустимая гарантия.", FUNDS_DOCUMENT),
        ba,
    ], [_cost("Средства для школьного Ausbildung", "proof_of_funds", 959, "training", "Нетто в месяц в 2026 году. При производственном обучении применяется порог учебного пособия, и недостаток можно компенсировать допустимым способом.")], (
        "Запросите у учебного заведения полный список условий обучения и подтвердите дату начала, оплату и требования к немецкому.",
    ))

    add_route("vocational_search", "Поиск места Ausbildung (§ 17(1))", "training", [
        check("age", "Возраст до 35 лет", f.test("age", lambda value: value < 35), "training_search_law", "Подать нужно до 35-летия."),
        check("school_access", "Подходящий школьный аттестат", yes("school_access"), "training_search_law", "Подходит аттестат немецкой школы за рубежом или документ с доступом в вуз в Германии либо стране получения.", "Аттестат и подтверждение доступа к высшему образованию"),
        check("german", "Немецкий от B1", german_b1, "training", "Уточните принимаемый сертификат у консульства.", LANGUAGE_DOCUMENT),
        check("funds", "Средства на срок поиска места обучения", basic_funds, "training", "В 2026 году ориентир составляет 1 091 € нетто в месяц на заявленный срок до девяти месяцев.", FUNDS_DOCUMENT),
    ], [_cost("Подтверждение средств для поиска Ausbildung", "proof_of_funds", SEARCH_FUNDS, "training", "В месяц в 2026 году. На максимальные девять месяцев — 9 819 €.")], (
        "Составьте список работодателей и учебных заведений, которые набирают по вашей специальности.",
    ))

    study_funds = _or(minimum("funds_monthly_eur", STUDY_FUNDS), yes("declaration_of_commitment"), yes("study_scholarship"))
    add_route("study", "Учёба в Германии (§ 16b)", "study", [
        check("admission", "Зачисление в признанное учебное заведение", yes("admission"), "study_law", "Подходит поступление на очную программу, включая предусмотренные законом подготовительные программы.", "Официальное решение о зачислении"),
        check("language", "Языковые условия программы", yes("study_language"), "study_law", "Уточните, проверил ли вуз уровень при зачислении или язык входит в программу подготовки.", LANGUAGE_DOCUMENT),
        check("funds", "Подтверждение финансирования учёбы", study_funds, "study", "В 2026 году 992 € нетто в месяц или 11 904 € в год. Допустимы стипендия или Verpflichtungserklärung.", FUNDS_DOCUMENT),
    ], [_cost("Подтверждение средств для учёбы", "proof_of_funds", STUDY_FUNDS * 12, "study", "В год, или 992 € в месяц в 2026 году."),
        _cost("Плата за учёбу и семестровый взнос", "variable", None, "study", "Уточните отдельно у вашего учебного заведения.")], (
        "Подтвердите у вуза сроки зачисления, язык программы и её стоимость.",
    ))

    routes = _rank_routes(results, f, job.value)
    route_questions = {}
    for route in routes:
        if route["status"] == "not_eligible":
            continue
        for question in route["questions"]:
            key = question["key"]
            entry = route_questions.setdefault(key, {**question, "route_ids": []})
            entry["route_ids"].append(route["id"])

    return {
        "as_of": today.isoformat(), "checked_on": CHECKED_ON, "threshold_year": THRESHOLD_YEAR,
        "fresh": fresh, "scope": {True: "within_scope", False: "outside_scope", None: "unknown"}[scope.value],
        "scope_label": scope_label, "scope_questions": scope_questions, "routes": routes,
        "questions": list(route_questions.values()), "opportunity_points": points,
        "recommended_route_ids": [route["id"] for route in routes if route["status"] != "not_eligible"][:3],
        "threshold_schedule": [
            {"from": "2026-01-01", "through": "2026-12-31", "verified": True,
             "annual_eur": [BLUE_STANDARD, BLUE_REDUCED, EXPERIENCED_SALARY, PENSION_SALARY],
             "monthly_eur": [SEARCH_FUNDS, STUDY_FUNDS], **_source("salary_base")},
            {"from": "2027-01-01", "through": "2027-12-31", "verified": False,
             "annual_eur": [round(106200 * rate / 1000, 2) for rate in (500, 453, 450, 550)],
             "monthly_eur": None, **_source("salary_base_2027")},
        ],
        "official_links": [
            {"label": SOURCES[key][0], "url": SOURCES[key][1], "checked_on": CHECKED_ON}
            for key in ("navigator", "apply", "anabin", "zab", "dab", "recognition", "ba", "salary_base", "funds_2026", "salary_base_2027")
        ],
    }


ROUTE_GOAL = {
    "blue_card": "work", "blue_card_it": "work", "skilled_academic": "work",
    "skilled_vocational": "work", "experienced_worker": "work",
    "opportunity_recognized": "search", "opportunity_points": "search",
    "recognition_partnership": "recognition", "recognition_measure": "recognition",
    "vocational_training": "training", "vocational_search": "training", "study": "study",
}


def _rank_routes(routes, facts, job):
    education = facts.validate("education_type") or facts.values.get("_education_hint")
    work_offer = job is True or (job is None and facts.values.get("_job_offer_document") is True)
    goal = facts.validate("visa_goal")
    if not goal:
        if work_offer:
            goal = "work"
        elif facts.validate("recognition_measure") is True or facts.validate("recognition_partnership_agreement") is True:
            goal = "recognition"
        elif facts.validate("admission") is True:
            goal = "study"
        elif facts.validate("training_offer") is True:
            goal = "training"
        else:
            goal = "search"
    goal_order = tuple(dict.fromkeys((goal, "work", "search", "recognition", "study", "training")))
    decisive = {
        "blue_card": ("qualification", "salary", "qualification_match"),
        "blue_card_it": ("it_job", "it_experience", "experience_level"),
        "skilled_academic": ("qualification", "qualified_job"),
        "skilled_vocational": ("qualification", "qualified_job"),
        "experienced_worker": ("experience", "non_regulated"),
        "recognition_partnership": ("agreement", "partnership_job"),
        "recognition_measure": ("recognition_notice", "measure"),
        "opportunity_recognized": ("qualification",),
        "opportunity_points": ("points", "qualification", "language"),
        "vocational_training": ("training_place",),
        "vocational_search": ("school_access", "age", "german"),
        "study": ("admission",),
    }

    def priority(route):
        key = route["id"]
        statuses = {item["id"]: item["status"] for item in route["requirements"]}
        education_fit = ((education == "academic" and key in {"blue_card", "skilled_academic"})
                         or (education == "tertiary_equivalent" and key == "blue_card")
                         or (education == "vocational" and key == "skilled_vocational"))
        route_goal = ROUTE_GOAL[key]
        goal_position = goal_order.index(route_goal)
        if not work_offer and route_goal == "work" and goal != "work":
            goal_position = goal_order.index("search") + 1
        decisive_met = all(statuses.get(gate) == "met" for gate in decisive[key])
        return (route["status"] == "not_eligible", goal_position, route["status"] != "eligible",
                not decisive_met, not education_fit)

    return sorted(routes, key=priority)
