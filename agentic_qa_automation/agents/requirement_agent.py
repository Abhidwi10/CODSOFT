
import os
import json
from pathlib import Path

from dotenv import load_dotenv
import google.generativeai as genai
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY missing in project root .env file.")

genai.configure(api_key=api_key)


def read_requirement(file_path):
    path = Path(file_path)

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    if not path.exists():
        raise FileNotFoundError(f"Requirement file not found: {path}")

    content = path.read_text(encoding="utf-8").strip()

    if not content:
        raise ValueError("Requirement document is empty.")

    return content


def generate_test_cases(requirement_text):
    model = genai.GenerativeModel("gemini-3.8-flash")

    prompt = f"""
You are an experienced QA test engineer.

Analyze these software requirements and generate test cases.
Return ONLY a valid JSON array. Do not use Markdown code fences.

Each array item must contain these keys:
test_case_id, test_scenario, preconditions, test_steps,
test_data, expected_result, priority.

Include positive, negative, and validation scenarios.
Do not invent unsupported application behavior.
Mention assumptions where needed.

Requirements:
{requirement_text}
"""

    response = model.generate_content(prompt)

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    result = response.text.strip()

    # Remove Markdown fences if Gemini adds them.
    if result.startswith("```"):
        result = result.split("\n", 1)[1]
        result = result.rsplit("```", 1)[0].strip()

    test_cases = json.loads(result)

    if not isinstance(test_cases, list) or not test_cases:
        raise ValueError("Gemini did not return a non-empty JSON array.")

    return test_cases


def save_text_report(test_cases, output_file):
    lines = []

    for case in test_cases:
        lines.append(f"Test Case ID: {case.get('test_case_id', '')}")
        lines.append(f"Scenario: {case.get('test_scenario', '')}")
        lines.append(f"Preconditions: {case.get('preconditions', '')}")
        lines.append(f"Test Steps: {case.get('test_steps', '')}")
        lines.append(f"Test Data: {case.get('test_data', '')}")
        lines.append(f"Expected Result: {case.get('expected_result', '')}")
        lines.append(f"Priority: {case.get('priority', '')}")
        lines.append("-" * 60)

    output_file.write_text("\n".join(lines), encoding="utf-8")


def save_excel_report(test_cases, output_file):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "AI Test Cases"

    headers = [
        "Test Case ID",
        "Test Scenario",
        "Preconditions",
        "Test Steps",
        "Test Data",
        "Expected Result",
        "Priority",
    ]

    sheet.append(headers)

    for case in test_cases:
        steps = case.get("test_steps", "")
        if isinstance(steps, list):
            steps = "\n".join(str(step) for step in steps)

        sheet.append([
            case.get("test_case_id", ""),
            case.get("test_scenario", ""),
            case.get("preconditions", ""),
            steps,
            case.get("test_data", ""),
            case.get("expected_result", ""),
            case.get("priority", ""),
        ])

    # Format the header row.
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="1F4E78"
        )
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )

    # Make the report readable.
    column_widths = {
        "A": 16,
        "B": 32,
        "C": 28,
        "D": 42,
        "E": 28,
        "F": 38,
        "G": 14,
    }

    for column, width in column_widths.items():
        sheet.column_dimensions[column].width = width

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=True
            )

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    workbook.save(output_file)


def main():
    requirement_file = (
        PROJECT_ROOT / "data" / "requirements_sample.txt"
    )

    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    print("Loading requirements...")
    requirement = read_requirement(requirement_file)

    print("Requirements loaded successfully.")
    print("Generating test cases with Gemini AI...")

    test_cases = generate_test_cases(requirement)

    text_file = reports_dir / "generated_test_cases.txt"
    excel_file = reports_dir / "generated_test_cases.xlsx"

    save_text_report(test_cases, text_file)
    save_excel_report(test_cases, excel_file)

    print(f"\nGenerated {len(test_cases)} test cases.")
    print(f"Text report:  {text_file}")
    print(f"Excel report: {excel_file}")
    print("\nTest case generation completed successfully!")


if __name__ == "__main__":
    main()
