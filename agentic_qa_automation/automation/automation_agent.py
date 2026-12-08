
from pathlib import Path
from datetime import datetime

from playwright.sync_api import sync_playwright
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = PROJECT_ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

APP_URL = "https://demoqa.com/text-box"


def run_browser_test():
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            print("Opening DemoQA website...")

            page.goto(
                APP_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            page.get_by_placeholder("Full Name").fill("Test Employee")
            page.get_by_placeholder("name@example.com").fill(
                "employee@example.com"
            )
            page.get_by_placeholder("Current Address").fill("Delhi, India")
            page.locator("#permanentAddress").fill("Delhi, India")

            page.locator("#submit").click()

            output = page.locator("#output")
            output.wait_for(state="visible", timeout=15000)

            actual_name = output.locator("#name").inner_text()

            if "Test Employee" in actual_name:
                status = "PASS"
                details = "Submitted name appeared in output."
            else:
                status = "FAIL"
                details = "Submitted name did not match."

            results.append({
                "test_id": "TC_001",
                "scenario": "Submit valid text-box details",
                "status": status,
                "details": details,
            })

        except Exception as exc:
            results.append({
                "test_id": "TC_001",
                "scenario": "Submit valid text-box details",
                "status": "FAIL",
                "details": str(exc),
            })

        finally:
            browser.close()

    # Save text report
    text_file = REPORTS_DIR / "execution_report.txt"

    lines = [
        "PLAYWRIGHT EXECUTION REPORT",
        "=" * 50,
    ]

    for result in results:
        lines.extend([
            f"Test Case ID: {result['test_id']}",
            f"Scenario: {result['scenario']}",
            f"Status: {result['status']}",
            f"Details: {result['details']}",
            "-" * 50,
        ])

    text_file.write_text("\n".join(lines), encoding="utf-8")

    # Save Excel report
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Execution Results"

    sheet.append([
        "Test Case ID",
        "Test Scenario",
        "Execution Status",
        "Actual Result / Error Details",
        "Execution Time",
    ])

    execution_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for result in results:
        sheet.append([
            result["test_id"],
            result["scenario"],
            result["status"],
            result["details"],
            execution_time,
        ])

    # Format headers
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="1F4E78",
        )
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

    # Format PASS/FAIL status cells
    for row in sheet.iter_rows(min_row=2):
        status_cell = row[2]

        if status_cell.value == "PASS":
            status_cell.fill = PatternFill(
                fill_type="solid",
                fgColor="C6EFCE",
            )
            status_cell.font = Font(color="006100", bold=True)
        else:
            status_cell.fill = PatternFill(
                fill_type="solid",
                fgColor="FFC7CE",
            )
            status_cell.font = Font(color="9C0006", bold=True)

        for cell in row:
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=True,
            )

    column_widths = {
        "A": 16,
        "B": 35,
        "C": 20,
        "D": 55,
        "E": 23,
    }

    for column, width in column_widths.items():
        sheet.column_dimensions[column].width = width

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    excel_file = REPORTS_DIR / "execution_report.xlsx"
    workbook.save(excel_file)

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = len(results) - passed

    print("\nEXECUTION SUMMARY")
    print("=" * 40)
    print(f"Total tests: {len(results)}")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"\nText report: {text_file}")
    print(f"Excel report: {excel_file}")


if __name__ == "__main__":
    run_browser_test()
