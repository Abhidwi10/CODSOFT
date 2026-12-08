
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from docx import Document
from openpyxl.styles import Alignment, Font, PatternFill
from pypdf import PdfReader
import google.generativeai as genai
from playwright.sync_api import sync_playwright


# --------------------------------------------------
# Configuration
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT_ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(PROJECT_ROOT / ".env")

st.set_page_config(
    page_title="Agentic AI QA Automation Platform",
    page_icon="🧪",
    layout="wide",
)

COLUMNS = [
    "Test Case ID",
    "Requirement ID",
    "Test Scenario",
    "Test Type",
    "Preconditions",
    "Test Steps",
    "Test Data",
    "Expected Result",
    "Priority",
    "Automation Status",
]


# --------------------------------------------------
# SRS extraction: PDF, DOCX, TXT
# --------------------------------------------------

def extract_srs(uploaded_file):
    file_name = uploaded_file.name.lower()
    file_bytes = uploaded_file.getvalue()

    if file_name.endswith(".txt"):
        text = file_bytes.decode("utf-8-sig")

    elif file_name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(file_bytes))
        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

    elif file_name.endswith(".docx"):
        document = Document(io.BytesIO(file_bytes))
        paragraphs = [
            paragraph.text
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]

        table_text = []
        for table in document.tables:
            for row in table.rows:
                table_text.append(
                    " | ".join(cell.text for cell in row.cells)
                )

        text = "\n".join(paragraphs + table_text)

    else:
        raise ValueError("Unsupported file. Upload PDF, DOCX or TXT.")

    text = text.strip()

    if not text:
        raise ValueError(
            "No readable text was extracted. "
            "Scanned PDFs may need OCR before processing."
        )

    return text


# --------------------------------------------------
# Gemini test-case generation
# --------------------------------------------------

def get_gemini_model():
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing. Add it to the project-root .env file."
        )

    genai.configure(api_key=api_key)

    # Keep the model consistent with the working requirement agent.
    return genai.GenerativeModel("gemini-3.8-flash")


def generate_test_cases(requirements):
    model = get_gemini_model()

    prompt = f"""
You are a senior QA engineer.

Analyze the supplied Software Requirements Specification (SRS).
Generate comprehensive, traceable software test cases.

Return ONLY a valid JSON array, without Markdown fences.

Each item must contain these fields:
requirement_id, test_scenario, test_type, preconditions,
test_steps, test_data, expected_result, priority,
automation_status.

Rules:
- Include positive, negative, boundary and validation scenarios
  wherever supported by the requirements.
- Use requirement IDs when explicitly present. If absent, assign
  identifiers such as REQ-001 and clearly treat them as generated IDs.
- test_type should describe the type of test.
- test_steps may be a JSON array of strings.
- priority must be High, Medium or Low.
- automation_status must be "Candidate" or "Manual Review".
- Mark a case Candidate only if its behaviour can plausibly be
  tested through a browser. Do not claim it has been automated.
- Do not invent application behaviour or unsupported requirements.
- State assumptions in the relevant test scenario or preconditions.
- Each test case must have a distinct scenario.

Required JSON keys:
requirement_id, test_scenario, test_type, preconditions,
test_steps, test_data, expected_result, priority, automation_status.

SRS:
{requirements}
"""

    response = model.generate_content(prompt)

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    result = response.text.strip()

    # Handle optional Markdown fences from the model.
    if result.startswith("```"):
        result = result.split("\n", 1)[1]
        result = result.rsplit("```", 1)[0].strip()

    # Extract JSON if the response contains extra surrounding text.
    start = result.find("[")
    end = result.rfind("]")

    if start < 0 or end < start:
        raise ValueError("Gemini did not return a valid JSON array.")

    cases = json.loads(result[start:end + 1])

    if not isinstance(cases, list) or not cases:
        raise ValueError("No test cases were generated.")

    normalised = []

    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            continue

        steps = case.get("test_steps", "")
        if isinstance(steps, list):
            steps = "\n".join(
                f"{step_number}. {step}"
                for step_number, step in enumerate(steps, start=1)
            )

        normalised.append({
            "Test Case ID": f"TC_{index:03d}",
            "Requirement ID": str(case.get("requirement_id", "")),
            "Test Scenario": str(case.get("test_scenario", "")),
            "Test Type": str(case.get("test_type", "")),
            "Preconditions": str(case.get("preconditions", "")),
            "Test Steps": str(steps),
            "Test Data": str(case.get("test_data", "")),
            "Expected Result": str(case.get("expected_result", "")),
            "Priority": str(case.get("priority", "Medium")),
            "Automation Status": str(
                case.get("automation_status", "Manual Review")
            ),
        })

    if not normalised:
        raise ValueError("No usable test cases were returned.")

    return normalised


