import json
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI


ROOT_DIR = Path(__file__).resolve().parents[2]
CRAWL_FILE = ROOT_DIR / "data" / "application.json"
ANALYSIS_FILE = ROOT_DIR / "data" / "ai_analysis.json"
REQUIREMENTS_FILE = ROOT_DIR / "data" / "requirements.json"
OUTPUT_FILE = ROOT_DIR / "data" / "test_scenarios.json"


class TestScenario(BaseModel):
    scenario_id: str
    title: str
    objective: str
    source_url: str = Field(min_length=1)
    preconditions: list[str] = Field(default_factory=list)
    steps: list[str] = Field(min_length=1)
    expected_result: str
    priority: Literal["High", "Medium", "Low"]
    test_type: Literal[
        "UI", "Navigation", "Form", "Validation", "Functional"
    ]
    evidence: list[str] = Field(min_length=1)


def validate_scenario_grounding(
    scenario: TestScenario,
    page: dict,
) -> None:
    """Reject unsupported form-processing claims based on crawl evidence."""

    if scenario.test_type != "Form":
        return

    if not page.get("forms"):
        return

    # Steps may legitimately say "click the Submit button".
    # Check the claimed outcome, not the interaction instruction.
    claim_text = " ".join(
        [
            scenario.title,
            scenario.objective,
            scenario.expected_result,
        ]
    ).lower()

    unsupported_claims = (
        "post request",
        "http request",
        "post to",
        "post method",
        "server",
        "backend",
        "database",
        "response received",
        "successfully submitted",
        "successfully processed",
        "successfully saved",
        "submission successful",
        "data saved",
        "data stored",
        "record created",
        "data processed",
        "success message",
        "confirmation message",
    )

    if any(claim in claim_text for claim in unsupported_claims):
        raise ValueError(
            "Scenario claims form-processing behavior that "
            "is not established by crawl evidence."
        )


def find_duplicate_scenarios(
    scenarios: list[TestScenario],
) -> list[tuple[str, str]]:
    """Return pairs of scenarios with identical normalized test content."""

    def normalize(value: str) -> str:
        return " ".join(value.casefold().split())

    duplicates = []

    for index, first in enumerate(scenarios):
        for second in scenarios[index + 1:]:
            if normalize(first.source_url) != normalize(second.source_url):
                continue

            if first.test_type != second.test_type:
                continue

            first_content = (
                normalize(first.title),
                normalize(first.objective),
                tuple(normalize(step) for step in first.steps),
                normalize(first.expected_result),
            )

            second_content = (
                normalize(second.title),
                normalize(second.objective),
                tuple(normalize(step) for step in second.steps),
                normalize(second.expected_result),
            )

            if first_content == second_content:
                duplicates.append(
                    (first.scenario_id, second.scenario_id)
                )

    return duplicates

def validate_scenario_quality(
    scenario: TestScenario,
) -> list[dict]:
    """Return quality findings without modifying the scenario."""

    findings = []

    def add_finding(severity: str, field: str, message: str):
        findings.append(
            {
                "scenario_id": scenario.scenario_id,
                "severity": severity,
                "field": field,
                "message": message,
            }
        )

    required_fields = {
        "title": scenario.title,
        "objective": scenario.objective,
        "expected_result": scenario.expected_result,
    }

    for field, value in required_fields.items():
        if not value or not value.strip():
            add_finding(
                "High",
                field,
                f"{field.replace('_', ' ').capitalize()} is empty.",
            )

    for index, step in enumerate(scenario.steps, start=1):
        if not step or not step.strip():
            add_finding("High", "steps", f"Step {index} is empty.")

    for index, evidence in enumerate(scenario.evidence, start=1):
        if not evidence or not evidence.strip():
            add_finding(
                "High", "evidence", f"Evidence item {index} is empty."
            )

    vague_phrases = (
        "test functionality",
        "check functionality",
        "test the system",
        "check the system",
        "verify the system",
        "test everything",
        "check everything",
    )

    for field in ("title", "objective"):
        value = required_fields[field]

        if value and value.strip():
            normalized = " ".join(value.casefold().split())

            if normalized in vague_phrases:
                add_finding(
                    "Medium",
                    field,
                    f"{field.replace('_', ' ').capitalize()} "
                    "is too generic to identify the specific test.",
                )

    expected_result = scenario.expected_result

    vague_expected_results = (
        "everything works",
        "everything works as expected",
        "the system works",
        "the application works",
        "it works as expected",
    )

    if expected_result and expected_result.strip():
        normalized_expected = " ".join(
            expected_result.casefold().split()
        ).rstrip(" .!")

        if normalized_expected in vague_expected_results:
            add_finding(
                "High",
                "expected_result",
                "Expected result does not describe an observable outcome.",
            )

    return findings

