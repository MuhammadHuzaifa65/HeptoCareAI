"""Run from backend with uv run --with playwright python tests/browser_membership.py and Chrome installed."""
import json
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

base = 'http://127.0.0.1:18783'
password = secrets.token_urlsafe(24)
setup = """
import sys, uvicorn
from pathlib import Path
from app.core import db
db.DB_PATH = Path(sys.argv[1]) / 'test.db'
db.init_db()
from manage_admin import configure
configure("test_admin",input())
from PIL import Image
Image.new('RGB',(300,200),'teal').save(db.DB_PATH.with_suffix('.png'))
uvicorn.run('app.main:app',host="127.0.0.1",port=18783,log_level="warning")
"""


def exercise(browser, directory):
    member = browser.new_page(viewport={"width":390,"height":844})
    admin = browser.new_page()
    for page in (member,admin):
        page.set_default_timeout(12000)
        page.on("dialog", lambda dialog: dialog.accept())
        page.on("pageerror", lambda err: print(str(err)))
    member.goto(base)
    member.get_by_text("Start screening").click()
    member.wait_for_url("**/auth?next=*")
    assert "demo" not in member.locator("body").inner_text().lower()
    admin.goto(base+"/admin")
    admin.locator("[name=username]").fill("test_admin")
    admin.locator("[name=password]").fill(password)
    admin.get_by_text("Sign in",exact=True).click()
    admin.locator("[name=amount]").fill("50")
    admin.locator("[name=currency]").fill("PKR")
    admin.locator("textarea").fill("Test transfer")
    with admin.expect_response("**/admin/plan") as resp:
        admin.get_by_text("Publish monthly plan").click()
    assert resp.value.ok
    member.goto(base+"/auth?signup&next=%2Fdashboard%2Fscreening%2Fnew")
    for i,value in enumerate(["Sample User","sampleuser","sample@example.org","1991-01-01","Abcdef1!","Abcdef1!"]):
        member.locator("form input").nth(i).fill(value)
    for title in ("Terms of Service", "Privacy Policy"):
        member.get_by_role("button", name=title).click()
        member.get_by_role("dialog", name=title).get_by_text("Close").click()
    member.get_by_text("Create Account",exact=True).click()
    member.get_by_text("Please accept the Terms",exact=False).wait_for()
    member.locator("input[type=checkbox]").check()
    member.get_by_text("Create Account",exact=True).click()
    member.wait_for_url("**/dashboard")
    for feature in ("New screening", "What-if simulator"):
        member.get_by_role("button", name=feature, exact=True).click()
        member.wait_for_url("**/dashboard/payments")
        member.get_by_role("button", name="Open menu").click()
        member.get_by_role("link", name="Dashboard", exact=True).click()
        member.get_by_role("heading", name="Welcome back").wait_for()
    member.goto(base)
    member.get_by_text("Start screening").click()
    member.wait_for_url("**/dashboard/payments")
    member.locator("[name=reference]").fill("test_transfer")
    member.locator("input[type=file]").set_input_files(str(Path(directory)/"test.png"))
    member.get_by_text("Submit for review").click()
    member.get_by_text("Your receipt is awaiting",exact=False).wait_for()
    member.goto(base+"/dashboard/whatif")
    member.wait_for_url("**/dashboard/payments")
    admin.get_by_text("Refresh",exact=True).click()
    admin.locator("summary").filter(has_text="pending").click()
    admin.get_by_text("View receipt").click()
    admin.get_by_alt_text("Payment receipt").wait_for()
    admin.get_by_text("Approve",exact=True).click()
    admin.locator("summary").filter(has_text="approved").wait_for()
    token = member.evaluate("localStorage.getItem('hepatocare_access_token')")
    headers = {"Authorization": "Bearer " + token}
    saved = member.request.post(base + "/api/v1/screening/predict", headers=headers, data={
        "age": 42, "gender": "Female", "bmi": 23, "smoking": "Never",
        "genetic_risk": "Low", "physical_activity": 4.5, "alcohol_consumption": 0.5,
        "diabetes": False, "hypertension": False, "liver_function_test": 19.5,
    })
    assert saved.ok and saved.json()["record_id"]
    member.goto(base+"/dashboard/whatif")
    member.get_by_role("heading", name="What-If Simulator").wait_for()
    smoking = member.locator("select:has(option[value=Current])")
    smoking.select_option("Current")
    with member.expect_response("**/api/v1/whatif/") as scenario:
        member.get_by_role("button", name="Run Scenario").click()
    assert scenario.value.ok and "smoking" in scenario.value.json()["changed_fields"]
    member.get_by_text("Scenario Result", exact=True).wait_for()
    records = member.request.get(base + "/api/v1/screening/history", headers=headers).json()
    assert len(records) == 1 and records[0]["inputs"]["smoking"] == "Never"
    smoking.select_option("Former")
    member.get_by_text("Scenario Result", exact=True).wait_for(state="hidden")

    member.goto(base + "/dashboard/settings")
    export = member.get_by_role("button", name="Export Data")
    history = "**/api/v1/screening/history?*"
    member.route(history, lambda route: route.fulfill(json=records * 50 if "page=1&" in route.request.url else records))
    with member.expect_download() as download:
        export.click()
    assert len(json.loads(download.value.path().read_text(encoding="utf8"))["screenings"]) == 51
    member.unroute(history)
    member.route(history, lambda route: route.fulfill(status=500))
    export.click()
    member.get_by_text("Failed to export data", exact=True).wait_for()
    member.unroute(history)
    member.goto(base+"/dashboard/screening/new")
    member.get_by_role("heading",name="Upload a scan").first.wait_for()
    other = browser.new_page()
    other.goto(base+"/auth?signup")
    for i,value in enumerate(["Sample User","SAMPLEUSER","other@example.org","1991-01-01","SamplePass123","SamplePass123"]):
        other.locator("form input").nth(i).fill(value)
    other.locator("input[type=checkbox]").check()
    submit = other.get_by_text("Create Account",exact=True)
    submit.click()
    other.get_by_text("Include a special character",exact=False).wait_for()
    for i in (4,5):
        other.locator("form input").nth(i).fill("SamplePass123!")
    with other.expect_response("**/auth/register") as resp:
        submit.click()
    assert resp.value.status == 409
    other.locator("form input").nth(1).fill("sampleuser2")
    submit.click()
    other.wait_for_url("**/dashboard")
    other.get_by_role("heading", name="Welcome back").wait_for()
    other.goto(base+"/dashboard/screening/new")
    other.wait_for_url("**/dashboard/payments")
    other.get_by_text("@sampleuser2",exact=True).wait_for()
    admin.get_by_text("Block user",exact=True).first.click()
    admin.get_by_text("Unblock user",exact=True).first.wait_for()
    member.reload()
    member.wait_for_url("**/auth?next=*")
    print("Browser membership flow passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        proc = subprocess.Popen([r"..\.venv-v8\Scripts\python.exe","-c",setup,directory],stdin=subprocess.PIPE,text=True)
        try:
            proc.stdin.write(password+"\n")
            proc.stdin.close()
            for _ in range(90):
                assert proc.poll() is None
                try:
                    urlopen(base+"/health",timeout=2).close()
                    break
                except OSError:
                    time.sleep(1)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome")
                exercise(browser,directory)
                browser.close()
        finally:
            proc.terminate()
            proc.wait()
