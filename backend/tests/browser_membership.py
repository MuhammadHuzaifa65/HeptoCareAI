"""Run from backend with uv run --with playwright python tests/browser_membership.py and Chrome installed."""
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
    member.goto(base+"/auth?signup")
    for i,value in enumerate(["Sample User","sampleuser","sample@example.org","1991-01-01","SamplePass123","SamplePass123"]):
        member.locator("form input").nth(i).fill(value)
    member.locator("input[type=checkbox]").check()
    member.get_by_text("Create Account",exact=True).click()
    member.wait_for_url("**/dashboard")
    member.goto(base)
    member.get_by_text("Start screening").click()
    member.wait_for_url("**/dashboard/payments")
    member.locator("[name=reference]").fill("test_transfer")
    member.locator("input[type=file]").set_input_files(str(Path(directory)/"test.png"))
    member.get_by_text("Submit for review").click()
    member.get_by_text("Your receipt is awaiting",exact=False).wait_for()
    admin.get_by_text("Refresh",exact=True).click()
    admin.locator("summary").filter(has_text="pending").click()
    admin.get_by_text("View receipt").click()
    admin.locator("img").wait_for()
    admin.get_by_text("Approve",exact=True).click()
    admin.locator("summary").filter(has_text="approved").wait_for()
    member.goto(base+"/dashboard/screening/new")
    member.get_by_role("heading",name="Upload a scan").first.wait_for()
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