class ScenarioDocument(BaseModel):
    scenarios: list[TestScenario]

def fallback_scenarios(page: dict) -> list[TestScenario]:
    """Generate page-specific scenarios using observed crawl evidence."""
    url = page.get("url", "")
    scenarios = []

    def add(
        title: str,
        objective: str,
        steps: list[str],
        expected: str,
        test_type: str,
        evidence: list[str],
    ) -> None:
        valid_evidence = [item for item in evidence if item.strip()]

        if not valid_evidence:
            valid_evidence = [f"Page URL: {url}"]

        scenarios.append(
            TestScenario(
                scenario_id=f"TEMP-{len(scenarios) + 1:03d}",
                title=title,
                objective=objective,
                source_url=url,
                preconditions=["The application page is accessible."],
                steps=steps,
                expected_result=expected,
                priority="Medium",
                test_type=test_type,
                evidence=valid_evidence,
            )
        )

    title = (page.get("title") or "").strip()
    headings = [
        str(value).strip()
        for value in page.get("headings", [])
        if str(value).strip()
    ]
    links = page.get("links", [])
    inputs = page.get("inputs", [])
    selects = page.get("selects", [])
    textareas = page.get("textareas", [])
    forms = page.get("forms", [])
    buttons = page.get("buttons", [])

    # 1. Verify observed page title and headings.
    if title or headings:
        expected_parts = []

        if title:
            expected_parts.append(f'document title "{title}"')

        if headings:
            expected_parts.append(
                "visible heading text: "
                + ", ".join(f'"{heading}"' for heading in headings)
            )

        add(
            f"Verify page content: {headings[0] if headings else title}",
            "Check that the page displays the title and headings observed by the crawler.",
            [
                f"Open {url}.",
                "Read the document title and inspect the visible page headings.",
                "Compare the displayed values with the recorded crawl evidence.",
            ],
            "Verify that "
            + " and ".join(expected_parts)
            + " match the observed crawl evidence.",
            "UI",
            [
                f"Observed title: {title}",
                f"Observed headings: {json.dumps(headings, ensure_ascii=False)}",
            ],
        )

    # 2. Verify observed navigation links.
    link_groups = {}

    for link in links:
        label = (link.get("text") or "").strip()
        href = (link.get("href") or "").strip()

        if label and href:
            link_groups.setdefault(label, set()).add(href)

    for label, hrefs in link_groups.items():
        observed_targets = sorted(hrefs)

        add(
            f"Verify navigation link: {label}",
            f"Verify that the observed link '{label}' has its recorded destination.",
            [
                f"Open {url}.",
                f"Locate the link labelled '{label}'.",
                "Check that the link is visible and inspect its destination.",
            ],
            (
                f'The link "{label}" is visible and its destination matches '
                f"one of the observed href values: {', '.join(observed_targets)}. "
                "This does not verify successful navigation."
            ),
            "Navigation",
            [
                f"Observed link text: {label}",
                f"Observed href values: {', '.join(observed_targets)}",
            ],
        )

    # 3. Verify observed form controls.
    controls = []

    for item in inputs:
        name = (
            item.get("name")
            or item.get("id")
            or item.get("placeholder")
            or "unnamed input"
        )
        controls.append(f"Input: {name}")

    for item in selects:
        name = item.get("name") or item.get("id") or "unnamed dropdown"
        controls.append(f"Dropdown: {name}")

    for item in textareas:
        name = (
            item.get("name")
            or item.get("id")
            or item.get("placeholder")
            or "unnamed text area"
        )
        controls.append(f"Text area: {name}")

    if controls or forms:
        add(
            f"Verify form controls on {url.rstrip('/').split('/')[-1] or 'home page'}",
            "Check whether the form controls discovered by the crawler are visible and identifiable.",
            [
                f"Open {url}.",
                "Locate each control listed in the evidence.",
                "Record whether each control is visible and can be focused or selected.",
            ],
            (
                "Each observed control is present and available for basic interaction. "
                "Record any missing, hidden, or unusable control. "
                "Business rules and required-field behavior are not inferred."
            ),
            "Form",
            controls
            + [f"Observed forms: {json.dumps(forms, ensure_ascii=False)}"],
        )

    # 4. Verify observed buttons.
    for button in buttons:
        label = (
            button.get("text")
            or button.get("aria_label")
            or button.get("name")
            or "unlabelled button"
        ).strip()

        add(
            f"Verify button is available: {label}",
            f"Check that the observed button '{label}' is present and available.",
            [
                f"Open {url}.",
                f"Locate the button '{label}'.",
                "Check its visibility and enabled state.",
            ],
            (
                f'The button "{label}" is visible and its enabled state can be determined. '
                "Any post-click behavior must be compared with an independently "
                "confirmed requirement."
            ),
            "UI",
            [f"Observed button: {json.dumps(button, ensure_ascii=False)}"],
        )

    # 5. Fallback for pages without other observable elements.
    if not scenarios:
        add(
            "Verify page loads",
            "Check whether the requested page loads and exposes observable content.",
            [
                f"Open {url}.",
                "Check the resulting URL, document title, and visible body content.",
            ],
            (
                "Record whether the page loads and whether a title or body content "
                "is present. Do not assume a successful business operation."
            ),
            "UI",
            [
                f"Observed title: {title}",
                f"Observed headings: {json.dumps(headings, ensure_ascii=False)}",
            ],
        )

    return scenarios


