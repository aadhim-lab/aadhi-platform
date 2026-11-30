"""Controlled TLS fixture: no public destination or production trust changes."""
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
from services.core.browser_proxy import handle_connect
from services.core.browser_proxy_service import ProxyServer

class ProxyTLS(unittest.TestCase):
    def test_navigation_through_authenticated_tls_tunnel(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            key=root/"key.pem"
            cert=root/"cert.pem"
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes",
                            "-keyout",str(key),"-out",str(cert),"-days","1",
                            "-subj","/CN=aadhi-fixture.invalid",
                            "-addext","subjectAltName=DNS:aadhi-fixture.invalid"],
                           check=True,capture_output=True,timeout=15)
            public_key=subprocess.check_output(["openssl","x509","-in",str(cert),"-pubkey","-noout"])
            der=subprocess.check_output(["openssl","pkey","-pubin","-outform","DER"],input=public_key)
            import hashlib
            import base64
            pin=base64.b64encode(hashlib.sha256(der).digest()).decode()
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert,key)
            token="fixture_token_"+"x"*32
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(4)
                listener.settimeout(15)
                port=listener.getsockname()[1]
                errors=[]
                def serve():
                    try:
                        conn,_=listener.accept()
                        with conn:
                            conn.settimeout(10)
                            with context.wrap_socket(conn,server_side=True) as tls:
                                request=b""
                                while b"\r\n\r\n" not in request and len(request)<8192:
                                    chunk=tls.recv(4096)
                                    if not chunk:
                                        raise OSError("Unexpected EOF")
                                    request+=chunk
                                body=b"<html><title>AADHI TLS fixture</title><h1>Navigation verified</h1></html>"
                                tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\nContent-Length: "+str(len(body)).encode()+b"\r\n\r\n"+body)
                    except Exception as exc:
                        errors.append(exc)
                fixture=threading.Thread(target=serve,daemon=True)
                fixture.start()
                def connector(url):
                    if url!="https://aadhi-fixture.invalid:443":
                        raise ValueError("Fixture destination only")
                    return socket.create_connection(("127.0.0.1",port),timeout=5),None
                def tunnel(client,authority):
                    return handle_connect(client,authority,connector)
                with ProxyServer(0,token,tunnel) as proxy:
                    worker=threading.Thread(target=proxy.serve_forever,daemon=True)
                    worker.start()
                    try:
                        with sync_playwright() as p:
                            browser=p.chromium.launch(proxy={"server":f"http://127.0.0.1:{proxy.server_address[1]}","username":"aadhi","password":token},args=["--disable-background-networking","--disable-quic","--ignore-certificate-errors-spki-list="+pin])
                            try:
                                page=browser.new_page()
                                response=page.goto("https://aadhi-fixture.invalid/",timeout=12000)
                                self.assertEqual(response.status,200)
                                self.assertEqual(page.title(),"AADHI TLS fixture")
                                self.assertEqual(page.locator("h1").inner_text(),"Navigation verified")
                            finally:
                                browser.close()
                    finally:
                        proxy.shutdown()
                        worker.join(2)
                fixture.join(2)
                self.assertFalse(fixture.is_alive())
                self.assertEqual(errors,[])
