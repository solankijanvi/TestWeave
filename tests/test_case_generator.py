import unittest

from app.ai.test_case_generator import (
    TestCase,
    TestStep,
    validate_test_case_quality,
)


class TestTestCaseQuality(unittest.TestCase):

    def setUp(self):
        self.test_case = TestCase(
            test_case_id="TC-001",
            scenario_id="TS-001",
            title="Verify Predict button visibility",
            objective="Check that the Predict button is displayed.",
            source_url="https://example.com/predict",
            preconditions=["The prediction page is accessible."],
            test_steps=[
                TestStep(
                    step_number=1,
                    action="Open the prediction page.",
                    expected_result="The prediction page is displayed.",
                ),
                TestStep(
                    step_number=2,
                    action="Locate the Predict button.",
                    expected_result="The Predict button is visible.",
                ),
            ],
            expected_result="The Predict button is visible.",
            priority="High",
            test_type="UI",
            evidence=["Observed button: Predict"],
        )

    def test_valid_test_case_has_no_quality_findings(self):
        findings = validate_test_case_quality(self.test_case)

        self.assertEqual(findings, [])

    def test_detects_blank_required_fields(self):
        fields = (
            "test_case_id",
            "scenario_id",
            "title",
            "objective",
            "source_url",
            "expected_result",
        )

        for field in fields:
            with self.subTest(field=field):
                test_case = self.test_case.model_copy(
                    update={field: "   "}
                )

                findings = validate_test_case_quality(test_case)

                self.assertTrue(
                    any(
                        finding["field"] == field
                        and finding["severity"] == "High"
                        for finding in findings
                    )
                )

    def test_detects_blank_step_action(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    self.test_case.test_steps[0].model_copy(
                        update={"action": "   "}
                    )
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_detects_blank_step_expected_result(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    self.test_case.test_steps[0].model_copy(
                        update={"expected_result": ""}
                    )
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_detects_non_sequential_step_numbers(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    self.test_case.test_steps[0],
                    self.test_case.test_steps[1].model_copy(
                        update={"step_number": 3}
                    ),
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

    def test_detects_vague_title(self):
        test_case = self.test_case.model_copy(
            update={"title": "Test functionality"}
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "title"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

    def test_detects_vague_objective(self):
        test_case = self.test_case.model_copy(
            update={"objective": "Verify the system"}
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "objective"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )

    def test_detects_generic_expected_result(self):
        test_case = self.test_case.model_copy(
            update={
                "expected_result": "Everything works as expected."
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "expected_result"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_findings_include_required_fields(self):
        test_case = self.test_case.model_copy(
            update={"title": ""}
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(findings)

        for finding in findings:
            self.assertEqual(
                set(finding),
                {
                    "test_case_id",
                    "severity",
                    "field",
                    "message",
                },
            )
            self.assertEqual(finding["test_case_id"], "TC-001")

    def test_quality_validation_does_not_modify_test_case(self):
        original = self.test_case.model_dump()

        validate_test_case_quality(self.test_case)

        self.assertEqual(self.test_case.model_dump(), original)

    def test_empty_preconditions_and_evidence_are_allowed(self):
        test_case = self.test_case.model_copy(
            update={
                "preconditions": [],
                "evidence": [],
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertFalse(
            any(
                finding["field"] in ("preconditions", "evidence")
                for finding in findings
            )
        )

    def test_detects_empty_test_steps(self):
        test_case = TestCase.model_construct(
            **{
                **self.test_case.model_dump(),
                "test_steps": [],
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_detects_vague_step_expected_result(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    self.test_case.test_steps[0].model_copy(
                        update={
                            "expected_result": "Everything works."
                        }
                    )
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_allows_specific_step_expected_result(self):
        findings = validate_test_case_quality(self.test_case)

        self.assertFalse(
            any(
                finding["field"] == "test_steps"
                and finding["severity"] == "High"
                for finding in findings
            )
        )

    def test_allows_empty_test_data_for_navigation(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    self.test_case.test_steps[0].model_copy(
                        update={"test_data": ""}
                    )
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertFalse(
            any(
                finding["field"] == "test_data"
                for finding in findings
            )
        )

    def test_detects_missing_test_data_for_enter_action(self):
        test_case = self.test_case.model_copy(
            update={
                "test_steps": [
                    TestStep(
                        step_number=1,
                        action="Enter text into the name field.",
                        test_data="",
                        expected_result="The name field contains the entered text.",
                    )
                ]
            }
        )

        findings = validate_test_case_quality(test_case)

        self.assertTrue(
            any(
                finding["field"] == "test_data"
                and finding["severity"] == "Medium"
                for finding in findings
            )
        )



if __name__ == "__main__":
    unittest.main()
