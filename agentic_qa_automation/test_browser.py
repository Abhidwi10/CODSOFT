
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    page.goto("https://demoqa.com/text-box")

    print("Website opened:", page.title())

    page.get_by_placeholder("Full Name").fill("Test User")
    page.get_by_placeholder("name@example.com").fill("test@example.com")
    page.get_by_placeholder("Current Address").fill("Delhi, India")

    page.get_by_role("button", name="Submit").click()

    print("Form submitted!")
    print("Result visible:", page.locator("#output").is_visible())

    input("Browser open hai. Band karne ke liye Enter dabao...")
    browser.close()
