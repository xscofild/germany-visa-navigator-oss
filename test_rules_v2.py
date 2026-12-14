import json
import unittest
from datetime import date

from visa_v2.rules import FIELDS, Facts, evaluate_routes


SNAPSHOT = date(2026, 12, 3)
APPLICANT = {
    "third_country_national": True,
    "filing_abroad": True,
    "age": 31,
    "passport_valid": True,
}
BLUE_CARD = {
    **APPLICANT,
    "education_type": "academic",
    "qualification_recognized_germany": True,
    "job_offer": True,
    "job_duration_months": 6,
    "job_is_permanent": False,
    "job_matches_qualification": True,
    "regulated_profession": False,
    "graduated_within_3_years": False,
    "shortage_occupation": False,
    "gross_annual_salary_eur": 50700,
}
SKILLED_WORKER = {
    **BLUE_CARD,
    "qualified_job": True,
    "first_issuance": True,
    "adequate_retirement_provision": False,
    "pension_threshold_exception": False,
    "recognized_route_funds": True,
}


def route(route_id, facts, as_of=SNAPSHOT):
    assessment = evaluate_routes(facts, as_of=as_of)
    return next(item for item in assessment["routes"] if item["id"] == route_id)


def requirement(assessment, requirement_id):
    return next(item for item in assessment["requirements"] if item["id"] == requirement_id)


