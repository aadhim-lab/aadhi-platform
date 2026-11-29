"""Controlled fixture only; not an arbitrary website or generated-code runner."""
from playwright.sync_api import sync_playwright, expect

def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            first=browser.new_context(accept_downloads=False,service_workers="block")
            first.route("**/*",lambda route:route.abort())
            page=first.new_page()
            page.set_content("<title>AADHI offline</title><button onclick='this.textContent=\"Done\"'>Run</button>")
            expect(page).to_have_title("AADHI offline")
            page.get_by_role("button",name="Run").click()
            expect(page.get_by_role("button")).to_have_text("Done")
            page.goto("data:text/html,<title>Session A</title>")
            second=browser.new_context(accept_downloads=False,service_workers="block")
            second.route("**/*",lambda route:route.abort())
            other=second.new_page()
            assert other.url=="about:blank"
            assert not second.cookies()
            try:
                page.goto("https://example.com",timeout=5000)
            except Exception:
                pass
            else:
                raise AssertionError("External navigation unexpectedly succeeded")
            second.close()
            first.close()
            print("Offline Chromium interaction, separate contexts and blocked navigation passed")
        finally:
            browser.close()

if __name__=="__main__":
    main()
