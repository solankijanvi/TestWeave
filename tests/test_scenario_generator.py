import unittest
from unittest.mock import Mock

from app.ai.scenario_generator import (
    TestScenario,
    ScenarioDocument,
    fallback_scenarios,
    build_scenario_prompt,
    generate_page_scenarios,
    validate_scenario_grounding,
    find_duplicate_scenarios,
    validate_scenario_quality,
)

class TestFindDuplicateScenarios(unittest.TestCase):

    def setUp(self):
        self.scenario = TestScenario(
            scenario_id="TS-001",
            title="Verify Predict button",
            objective="Check Predict button visibility",
            source_url="https://example.com/predict",
            preconditions=["Page is loaded"],
            steps=["Open the page", "Check the Predict button"],
            expected_result="The Predict button is visible",
            priority="High",
            test_type="UI",
            evidence=["Observed Predict button"],
        )

    def test_detects_exact_duplicate_scenarios(self):
        duplicate = self.scenario.model_copy(
            update={"scenario_id": "TS-002"}
        )

        result = find_duplicate_scenarios(
            [self.scenario, duplicate]
        )

        self.assertEqual(result, [("TS-001", "TS-002")])

    def test_does_not_match_different_source_urls(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "source_url": "https://example.com/reviews",
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [],
        )

    def test_does_not_match_different_test_types(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "test_type": "Functional",
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [],
        )

    def test_does_not_match_different_steps(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "steps": ["Open the page", "Check the Submit button"],
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [],
        )

    def test_does_not_match_different_expected_results(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "expected_result": "The Predict button is enabled",
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [],
        )

    def test_ignores_case_and_extra_whitespace(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "title": "  VERIFY PREDICT BUTTON ",
                "objective": "CHECK   PREDICT BUTTON VISIBILITY",
                "steps": [
                    " Open the page ",
                    "CHECK THE PREDICT BUTTON",
                ],
                "expected_result": "THE PREDICT BUTTON IS VISIBLE ",
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [("TS-001", "TS-002")],
        )

    def test_ignores_priority_and_evidence(self):
        other = self.scenario.model_copy(
            update={
                "scenario_id": "TS-002",
                "priority": "Low",
                "evidence": ["Different evidence"],
            }
        )

        self.assertEqual(
            find_duplicate_scenarios([self.scenario, other]),
            [("TS-001", "TS-002")],
        )

    def test_returns_no_duplicates_for_single_scenario(self):
        self.assertEqual(
            find_duplicate_scenarios([self.scenario]),
            [],
        )

class TestFallbackScenarios(unittest.TestCase):

    def setUp(self):
        self.page = {
            "url": "https://example.com/predict",
            "title": "Cattle Prediction",
            "headings": ["Predict Disease"],
            "links": [
                {"text": "Home", "href": "/"},
            ],
            "inputs": [
                {"name": "age", "type": "number"},
            ],
            "selects": [
                {"name": "symptoms"},
            ],
            "textareas": [
                {"name": "description"},
            ],
            "forms": [
                {"id": "prediction-form"},
            ],
            "buttons": [
                {"text": "Predict"},
            ],
        }

    def test_generates_scenarios_from_observed_elements(self):
        scenarios = fallback_scenarios(self.page)

        self.assertGreater(len(scenarios), 0)
        self.assertTrue(
            any(s.test_type == "Navigation" for s in scenarios)
        )
        self.assertTrue(
            any(s.test_type == "Form" for s in scenarios)
        )
        self.assertTrue(
            any(s.test_type == "UI" for s in scenarios)
        )

    def test_fallback_scenarios_have_traceability(self):
        scenarios = fallback_scenarios(self.page)

        for scenario in scenarios:
            self.assertEqual(
                scenario.source_url,
                self.page["url"],
            )
            self.assertTrue(scenario.evidence)
            self.assertTrue(scenario.steps)

    def test_generates_page_load_scenario_when_no_elements_exist(self):
        page = {
            "url": "https://example.com/empty",
            "title": "",
            "headings": [],
            "links": [],
            "inputs": [],
            "selects": [],
            "textareas": [],
            "forms": [],
            "buttons": [],
        }

        scenarios = fallback_scenarios(page)

        self.assertEqual(len(scenarios), 1)
        self.assertEqual(
            scenarios[0].title,
            "Verify page loads",
        )

    def test_assigns_temporary_scenario_ids(self):
        scenarios = fallback_scenarios(self.page)

        self.assertEqual(
            scenarios[0].scenario_id,
            "TEMP-001",
        )


