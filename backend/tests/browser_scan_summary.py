"""Test the built UI with controlled scan responses, without accessing patient data.
From backend, run uv run --with playwright python tests/browser_scan_summary.py.
"""
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


class Frontend(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(Path(__file__).resolve().parents[2] / "frontend/dist"), **kwargs)

    def do_GET(self):
        if self.path.startswith("/dashboard/"):
            self.path = "/index.html"
        super().do_GET()


def check(browser, origin):
    page = browser.new_page()
    page.set_default_timeout(12000)
    page.add_init_script("localStorage.setItem('hepatocare_access_token','test')")
    replies = {
        "auth/me": {"id": "test", "email": "test@example.org"},
        "membership": {"user_id": "test", "email": "test@example.org", "active": True},
        "uploads/models": {},
    }
    page.route("**/api/v1/**", lambda route: route.fulfill(json=replies[route.request.url.split("/api/v1/")[1]]))
    complete = "ANALYSIS_COMPLETED"
    negative = "No liver lesion detected"
    cases = [
        (complete, "CT", {"suspected_lesion_regions_count": 0}, negative),
        (complete, "CT", {"suspected_lesion_regions_count": 2}, "Possible liver lesion detected"),
        (complete, "CT", {"lesion_score": 0.2, "decision_threshold": 0.5}, negative),
        (complete, "CT", {"lesion_score": 0.5, "decision_threshold": 0.5}, "Possible liver lesion detected"),
        (complete, "MR", {}, "Liver anatomy mapped"),
        ("INCONCLUSIVE", "CT", {"suspected_lesion_regions_count": 0}, "Inconclusive scan"),
        ("NOT_ANALYZED", "CT", {}, "Scan not analyzed"),
    ]
    for status, modality, findings, expected in cases:
        page.goto(origin + "/dashboard/screening/new")
        replies["uploads/analyze-async"] = {"status": "completed", "result": {
            "analysis_status": status, "imaging_modality": modality, "findings": findings,
            "uploaded_filename": "demo.nii", "warnings": [], "explanation": "Test explanation",
        }}
        page.locator("#screening-upload").set_input_files(
            {"name": "demo.nii", "mimeType": "application/octet-stream", "buffer": b"fixture"}
        )
        page.get_by_role("heading", name=expected, exact=True).wait_for()
        assert (negative in page.locator("main").inner_text()) == (expected == negative)
        assert ("false positive" in page.locator("main").inner_text()) == expected.startswith("Possible")
        print(status, modality, expected)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Frontend) as server, sync_playwright() as p:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = p.chromium.launch(channel="chrome")
        try:
            check(browser, f"http://127.0.0.1:{server.server_port}")
        finally:
            browser.close()
            server.shutdown()