# --------------------------------------------------
# Excel export
# --------------------------------------------------

def make_excel(test_cases):
    dataframe = pd.DataFrame(test_cases, columns=COLUMNS)

    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        dataframe.to_excel(
            writer,
            index=False,
            sheet_name="Test Cases",
        )

        sheet = writer.sheets["Test Cases"]
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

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

        widths = [16, 18, 36, 20, 32, 42, 28, 42, 14, 22]

        for column_index, width in enumerate(widths, start=1):
            sheet.column_dimensions[
                sheet.cell(row=1, column=column_index).column_letter
            ].width = width

        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True,
                )

    output.seek(0)
    return output.getvalue()


# --------------------------------------------------
# Initial Playwright smoke test
# --------------------------------------------------

def validate_target_url(url):
    parsed = urlparse(url.strip())

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Enter a valid http:// or https:// target URL.")

    if parsed.username or parsed.password:
        raise ValueError("Do not put credentials in the target URL.")

    # Avoid common cloud metadata and loopback destinations.
    hostname = parsed.hostname.lower()

    if hostname in ("localhost", "127.0.0.1", "::1"):
        raise ValueError(
            "Loopback targets are disabled in this first version. "
            "Use the local runner setup for local applications."
        )

    return url.strip()


def run_smoke_test(url):
    """
    Initial smoke test only:
    opens the target page and records whether navigation succeeded.
    It does not execute every AI-generated test case.
    """
    url = validate_target_url(url)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        try:
            page = browser.new_page()
            response = page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=45000,
            )

            status_code = response.status if response else None

            if status_code is not None and status_code >= 400:
                return {
                    "Status": "FAIL",
                    "Details": f"Page returned HTTP status {status_code}.",
                    "URL": url,
                    "Time": datetime.now().isoformat(timespec="seconds"),
                }

            return {
                "Status": "PASS",
                "Details": (
                    f"Page navigation succeeded. HTTP status: "
                    f"{status_code if status_code is not None else 'not available'}."
                ),
                "URL": url,
                "Time": datetime.now().isoformat(timespec="seconds"),
            }

        finally:
            browser.close()


# --------------------------------------------------
# Streamlit interface
# --------------------------------------------------

st.title("🧪 Agentic AI QA Automation Platform")
st.caption(
    "Upload requirements, generate traceable test cases, "
    "export Excel, and explicitly trigger a browser smoke test."
)

st.info(
    "First version: AI test-case generation is available. "
    "Browser execution currently performs a page-load smoke test; "
    "it does not yet execute all generated scenarios."
)

tab_generate, tab_automation = st.tabs([
    "📄 SRS & Test Case Generation",
    "▶️ Run Automation",
])