def build_scenario_prompt(
    page: dict,
    page_analysis: dict,
    requirements: list[dict],
) -> str:
    """Build a grounded scenario-generation prompt for one page."""

    context = {
        "page": {
            "url": page.get("url", ""),
            "title": page.get("title", ""),
            "headings": page.get("headings", []),
            "text": page.get("text", "")[:1500],
            "links": page.get("links", [])[:30],
            "inputs": page.get("inputs", []),
            "selects": page.get("selects", []),
            "textareas": page.get("textareas", []),
            "forms": page.get("forms", []),
            "buttons": page.get("buttons", []),
        },
        "analysis": page_analysis,
        "requirements": requirements,
    }

    return f"""
You are a senior software test analyst.
Generate concise, non-duplicative test scenarios for this page.

Rules:
- Use only the supplied crawl observations, analysis, and requirements.
- Cover meaningful navigation, visible UI, forms, and input controls.
- Do not claim backend behavior is proven by a crawl.
- Include positive and negative scenarios only where evidence supports them.
- Every scenario must have actionable steps and an observable expected result.
- Do not invent required fields, validation rules, or business rules.
- Every scenario must include its exact source URL and non-empty evidence.
- Every scenario source_url must equal the page URL supplied below.
- Use priority High, Medium, or Low.
- Use test_type UI, Navigation, Form, Validation, or Functional.
- Return a ScenarioDocument containing a scenarios list.
- Use temporary IDs; the program assigns final IDs.

Application evidence:
{json.dumps(context, ensure_ascii=False, indent=2)}
"""



def generate_page_scenarios(
    page: dict,
    page_analysis: dict,
    requirements: list[dict],
    llm=None,
) -> tuple[list[TestScenario], str]:
    """Generate scenarios with Gemini or use evidence-based fallback."""

    if llm is None:
        return fallback_scenarios(page), "fallback"

    try:
        prompt = build_scenario_prompt(
            page,
            page_analysis,
            requirements,
        )

        generated = llm.with_structured_output(
            ScenarioDocument
        ).invoke(prompt)

        if isinstance(generated, dict):
            generated = ScenarioDocument.model_validate(generated)
        elif not isinstance(generated, ScenarioDocument):
            generated = ScenarioDocument.model_validate(generated)

        if not generated.scenarios:
            raise ValueError("Gemini returned an empty scenario list.")

        page_url = page.get("url", "")

        for scenario in generated.scenarios:
            if scenario.source_url != page_url:
                raise ValueError(
                    "Scenario source URL does not match page URL."
                )

            validate_scenario_grounding(scenario, page)

        return generated.scenarios, "gemini"

    except Exception as exc:
        print(
            f"  Scenario generation failed ({type(exc).__name__}); "
            "using evidence-based fallback."
        )
        return fallback_scenarios(page), "fallback"



