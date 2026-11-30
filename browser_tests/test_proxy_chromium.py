"""No external connection is made: authenticated CONNECT is denied by fixture."""
import threading
import unittest
from playwright.sync_api import sync_playwright, Error
from services.core.browser_proxy_service import ProxyServer

class ChromiumProxyTests(unittest.TestCase):
    def test_chromium_authenticates_to_proxy(self):
        token="fixture_token_"+"x"*32
        authenticated=threading.Event()
        def deny(sock,authority):
            if authority=="aadhi-fixture.invalid:443":
                authenticated.set()
            sock.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        with ProxyServer(0,token,deny) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as p:
                    browser=p.chromium.launch(proxy={"server":f"http://127.0.0.1:{server.server_address[1]}","username":"aadhi","password":token},args=["--disable-background-networking","--disable-quic"])
                    try:
                        page=browser.new_page()
                        with self.assertRaises(Error):
                            page.goto("https://aadhi-fixture.invalid/",timeout=10000)
                        self.assertTrue(authenticated.wait(2),"Chromium did not authenticate to the proxy")
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(2)