with tab_generate:
    st.subheader("1. Upload your SRS")

    uploaded_file = st.file_uploader(
        "Choose a requirements document",
        type=["pdf", "docx", "txt"],
        help="Scanned PDFs without a text layer may require OCR.",
    )

    if uploaded_file:
        st.write(f"**Selected file:** {uploaded_file.name}")

        if st.button(
            "Generate Test Cases",
            type="primary",
            key="generate_cases",
        ):
            try:
                with st.spinner("Reading and analysing requirements..."):
                    srs_text = extract_srs(uploaded_file)

                if len(srs_text) > 100_000:
                    st.warning(
                        "The extracted SRS is large. "
                        "Only the first 100,000 characters will be sent "
                        "to the model in this first version."
                    )
                    srs_text = srs_text[:100_000]

                with st.spinner("Gemini is generating test cases..."):
                    cases = generate_test_cases(srs_text)

                st.session_state["test_cases"] = cases
                st.session_state["source_srs_name"] = uploaded_file.name
                st.session_state.pop("execution_result", None)

                st.success(f"Generated {len(cases)} test cases.")

            except Exception as error:
                st.error(f"Could not generate test cases: {error}")

    cases = st.session_state.get("test_cases", [])

    if cases:
        st.subheader("2. Review generated test cases")

        edited = st.data_editor(
            pd.DataFrame(cases, columns=COLUMNS),
            use_container_width=True,
            hide_index=True,
            num_rows="dynamic",
            key="test_case_editor",
        )

        if st.button("Save table edits"):
            st.session_state["test_cases"] = edited.fillna("").to_dict(
                orient="records"
            )
            st.success("Table edits saved in this session.")

        current_cases = st.session_state.get("test_cases", cases)

        st.download_button(
            "⬇️ Download Test Cases as Excel",
            data=make_excel(current_cases),
            file_name="ai_generated_test_cases.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            type="primary",
        )


with tab_automation:
    st.subheader("Run a browser smoke test")
    st.warning(
        "Only test applications you are authorised to access. "
        "This action opens the target URL in a Playwright browser."
    )

    target_mode = st.radio(
        "Where is the application running?",
        ["Public test website", "Internal office application"],
        help=(
            "The internal mode is a reminder to run this app on the "
            "authorised company laptop/network. A cloud-hosted app "
            "cannot automatically access your office network."
        ),
    )

    target_url = st.text_input(
        "Target application URL",
        placeholder="https://example.com",
    )

    if target_mode == "Internal office application":
        st.info(
            "Run this Streamlit app locally on your approved company "
            "laptop and network for internal applications. Do not expose "
            "internal URLs, credentials or application data to a public "
            "host. A separately secured local-runner connection is still "
            "needed for a hosted dashboard."
        )

    confirm_run = st.checkbox(
        "I am authorised to test this target and understand this is "
        "only a page-load smoke test."
    )

    if st.button(
        "▶️ Run Automation",
        type="primary",
        key="run_automation",
    ):
        if not confirm_run:
            st.error("Confirm authorisation before running the test.")

        elif not target_url.strip():
            st.error("Enter a target URL first.")

        else:
            try:
                with st.spinner("Playwright is opening the target page..."):
                    result = run_smoke_test(target_url)

                st.session_state["execution_result"] = result

                if result["Status"] == "PASS":
                    st.success("Smoke test PASS")
                else:
                    st.error("Smoke test FAIL")

            except Exception as error:
                result = {
                    "Status": "FAIL",
                    "Details": str(error),
                    "URL": target_url,
                    "Time": datetime.now().isoformat(timespec="seconds"),
                }
                st.session_state["execution_result"] = result
                st.error(f"Automation failed: {error}")

    result = st.session_state.get("execution_result")

    if result:
        st.subheader("Execution result")
        st.json(result)

        report_df = pd.DataFrame([result])

        st.download_button(
            "⬇️ Download Execution Report",
            data=report_df.to_csv(index=False).encode("utf-8"),
            file_name="execution_report.csv",
            mime="text/csv",
        )

st.divider()
st.caption(
    "AI-generated test cases require review. A smoke-test PASS "
    "does not mean the application's business requirements passed."
)