def main():
    load_dotenv(ROOT_DIR / ".env")

    for path in (CRAWL_FILE, ANALYSIS_FILE, REQUIREMENTS_FILE):
        if not path.exists():
            raise FileNotFoundError(f"Required file not found: {path}")

    with CRAWL_FILE.open(encoding="utf-8") as file:
        crawl = json.load(file)

    with ANALYSIS_FILE.open(encoding="utf-8") as file:
        analysis = json.load(file)

    with REQUIREMENTS_FILE.open(encoding="utf-8") as file:
        requirements_doc = json.load(file)

    analysis_by_url = {
        page["url"]: page
        for page in analysis.get("pages", [])
    }

    requirements_by_url = {}

    for requirement in requirements_doc.get("requirements", []):
        requirements_by_url.setdefault(
            requirement["source_url"], []
        ).append(requirement)

    llm = None

    if os.getenv("GEMINI_API_KEY"):
        llm = ChatGoogleGenerativeAI(
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            google_api_key=os.getenv("GEMINI_API_KEY"),
            timeout=30,
            max_retries=0,
        )

    all_scenarios = []
    gemini_pages = 0
    fallback_pages = 0

    for page in crawl.get("pages", []):
        url = page.get("url", "")
        print(f"Generating scenarios for {url}")

        page_scenarios, source = generate_page_scenarios(
            page=page,
            page_analysis=analysis_by_url.get(url, {}),
            requirements=requirements_by_url.get(url, []),
            llm=llm,
        )

        # Count each page exactly once using the helper's returned source.
        if source == "gemini":
            gemini_pages += 1
            print("  Source: Gemini + LangChain")
        else:
            fallback_pages += 1
            print("  Source: evidence-based fallback")

        # Assign globally sequential scenario IDs.
        for scenario in page_scenarios:
            scenario.scenario_id = f"TS-{len(all_scenarios) + 1:03d}"
            all_scenarios.append(scenario)

    # Validate scenario quality without modifying or removing scenarios.
    quality_findings = []

    for scenario in all_scenarios:
        quality_findings.extend(
            validate_scenario_quality(scenario)
        )

    quality_summary = {
        "total_findings": len(quality_findings),
        "high": sum(
            finding["severity"] == "High"
            for finding in quality_findings
        ),
        "medium": sum(
            finding["severity"] == "Medium"
            for finding in quality_findings
        ),
    }

    print("\nScenario quality findings:")
    print(f"  Total: {quality_summary['total_findings']}")
    print(f"  High: {quality_summary['high']}")
    print(f"  Medium: {quality_summary['medium']}")

    # Detect duplicate scenarios without removing any scenarios.
    duplicate_pairs = find_duplicate_scenarios(all_scenarios)

    print(f"\nDuplicate scenario pairs: {len(duplicate_pairs)}")

    for first_id, second_id in duplicate_pairs:
        print(f"  {first_id} <-> {second_id}")

    result = {
        "application_url": crawl.get("start_url", ""),
        "total_pages": len(crawl.get("pages", [])),
        "total_scenarios": len(all_scenarios),
        "duplicate_scenario_count": len(duplicate_pairs),
        "duplicate_scenarios": [
            {
                "first_scenario_id": first_id,
                "second_scenario_id": second_id,
            }
            for first_id, second_id in duplicate_pairs
        ],
        "scenario_quality_summary": quality_summary,
        "scenario_quality_findings": quality_findings,
        "pages_with_gemini_generation": gemini_pages,
        "pages_using_fallback": fallback_pages,
        "scenarios": [
            scenario.model_dump()
            for scenario in all_scenarios
        ],
    }

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)

    print(f"\nSaved: {OUTPUT_FILE}")
    print(f"Total scenarios: {len(all_scenarios)}")
    print(f"Gemini pages: {gemini_pages}")
    print(f"Fallback pages: {fallback_pages}")


if __name__ == "__main__":
    main()