class TestBuildScenarioPrompt(unittest.TestCase):

    def test_prompt_includes_page_analysis_and_requirements(self):
        page = {
            "url": "https://example.com/predict",
            "title": "Prediction",
            "headings": ["Predict Disease"],
            "text": "Enter cattle details.",
            "links": [],
            "inputs": [{"name": "age"}],
            "selects": [],
            "textareas": [],
            "forms": [],
            "buttons": [],
        }

        analysis = {
            "analysis": {
                "page_purpose": "Prediction",
            },
            "analysis_source": "gemini",
        }

        requirements = [
            {
                "requirement_id": "REQ-001",
                "title": "Age input",
                "source_url": page["url"],
                "evidence": ["Observed input: age"],
            }
        ]

        prompt = build_scenario_prompt(
            page,
            analysis,
            requirements,
        )

        self.assertIn(page["url"], prompt)
        self.assertIn("Prediction", prompt)
        self.assertIn("REQ-001", prompt)
        self.assertIn("Observed input: age", prompt)

    def test_prompt_limits_visible_text_and_links(self):
        page = {
            "url": "https://example.com",
            "text": "x" * 3000,
            "links": [
                {"text": f"Link {i}", "href": f"/{i}"}
                for i in range(40)
            ],
        }

        prompt = build_scenario_prompt(
            page,
            {},
            [],
        )

        self.assertNotIn("x" * 1501, prompt)
        self.assertIn("Link 29", prompt)
        self.assertNotIn("Link 30", prompt)

class TestScenarioGrounding(unittest.TestCase):

    def setUp(self):
        self.page = {
            "url": "https://example.com/contact",
            "forms": [{"id": "contact-form"}],
        }

    def create_scenario(self, expected_result, test_type="Form"):
        return TestScenario(
            scenario_id="TEMP-001",
            title="Verify contact form",
            objective="Check the contact form.",
            source_url=self.page["url"],
            preconditions=["The contact page is accessible."],
            steps=[
                "Open the contact page.",
                "Locate the contact form.",
            ],
            expected_result=expected_result,
            priority="Medium",
            test_type=test_type,
            evidence=["Observed contact form."],
        )

    def test_rejects_unsupported_post_request_claim(self):
        scenario = self.create_scenario(
            "The contact form submits a POST request "
            "with the populated field values."
        )

        with self.assertRaisesRegex(ValueError, "not established"):
            validate_scenario_grounding(scenario, self.page)

    def test_rejects_unsupported_server_processing_claim(self):
        scenario = self.create_scenario(
            "The server processes and stores the submitted data."
        )

        with self.assertRaisesRegex(ValueError, "not established"):
            validate_scenario_grounding(scenario, self.page)

    def test_allows_form_visibility_check(self):
        scenario = self.create_scenario(
            "The contact form is visible on the page."
        )

        validate_scenario_grounding(scenario, self.page)

    def test_allows_field_and_button_visibility_check(self):
        scenario = self.create_scenario(
            "The name field and Submit button are visible."
        )

        validate_scenario_grounding(scenario, self.page)

    def test_allows_successfully_displayed_form(self):
        scenario = self.create_scenario(
            "The contact form is successfully displayed."
        )

        validate_scenario_grounding(scenario, self.page)

    def test_rejects_successfully_submitted_form(self):
        scenario = self.create_scenario(
            "The contact form is successfully submitted."
        )

        with self.assertRaisesRegex(ValueError, "not established"):
            validate_scenario_grounding(scenario, self.page)

class TestGeneratePageScenarios(unittest.TestCase):

    def setUp(self):
        self.page = {
            "url": "https://example.com/predict",
            "title": "Prediction",
            "headings": ["Predict Disease"],
            "links": [],
            "inputs": [{"name": "age"}],
            "selects": [],
            "textareas": [],
            "forms": [],
            "buttons": [],
        }

        self.scenario = TestScenario(
            scenario_id="TEMP-001",
            title="Verify age input",
            objective="Check that the age input is displayed.",
            source_url=self.page["url"],
            preconditions=["The application page is accessible."],
            steps=[
                "Open the prediction page.",
                "Locate the age input.",
            ],
            expected_result="The age input is visible.",
            priority="Medium",
            test_type="Form",
            evidence=["Observed input: age"],
        )

    def test_returns_gemini_scenarios_when_llm_succeeds(self):
        llm = Mock()
        structured_llm = Mock()

        structured_llm.invoke.return_value = ScenarioDocument(
            scenarios=[self.scenario]
        )
        llm.with_structured_output.return_value = structured_llm

        scenarios, source = generate_page_scenarios(
            self.page,
            {},
            [],
            llm,
        )

        self.assertEqual(source, "gemini")
        self.assertEqual(scenarios, [self.scenario])

        llm.with_structured_output.assert_called_once_with(
            ScenarioDocument
        )
        structured_llm.invoke.assert_called_once()

    def test_returns_fallback_when_gemini_claims_unsupported_form_submission(self):
        page = {
            **self.page,
            "forms": [{"id": "contact-form"}],
            "url": "https://example.com/contact",
        }

        invalid_scenario = self.scenario.model_copy(
            update={
                "source_url": page["url"],
                "title": "Submit contact form",
                "objective": "Verify contact form submission.",
                "expected_result": (
                    "The contact form submits a POST request "
                    "with the populated field values."
                ),
            }
        )

        llm = Mock()
        structured_llm = Mock()
        structured_llm.invoke.return_value = ScenarioDocument(
            scenarios=[invalid_scenario]
        )
        llm.with_structured_output.return_value = structured_llm

        scenarios, source = generate_page_scenarios(
            page,
            {},
            [],
            llm,
        )

        self.assertEqual(source, "fallback")
        self.assertGreater(len(scenarios), 0)

        self.assertTrue(
            all(
                scenario.source_url == page["url"]
                for scenario in scenarios
            )
        )

        self.assertFalse(
            any(
                "post request" in scenario.expected_result.lower()
                for scenario in scenarios
            )
        )

    def test_returns_fallback_when_llm_fails(self):
        llm = Mock()
        llm.with_structured_output.side_effect = RuntimeError(
            "Simulated Gemini failure"
        )

        scenarios, source = generate_page_scenarios(
            self.page,
            {},
            [],
            llm,
        )

        self.assertEqual(source, "fallback")
        self.assertGreater(len(scenarios), 0)

    def test_returns_fallback_when_llm_is_missing(self):
        scenarios, source = generate_page_scenarios(
            self.page,
            {},
            [],
            llm=None,
        )

        self.assertEqual(source, "fallback")
        self.assertGreater(len(scenarios), 0)

    def test_returns_fallback_when_gemini_returns_empty_scenarios(self):
        llm = Mock()
        structured_llm = Mock()

        structured_llm.invoke.return_value = ScenarioDocument(
            scenarios=[]
        )
        llm.with_structured_output.return_value = structured_llm

        scenarios, source = generate_page_scenarios(
            self.page,
            {},
            [],
            llm,
        )

        self.assertEqual(source, "fallback")
        self.assertGreater(len(scenarios), 0)

    def test_returns_fallback_when_source_url_does_not_match(self):
        llm = Mock()
        structured_llm = Mock()

        invalid_scenario = self.scenario.model_copy(
            update={"source_url": "https://other.example.com"}
        )

        structured_llm.invoke.return_value = ScenarioDocument(
            scenarios=[invalid_scenario]
        )
        llm.with_structured_output.return_value = structured_llm

        scenarios, source = generate_page_scenarios(
            self.page,
            {},
            [],
            llm,
        )

        self.assertEqual(source, "fallback")
        self.assertGreater(len(scenarios), 0)