class RulesTests(unittest.TestCase):
    def test_goal_and_applicable_qualification_drive_priority(self):
        baseline = {**APPLICANT, "_education_hint": "academic", "school_access": True, "german_level": "B1"}
        def ids(facts):
            return [item["id"] for item in evaluate_routes(facts, as_of=SNAPSHOT)["routes"]]
        self.assertEqual(ids(baseline)[:3], ["opportunity_recognized", "opportunity_points", "blue_card"])
        self.assertEqual(ids({**baseline, "_job_offer_document": True})[:2], ["blue_card", "skilled_academic"])
        self.assertEqual(ids({**baseline, "_job_offer_document": True, "job_offer": False})[0], "opportunity_recognized")
        self.assertEqual(ids({**baseline, "visa_goal": "training", "training_offer": True})[0], "vocational_training")
        self.assertEqual(ids({**BLUE_CARD, "visa_goal": "study", "admission": True})[0], "study")
        self.assertEqual(requirement(route("blue_card", {**baseline, "_job_offer_document": True}), "job_offer")["status"], "unknown")

    def test_all_twelve_routes_require_their_decisive_legal_conditions(self):
        ordinary = {**SKILLED_WORKER, "qualification_recognized_origin": True, "training_duration_years": 2}
        cases = {
            "blue_card": (BLUE_CARD, {"gross_annual_salary_eur": 50699.99}, "salary"),
            "blue_card_it": ({**BLUE_CARD, "it_job": True, "it_experience_years_last_7": 3,
                              "it_experience_at_degree_level": True, "gross_annual_salary_eur": 45934.20},
                             {"it_experience_years_last_7": 2.99}, "it_experience"),
            "skilled_academic": (ordinary, {"qualification_recognized_germany": False}, "qualification"),
            "skilled_vocational": ({**ordinary, "education_type": "vocational"}, {"qualified_job": False}, "qualified_job"),
            "experienced_worker": ({**ordinary, "relevant_experience_years_last_5": 2, "gross_annual_salary_eur": 45630,
                                    "tariff_employer": False}, {"gross_annual_salary_eur": 45629.99}, "salary"),
            "recognition_partnership": ({**ordinary, "recognition_partnership_agreement": True, "suitable_employer": True,
                                         "german_level": "A2", "partnership_language_appropriate": True},
                                        {"german_level": "A1"}, "german"),
            "recognition_measure": ({**APPLICANT, "partial_recognition": True, "recognition_measure": True,
                                     "measure_language": True, "measure_funds": True},
                                    {"partial_recognition": False}, "recognition_notice"),
            "opportunity_recognized": ({**ordinary, "funds_monthly_eur": 1091, "declaration_of_commitment": False},
                                       {"funds_monthly_eur": 1090.99}, "funds"),
            "opportunity_points": ({**APPLICANT, "partial_recognition": True, "german_level": "A1",
                                    "english_level": "none", "funds_monthly_eur": 1091},
                                   {"german_level": "none"}, "language"),
            "vocational_training": ({**APPLICANT, "training_offer": True, "german_level": "B1", "training_funds": True,
                                     "training_language_exception": False}, {"german_level": "A2"}, "german"),
            "vocational_search": ({**APPLICANT, "age": 34, "school_access": True, "german_level": "B1",
                                   "funds_monthly_eur": 1091}, {"age": 35}, "age"),
            "study": ({**APPLICANT, "admission": True, "study_language": True, "funds_monthly_eur": 992,
                       "declaration_of_commitment": False, "study_scholarship": False},
                      {"funds_monthly_eur": 991.99}, "funds"),
        }
        self.assertEqual(set(cases), {entry["id"] for entry in evaluate_routes({}, as_of=SNAPSHOT)["routes"]})
        for route_id, (facts, disqualifier, key) in cases.items():
            with self.subTest(route=route_id):
                self.assertEqual(route(route_id, facts)["status"], "eligible")
                rejected = route(route_id, {**facts, **disqualifier})
                self.assertEqual(rejected["status"], "not_eligible")
                self.assertEqual(requirement(rejected, key)["status"], "unmet")

    def test_language_levels_are_separate_from_chancenkarte_points(self):
        result = evaluate_routes({**APPLICANT, 'english_level': 'C1', 'german_level': 'A2'}, as_of=SNAPSHOT)
        items = {item['language_key']: item for item in result['opportunity_points']['items'] if 'language_key' in item}
        self.assertEqual((items['english_level']['language_level'], items['english_level']['min']), ('C1', 1))
        self.assertEqual((items['german_level']['language_level'], items['german_level']['min']), ('A2', 1))

    def assert_route(self, route_id, facts, expected):
        self.assertEqual(route(route_id, facts)["status"], expected)

    def test_questions_progress_from_scope_to_offer_and_stop_on_blocker(self):
        keys = lambda assessment: [item['key'] for item in assessment['next_questions']]
        self.assertEqual(keys(route('blue_card', {})), ['third_country_national', 'filing_abroad', 'age'])
        self.assertEqual(keys(route('blue_card', APPLICANT)), ['job_offer'])
        self.assertEqual(keys(route('blue_card', APPLICANT | {'job_offer': False})), [])
        self.assertLessEqual(len(keys(route('blue_card', APPLICANT | {'job_offer': True}))), 3)

    def test_documented_experience_can_establish_points_without_an_exact_duration_answer(self):
        case = APPLICANT | {'_qualification_months_last_5': 24, '_qualification_months_last_7': 61}
        assessment = evaluate_routes(case, as_of=SNAPSHOT)
        item = next(item for item in assessment['opportunity_points']['items'] if 'Опыт' in item['label'])
        self.assertEqual((item['min'], item['max']), (3, 3))

    def test_blue_card_salary_and_duration_boundaries(self):
        for salary, recent, expected in (
            (50700, False, "eligible"),
            (50699.99, False, "not_eligible"),
            (45934.20, True, "eligible"),
            (45934.19, True, "not_eligible"),
        ):
            with self.subTest(salary=salary, recent=recent):
                self.assert_route("blue_card", {
                    **BLUE_CARD,
                    "gross_annual_salary_eur": salary,
                    "graduated_within_3_years": recent,
                }, expected)
        self.assert_route("blue_card", {**BLUE_CARD, "job_duration_months": 5.99}, "not_eligible")
        self.assert_route("blue_card", {**BLUE_CARD, "job_duration_months": 0, "job_is_permanent": True}, "eligible")

    def test_blue_card_reduced_threshold_exposes_pending_ba(self):
        reduced = route("blue_card", {
            **BLUE_CARD, "gross_annual_salary_eur": 45934.20, "shortage_occupation": True,
        })
        approval = requirement(reduced, "ba")
        self.assertTrue(approval["authority_review"])
        self.assertEqual(approval["status"], "unknown")
        self.assertEqual(approval["question_keys"], [])
        self.assertEqual(requirement(route("blue_card", BLUE_CARD), "ba")["status"], "not_applicable")

    def test_it_blue_card_experience_boundary(self):
        facts = {
            **BLUE_CARD,
            "education_type": "none",
            "it_job": True,
            "it_experience_at_degree_level": True,
            "gross_annual_salary_eur": 45934.20,
        }
        self.assert_route("blue_card_it", {**facts, "it_experience_years_last_7": 3}, "eligible")
        self.assert_route("blue_card_it", {**facts, "it_experience_years_last_7": 2.99}, "not_eligible")
        self.assert_route("blue_card_it", {**facts, "it_experience_years_last_7": 7.01}, "needs_information")

    def test_equivalent_tertiary_route_requires_level_and_duration(self):
        facts = {**BLUE_CARD, "education_type": "tertiary_equivalent", "training_duration_years": 3}
        self.assert_route("blue_card", facts, "needs_information")
        self.assert_route("blue_card", {**facts, "tertiary_level_6": True}, "eligible")
        self.assert_route("blue_card", {**facts, "tertiary_level_6": True, "training_duration_years": 2.99}, "not_eligible")

    def test_work_visa_age_salary_and_pension(self):
        for updates, expected in (
            ({"age": 43, "gross_annual_salary_eur": 40000}, "eligible"),
            ({"age": 44, "gross_annual_salary_eur": 40000}, "needs_information"),
            ({"age": 44, "gross_annual_salary_eur": 40000, "turns_45_before_issuance": False}, "eligible"),
            ({"age": 44, "gross_annual_salary_eur": 40000, "turns_45_before_issuance": True}, "not_eligible"),
            ({"age": 45, "gross_annual_salary_eur": 55769.99}, "not_eligible"),
            ({"age": 45, "gross_annual_salary_eur": 55770}, "eligible"),
            ({"age": 45, "adequate_retirement_provision": True}, "eligible"),
            ({"age": 45, "first_issuance": False}, "eligible"),
            ({"age": 45, "pension_threshold_exception": True}, "eligible"),
            ({"age": 45, "first_issuance": None}, "needs_information"),
        ):
            with self.subTest(updates=updates):
                self.assert_route("skilled_academic", {**SKILLED_WORKER, **updates}, expected)

    def test_experienced_worker_tariff_regulation_and_it_exception(self):
        facts = {
            **SKILLED_WORKER,
            "education_type": "none",
            "ahk_qualification": False,
            "it_job": True,
            "ict_job": False,
            "first_ba_approval": True,
            "relevant_experience_years_last_5": 2,
            "tariff_employer": True,
            "salary_tariff_compliant": True,
        }
        for updates, expected in (
            ({"gross_annual_salary_eur": 40000}, "eligible"),
            ({"gross_annual_salary_eur": 45629.99, "salary_tariff_compliant": False}, "not_eligible"),
            ({"gross_annual_salary_eur": 45630, "salary_tariff_compliant": False}, "eligible"),
            ({"regulated_profession": True}, "not_eligible"),
            ({"it_job": False}, "not_eligible"),
            ({"age": 45, "gross_annual_salary_eur": 40000}, "not_eligible"),
            ({"age": 45, "gross_annual_salary_eur": 40000, "adequate_retirement_provision": True}, "eligible"),
            ({"age": 45, "gross_annual_salary_eur": 40000, "first_ba_approval": False}, "eligible"),
            ({"age": 45, "gross_annual_salary_eur": 40000, "first_issuance": False}, "not_eligible"),
        ):
            with self.subTest(updates=updates):
                self.assert_route("experienced_worker", {**facts, **updates}, expected)

    def test_opportunity_card_recognized_path_requires_no_language(self):
        facts = {
            **APPLICANT, "education_type": "academic", "qualification_recognized_germany": True,
            "declaration_of_commitment": False, "german_level": "none", "english_level": "none",
        }
        self.assert_route("opportunity_recognized", {**facts, "funds_monthly_eur": 1091}, "eligible")
        self.assert_route("opportunity_recognized", {**facts, "funds_monthly_eur": 1090.99}, "not_eligible")
        self.assert_route("opportunity_recognized", {**facts, "declaration_of_commitment": True}, "eligible")

    def test_opportunity_card_minimum_age_scoring_and_conflict(self):
        facts = {
            **APPLICANT, "education_type": "none", "qualification_recognized_origin": False,
            "ahk_qualification": False, "partial_recognition": True, "funds_monthly_eur": 1091,
            "german_level": "B1", "english_level": "none",
        }
        self.assert_route("opportunity_points", facts, "eligible")
        for age, expected in ((34, 2), (35, 1), (39, 1), (40, 0)):
            with self.subTest(age=age):
                points = evaluate_routes({**APPLICANT, "age": age}, as_of=SNAPSHOT)["opportunity_points"]
                self.assertEqual(points["items"][5]["min"], expected)
                self.assertEqual(points["items"][5]["max"], expected)
        points = evaluate_routes({
            **APPLICANT, "qualification_experience_years_last_5": 5,
            "qualification_experience_years_last_7": 2,
        }, as_of=SNAPSHOT)["opportunity_points"]
        self.assertTrue(points["experience_conflict"])
        self.assertEqual(points["items"][2]["min"], 0)

    def test_pending_questions_skip_satisfied_alternatives_and_deduplicate(self):
        facts = {**BLUE_CARD, "job_is_permanent": True, "job_duration_months": None, "age": None}
        report = evaluate_routes(facts, as_of=SNAPSHOT)
        blue = route("blue_card", facts)
        self.assertEqual(blue["status"], "needs_information")
        self.assertEqual([item["key"] for item in blue["questions"]], ["age"])
        self.assertEqual(requirement(blue, "contract_duration")["status"], "met")
        self.assertEqual(requirement(blue, "scope")["status"], "unknown")
        questions = report["questions"]
        self.assertEqual(len({item["key"] for item in questions}), len(questions))
        age = next(item for item in questions if item["key"] == "age")
        self.assertIn("blue_card", age["route_ids"])
        self.assertNotIn("skilled_vocational", age["route_ids"])

    def test_scope_and_year_guard(self):
        outside = route("blue_card", {**BLUE_CARD, "filing_abroad": False})
        self.assertEqual(outside["status"], "needs_information")
        self.assertEqual(outside["questions"], [])
        self.assertEqual(requirement(outside, "scope")["status"], "unmet")
        for salary in (60000, 40000):
            stale = route("blue_card", {**BLUE_CARD, "gross_annual_salary_eur": salary}, date(2027, 1, 1))
            self.assertEqual(stale["status"], "needs_information")
            self.assertEqual(requirement(stale, "freshness")["status"], "unknown")
            self.assertEqual(requirement(stale, "salary")["status"], "unknown")
        end_of_year = evaluate_routes(BLUE_CARD, as_of=date(2026, 12, 31))
        current, pending = end_of_year["threshold_schedule"]
        self.assertTrue(end_of_year["fresh"])
        self.assertEqual((current["through"], pending["from"]), ("2026-12-31", "2027-01-01"))
        self.assertTrue(current["verified"])
        self.assertFalse(pending["verified"])
        self.assertEqual(pending["annual_eur"], [53100, 48108.60, 47790, 58410])
        self.assertIsNone(pending["monthly_eur"])

    def test_education_boundary_examples(self):
        self.assert_route("vocational_search", {**APPLICANT, "age": 35}, "not_eligible")
        study = {**APPLICANT, "admission": True, "study_language": True, "funds_monthly_eur": 992}
        self.assert_route("study", study, "eligible")
        self.assert_route("study", {**study, "funds_monthly_eur": 991.99}, "needs_information")

    def test_recognition_routes_distinguish_origin_and_german_equivalence(self):
        profile = {
            **APPLICANT, "education_type": "vocational", "training_duration_years": 2,
            "qualification_recognized_origin": True, "qualification_recognized_germany": False,
            "job_offer": True, "qualified_job": True, "recognition_partnership_agreement": True,
            "suitable_employer": True, "german_level": "A2", "partnership_language_appropriate": True,
            "recognized_route_funds": True,
        }
        self.assert_route("recognition_partnership", profile, "eligible")
        self.assert_route("recognition_partnership", {**profile, "training_duration_years": 1.99}, "not_eligible")
        self.assert_route("recognition_partnership", {**profile, "german_level": "A1"}, "not_eligible")
        self.assert_route("skilled_vocational", profile, "not_eligible")
        self.assert_route("recognition_measure", {**profile, "partial_recognition": True,
            "recognition_measure": True, "measure_language": True, "measure_funds": True}, "eligible")

    def test_metadata_and_invalid_values(self):
        report = evaluate_routes({}, as_of=SNAPSHOT)
        self.assertEqual(len(report["routes"]), 12)
        self.assertTrue(all(item["status"] == "needs_information" for item in report["routes"]))
        for item in report["routes"]:
            for record in (*item["requirements"], *item["documents"], *item["costs"]):
                self.assertTrue(record["source"].startswith("https://"))
                self.assertEqual(record["checked_on"], SNAPSHOT.isoformat())
        self.assertEqual({q["key"] for q in report["scope_questions"]}, {"age", "filing_abroad", "third_country_national"})
        self.assertTrue(all(q["key"] in FIELDS for q in report["questions"]))
        self.assertIsNone(Facts({"age": True}).validate("age"))
        self.assertIsNone(Facts({"age": 31.5}).validate("age"))
        self.assertIsNone(Facts({"gross_annual_salary_eur": float("inf")}).validate("gross_annual_salary_eur"))
        self.assertEqual(Facts({"gross_annual_salary_eur": 0}).validate("gross_annual_salary_eur"), 0)
        self.assertEqual(Facts({"job_offer": False}).validate("job_offer"), False)
        json.dumps(report, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