class TestScenarioQuality(unittest.TestCase):

    def setUp(self):
        self.scenario = TestScenario(
            scenario_id="TS-001",
            title="Verify Predict button visibility",
            objective="Check that the Predict button is displayed.",
            source_url="https://example.com/predict",
            preconditions=["The prediction page is accessible."],
            steps=[
                "Open the prediction page.",
                "Locate the Predict button.",
            ],
            expected_result="The Predict button is visible.",
            priority="High",
            test_type="UI",
            evidence=["Observed button: Predict"],
        )

    def test_valid_scenario_has_no_quality_findings(self):
        findings = validate_scenario_quality(self.scenario)

        self.assertEqual(findings, [])

    def test_detects_blank_title(self):
        scenario = self.scenario.model_copy(update={"title": "   "})

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "title"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_detects_blank_objective(self):
        scenario = self.scenario.model_copy(update={"objective": ""})

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(finding["field"] == "objective" for finding in findings)
        )

    def test_detects_blank_expected_result(self):
        scenario = self.scenario.model_copy(
            update={"expected_result": "  "}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "expected_result"
                for finding in findings
            )
        )

    def test_detects_blank_step(self):
        scenario = self.scenario.model_copy(
            update={"steps": ["Open the page.", "   "]}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(finding["field"] == "steps" for finding in findings)
        )

    def test_detects_blank_evidence_item(self):
        scenario = self.scenario.model_copy(
            update={"evidence": ["Observed button", " "]}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(finding["field"] == "evidence" for finding in findings)
        )

    def test_detects_vague_objective(self):
        scenario = self.scenario.model_copy(
            update={"objective": "Test functionality"}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "objective"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

    def test_detects_vague_title(self):
        scenario = self.scenario.model_copy(
            update={"title": "Test functionality"}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "title"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

    def test_detects_unobservable_expected_result(self):
        scenario = self.scenario.model_copy(
            update={
                "expected_result": "Everything works as expected."
            }
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "expected_result"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_findings_include_required_fields(self):
        scenario = self.scenario.model_copy(update={"title": ""})

        findings = validate_scenario_quality(scenario)

        self.assertTrue(findings)

        for finding in findings:
            self.assertEqual(
                set(finding),
                {"scenario_id", "severity", "field", "message"},
            )
            self.assertEqual(finding["scenario_id"], "TS-001")

    def test_quality_validation_does_not_modify_scenario(self):
        original = self.scenario.model_dump()

        validate_scenario_quality(self.scenario)

        self.assertEqual(self.scenario.model_dump(), original)

    def test_empty_preconditions_are_allowed(self):
        scenario = self.scenario.model_copy(
            update={"preconditions": []}
        )

        findings = validate_scenario_quality(scenario)

        self.assertFalse(
            any(finding["field"] == "preconditions" for finding in findings)
        )

    def test_vague_phrase_detection_ignores_case_and_extra_whitespace(self):
        scenario = self.scenario.model_copy(
            update={"title": "  TEST   FUNCTIONALITY  "}
        )

        findings = validate_scenario_quality(scenario)

        self.assertTrue(
            any(
                finding["field"] == "title"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

if __name__ == "__main__":
    unittest.main()
